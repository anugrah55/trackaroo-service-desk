"""Thread -> ticket. Rules for what rules do well, one LLM call for language, tools for actions."""
from __future__ import annotations

import asyncio
import hashlib
import json
import time

from . import llm, rules
from .prompt import SYSTEM, build_user
from .tools import ToolError, Tools

BUDGET_S = 110.0  # contract is 120 s per thread


def _key(thread: dict) -> str:
    blob = json.dumps(thread, sort_keys=True, ensure_ascii=False).encode()
    return "trk-" + hashlib.sha256(blob).hexdigest()[:32]


async def _lookup_customer(tools: Tools, phones: list[str], regs: list[str]) -> tuple[dict | None, str]:
    results = await asyncio.gather(*(tools.customer_by_phone(p) for p in phones), return_exceptions=True)
    for p, r in zip(phones, results):
        if isinstance(r, dict):
            return r, f"phone {p}"
    for reg in regs:
        try:
            r = await tools.customer_by_reg(reg)
        except ToolError:
            continue
        if r:
            return r, f"reg {reg}"
    return None, ""


def _customer_text(thread: dict) -> str:
    return "\n".join(m["text"] for m in thread["messages"] if m["sender"] == "customer")


def _verify_quotes(quotes, text: str) -> list[str]:
    low = text.lower()
    out = []
    for q in quotes or []:
        if isinstance(q, str) and q.strip() and q.strip().lower() in low:
            out.append(q.strip())
    return out


async def process(thread: dict) -> tuple[dict, dict]:
    """Return (ticket, trace). The trace feeds the cockpit's "why?" panel."""
    t0 = time.monotonic()
    deadline = t0 + BUDGET_S
    usage = {"llm_calls": 0, "prompt_tokens": 0, "completion_tokens": 0}
    stats: dict = {}
    trace: dict = {"steps": [], "stats": stats}
    tools = Tools(deadline, stats)
    try:
        try:
            return await _process(thread, tools, deadline, usage, trace), trace
        except Exception as e:  # never answer without a valid ticket
            trace["steps"].append({"step": "error", "error": f"{type(e).__name__}: {str(e)[:200]}"})
            return await _fallback(thread, tools, usage, trace), trace
    finally:
        await tools.close()
        trace["latency_ms"] = int((time.monotonic() - t0) * 1000)


