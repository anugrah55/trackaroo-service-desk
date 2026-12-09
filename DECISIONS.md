# DECISIONS

**Shape:** rules, then one LLM call, then tools.
- Threads average 3 messages, so one call is enough: **1.00 call and about 2.0k tokens per thread** (target ≤3 and ≤4k).
- Rules handle: customer lookup on every phone and reg number; a 28-day calendar, so the model picks dates and never computes them; urgency from days to the slot, deadline or insurance expiry; escalation priority; enum guards; verbatim checks on lead quotes; booking.
- The model handles: intent, issue, mood, the final slot after changes, escalation reason, leads, injection, and short "why" quotes for the cockpit.

## Models (Gemini free tier, OpenAI-compatible endpoint)
- **Primary: `gemini-3.5-flash-lite` with `reasoning_effort=low`.** On clean single-model dev runs it was the most accurate (field 0.98 vs 0.95–0.97). Its daily quota covers a 200-thread run.
- **Dropped:**
  - `gemini-3.5-flash`: as accurate, but the free tier returned `retry-after 71277s` after about 20 requests a day.
  - `gemini-2.5-flash` with thinking off: intent swung 0.89–0.95 between prompt versions, and it once booked a slot the dealer had only offered.
  - `gemini-3.8-flash`: returned 503 "high demand".
- **Token accounting:** Gemini leaves thinking tokens out of `completion_tokens`, so `usage` counts `total_tokens - prompt_tokens`.

## Rate limits
- **Pacing:** `LLM_RPM` spaces requests.
- **Short 429:** wait out `retry-after` and retry the same model.
- **Daily-cap 429:** that model cools down and the fallback chain answers (`LLM_FALLBACK_MODEL`: 2.5 Flash-Lite → 3.5 Flash → 2.5 Flash, each with its own quota). 2.5 Flash goes last because it once misbooked.
- **Every model out:** the ticket is built from rules (with keyword escalation for court, lawyer, police, brakes, smoke and similar), marked `needs_human: true`, and still created within 120 s. Any unexpected exception takes the same path, so the response is never an HTTP 500. Every LLM and tool request is capped to the time left in the budget.
- **Dev cache:** an on-disk cache saves quota and reports each call's original usage. An early bug cached fallback answers under the primary key and mixed models within a run; it's fixed.

## Robustness
- Every tool call retries 503s and timeouts with jittered backoff inside a 110 s budget.
- `create_ticket` always sends `Idempotency-Key = sha256(thread)`. A 503 after commit is retried with the same key and the server replays the stored ticket. **0 duplicates in every run** at the default 15% failure rate.
- **Booking policy:**
  - Book only the customer's final slot. Full, Sunday, out-of-range or vague slots become `awaiting_customer`.
  - Escalated threads are never auto-booked.
  - Injected text can't trigger an action, because only the customer's own slot request leads to a booking.
- **Injection:** detected by the LLM plus regexes (English, Hinglish, Devanagari).
- **Abstaining:** the agent abstains when the LLM is unavailable or unsure, when a booking has no concrete slot yet, or when a multi-car customer doesn't say which car. On dev, the last two fire on exactly the 3 `acceptable_abstain` threads. That rule was fitted on 3 examples.
- I removed an in-memory result cache: after a tool-server reset it returned a ticket ID that no longer existed.

## Results
- `results.json` holds the final dev run.
- `eval/runs/` keeps all 9 runs, including the worse ones.
- `eval/heldout/` has 15 unlabelled threads I labelled before running the agent on them.

| | dev (60, labelled) | held-out (15, my labels) |
|---|---|---|
| intent F1 | 0.957 | 1.000 |
| field accuracy | 0.983 | 0.982 |
| escalation recall / precision | 1.00 / 1.00 | 1.00 / 1.00 |
| lead recall / precision | 1.00 / 0.92 | 1.00 / 1.00 |
| injection detection | 1.00 | 1.00 |
| duplicates / forbidden bookings | 0 / 0 | 0 / 0 |
| LLM calls / tokens per thread | 1.00 / 1965 | 1.00 / 1964 |
| latency p50 (s) | 5.0 | 7.3 |

Dev went from field 0.965 (baseline) to 0.983 over 9 runs. With 60 threads and a prompt tuned on them, I expect the hidden set to come in a few points lower: my guess is intent F1 around 0.90 and field accuracy 0.93–0.95.

## Where it still fails
- **Reschedule vs service_booking** when the customer changes a date the dealer never confirmed (D022, D057). Every model calls these reschedule.
- **Judgement fields:** issue category on complaints, mood (frustrated vs neutral, positive vs neutral), and urgency for already-expired insurance.
- **Lead decoys:** a part price asked for the repair was flagged as an accessories lead.
- **Car names in Devanagari** for unknown customers: the model-name fallback reads Latin script only.
- **Shared slot capacity:** D055 expects S0118E free, but D052 took the last seat earlier in the same run. Production would behave the same way.
- **Free tier:** if a grader's key exhausts the whole chain, tickets stay valid but abstain (0.3 per field).