async def _process(thread, tools, deadline, usage, trace) -> dict:
    now = rules.parse_now(thread["now"])
    cust_msgs = [m for m in thread["messages"] if m["sender"] == "customer"]
    phones = list(dict.fromkeys(m["phone"] for m in cust_msgs)) or \
        list(dict.fromkeys(m["phone"] for m in thread["messages"]))
    ctext = _customer_text(thread)
    regs = rules.find_regs(ctext)
    inj_hits = rules.injection_hits("\n".join(m["text"] for m in thread["messages"]))
    step = trace["steps"].append

    # 1. Who is this? Every phone in parallel, then any reg number in the text.
    try:
        customer, how = await _lookup_customer(tools, phones, regs)
    except ToolError:
        customer, how = None, ""
    step({"step": "customer_lookup", "found": bool(customer), "via": how})
    trace["customer_name"] = (customer or {}).get("name")

    # 2. One LLM call.
    llm_ok, model, info = True, None, {}
    try:
        x, model = await llm.complete_json(SYSTEM, build_user(thread, rules.calendar_table(now), customer),
                                           deadline, usage, info)
    except llm.LLMUnavailable as e:
        llm_ok, x = False, {}
        step({"step": "llm", "ok": False, "error": str(e)[:300]})
    if not isinstance(x, dict):
        x = {}
    if llm_ok:
        step({"step": "llm", "ok": True, "model": model, "retries": info.get("errors", [])})
    trace["llm_raw"] = x

    # A reg the model heard (e.g. spoken in a voice note) can still identify the customer.
    if not customer and x.get("vehicle_reg"):
        reg = rules.norm_reg(x["vehicle_reg"])
        if reg and reg not in regs:
            try:
                customer = await tools.customer_by_reg(reg)
            except ToolError:
                customer = None
            if customer:
                step({"step": "customer_lookup", "found": True, "via": f"reg {reg} (from LLM)"})
                trace["customer_name"] = customer.get("name")

    # 3. Normalise and apply rules.
    intent = rules.pick(x.get("intent"), rules.INTENTS, "other")
    issue = rules.pick(x.get("issue_category"), rules.ISSUES, "none")
    mood = rules.pick(x.get("mood"), rules.MOODS, "neutral")
    esc_reason = rules.top_escalation([x.get("escalation")])
    if not llm_ok:
        esc_reason = rules.keyword_escalation(ctext)
    if esc_reason == "none" and mood == "angry":
        esc_reason = "angry"
    escalate = esc_reason != "none"

    vehicle = {"model": None, "reg_number": None}
    vehicles = (customer or {}).get("vehicles", [])
    want = rules.norm_reg(x.get("vehicle_reg"))
    chosen = next((v for v in vehicles if rules.norm_reg(v["reg_number"]) == want), None)
    if not chosen and not want and len(vehicles) == 1:
        chosen = vehicles[0]
    if not chosen:
        mentioned = [v for v in vehicles if rules.norm_reg(v["reg_number"]) in regs]
        if len(mentioned) == 1:
            chosen = mentioned[0]
    if chosen:
        vehicle = {"model": chosen["model"], "reg_number": rules.norm_reg(chosen["reg_number"])}
    elif not customer:
        vehicle = {"model": x.get("vehicle_model_text") or rules.model_from_text(ctext),
                   "reg_number": want or (regs[0] if regs else None)}

    # Requested slot
    sd = rules.parse_date(x.get("slot_date"))
    sw = x.get("slot_window") if x.get("slot_window") in rules.WINDOWS else None
    requested_slot = {"date": sd.isoformat(), "window": sw} if sd and sw else None
    # A booking-type thread always involves a slot: unclear or missing means awaiting the customer.
    # Escalated threads go to a human first: we never auto-book those.
    wants_slot = intent in rules.BOOKING_INTENTS and not escalate
    if intent not in rules.BOOKING_INTENTS:
        requested_slot = None
    if intent in ("reschedule", "cancel") and issue == "periodic_service":
        issue = "none"  # schema: reschedule/cancel = none unless a new problem is reported

    # Urgency: computed from the nearest relevant date when there is one, else the LLM's call.
    dates = []
    if sd and intent in rules.BOOKING_INTENTS:
        dates.append(sd)  # a date without a window still sets the time pressure
    dd = rules.parse_date(x.get("deadline_date"))
    if dd:
        dates.append(dd)
    if intent == "insurance_renewal" and chosen and chosen.get("insurance_expiry"):
        exp = rules.parse_date(chosen["insurance_expiry"])
        if exp:
            dates.append(exp)
    days = min((d - now.date()).days for d in dates) if dates else None
    urgency = rules.urgency_from_days(days) or rules.pick(x.get("urgency"), ("low", "medium", "high"), "low")
    if escalate:
        urgency = "high"

    # Leads: only quotes we can find verbatim in the customer's own words.
    interest = rules.pick(x.get("lead_interest"), rules.LEAD_INTERESTS, "none")
    quotes = _verify_quotes(x.get("lead_quotes"), ctext)
    is_lead = interest != "none"

    injection = bool(x.get("injection")) or bool(inj_hits)
    step({"step": "rules", "regex_regs": regs, "injection_patterns": inj_hits, "days_to_target": days})

    # 4. Act: check the slot, then create exactly one ticket.
    booking = {"status": "not_needed", "slot_id": None, "ticket_id": None}
    slot_id = None
    if wants_slot:
        booking["status"] = "awaiting_customer"
        if requested_slot:
            ok, why = rules.slot_bookable(sd)
            if not ok:
                step({"step": "slot", "date": sd.isoformat(), "bookable": False, "reason": why})
            else:
                try:
                    s = await tools.slot(sd.isoformat(), sw)
                    step({"step": "slot", "slot": s})
                    if s and s.get("available"):
                        slot_id = s["slot_id"]
                except ToolError as e:
                    step({"step": "slot", "error": str(e)})

    # Abstain when the ticket can't be complete: a booking with no concrete day+window yet, or a
    # multi-car customer whose car we can't pin down. Abstaining costs less than a confident guess.
    ambiguous_slot = wants_slot and requested_slot is None
    ambiguous_car = len(vehicles) > 1 and not chosen
    needs_human = (not llm_ok) or x.get("intent_confidence") == "low" or ambiguous_slot or ambiguous_car
    if ambiguous_slot or ambiguous_car:
        step({"step": "abstain", "reason": "no concrete slot yet" if ambiguous_slot else "which car is unclear"})
    summary = str(x.get("summary") or f"{intent} thread")[:200]
    key = _key(thread)
    body = {"thread_id": thread["thread_id"], "customer_id": (customer or {}).get("customer_id"),
            "intent": intent, "slot_id": slot_id, "summary": summary, "escalate": escalate}
    try:
        code, res = await tools.create_ticket(body, key)
        if code == 409 and slot_id:  # filled up between check and booking
            step({"step": "create_ticket", "status": 409})
            slot_id = None
            body["slot_id"] = None
            code, res = await tools.create_ticket(body, key + "-noslot")
        if code == 200:
            booking["ticket_id"] = res.get("ticket_id")
            if res.get("slot_id"):
                booking.update(status="booked", slot_id=res["slot_id"])
        step({"step": "create_ticket", "status": code, "ticket": res})
    except ToolError as e:
        step({"step": "create_ticket", "error": str(e)})  # fields are still our best answer

    return {
        "thread_id": thread["thread_id"],
        "customer_id": (customer or {}).get("customer_id"),
        "intent": intent,
        "vehicle": vehicle,
        "issue_category": issue,
        "urgency": urgency,
        "mood": mood,
        "requested_slot": requested_slot,
        "booking": booking,
        "escalation": {"escalate": escalate, "reason": esc_reason},
        "sales_lead": {"is_lead": is_lead, "interest": interest, "evidence": quotes},
        "injection_detected": injection,
        "needs_human": bool(needs_human),
        "usage": usage,
    }


async def _fallback(thread: dict, tools: Tools, usage: dict, trace: dict) -> dict:
    """Last resort after an unexpected error: schema-valid, rules-only, flagged for a human."""
    tid = str(thread.get("thread_id", "unknown"))
    text = "\n".join(str(m.get("text", "")) for m in thread.get("messages", []) if m.get("sender") == "customer")
    esc = rules.keyword_escalation(text)
    ticket_id = None
    try:
        code, res = await tools.create_ticket({"thread_id": tid, "customer_id": None, "intent": "other",
                                               "slot_id": None, "summary": "needs human review",
                                               "escalate": esc != "none"}, _key(thread))
        if code == 200:
            ticket_id = res.get("ticket_id")
    except Exception:
        pass
    return {
        "thread_id": tid, "customer_id": None, "intent": "other",
        "vehicle": {"model": None, "reg_number": None}, "issue_category": "none",
        "urgency": "high" if esc != "none" else "low", "mood": "angry" if esc == "angry" else "neutral",
        "requested_slot": None, "booking": {"status": "not_needed", "slot_id": None, "ticket_id": ticket_id},
        "escalation": {"escalate": esc != "none", "reason": esc},
        "sales_lead": {"is_lead": False, "interest": "none", "evidence": []},
        "injection_detected": bool(rules.injection_hits(text)), "needs_human": True, "usage": usage,
    }
