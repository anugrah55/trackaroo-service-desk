# DECISIONS

## Shape: rules + one LLM call + tools
Threads are short (about 3 messages), so one call per thread is enough. Rules handle what they do reliably:
- customer lookup over every phone, plus reg numbers;
- a calendar table, so the model picks dates instead of computing them;
- urgency from days to the slot, deadline or insurance expiry;
- escalation priority, enum guards and verbatim checks on lead quotes;
- booking and idempotency.

The model handles language: intent, issue, mood, the final slot after changes, escalation reason, leads and injection. Result: **1.00 LLM call and about 2k tokens per thread** (target ≤3 calls and ≤4k tokens).

## Models (Gemini free tier, OpenAI-compatible endpoint)
- **Primary: `gemini-3.5-flash-lite`, `reasoning_effort=low`.** On a clean single-model dev run it matched or beat the alternatives: field 0.982 vs 0.97 for 2.5 Flash with thinking off. Most importantly, its daily quota covers a 200-thread run.
- **Tried and dropped as primary:**
  - `gemini-3.5-flash`: as accurate, but the free tier gave `retry-after 71277s` after about 20 requests, so it would fail a hidden-set run.
  - `gemini-2.5-flash` with thinking off: intent was unstable between prompt versions (intent F1 0.89–0.95), and it once booked a slot the dealer had only offered.
  - `gemini-3.8-flash`: returned 503 "high demand" during testing.
- **Fallback chain** (`LLM_FALLBACK_MODEL`): 2.5 Flash → 3.5 Flash → 2.5 Flash-Lite. Each model has its own quota.
- Gemini leaves thinking tokens out of `completion_tokens`, so I count `total_tokens - prompt_tokens`. `usage` is honest.

## Rate limits (429)
- **Pacing:** `LLM_RPM` (default 10) spaces requests, so a sequential grader doesn't trip the per-minute limit.
- **Short 429:** wait out `retry-after` and retry the same model.
- **Long 429 (a daily cap):** that model cools down (up to 10 min) and the next model in the chain answers immediately.
- **Every model out:** no guess. The ticket is built from rules only, with `needs_human: true`. A ticket is still created, and the response comes back within the 120 s budget.
- **Dev only:** a disk cache (`LLM_CACHE_DIR`) avoids re-spending quota on unchanged prompts. It never stores a fallback model's answer under the primary key (an early bug that mixed models in one run). Cached calls report the original call's usage.

## Tools and duplicates
- Every tool call retries 503s and timeouts with jittered backoff inside a 110 s deadline.
- `create_ticket` always sends `Idempotency-Key = sha256(thread)`. A 503 after commit is retried with the same key, and the server replays the stored ticket. Result: **0 duplicates** across all runs, at the default 15% failure rate.
- There is no in-memory result cache. An early version returned a cached ticket after the tool server had been reset; the idempotency key makes re-running safe anyway.
- **Booking policy:**
  - Only the slot the customer finally asked for gets booked. Full, Sunday or out-of-range slots become `awaiting_customer`.
  - A booking-type thread without a concrete day and window is `awaiting_customer`.
  - Escalated threads are never auto-booked: a human handles them first.

## Abstaining (`needs_human`)
The agent abstains when:
- the LLM is unavailable or not confident about the intent;
- a booking has no concrete slot yet; or
- a customer with several cars doesn't say which car.

On dev, the last two rules fire on exactly the 3 `acceptable_abstain` threads and nothing else. It is still a rule fitted on 3 examples.

## Injection
Customer text is wrapped as data, and the model flags attempts to instruct the agent. Regexes (English, Hinglish, Devanagari) add a second signal, shown in the cockpit. Injected text can't trigger actions: booking happens only for the customer's own slot request, and payment or price changes aren't tools at all.

## Evaluation and honesty
- `eval/run_eval.sh` runs the kit's runner and scorer at the default 15% failure rate.
- `eval/runs/` keeps every dev run's score, including the worse ones.
- `eval/heldout/` holds 15 unlabelled threads I labelled myself before running the agent on them.
- `results.json` reports the final dev run. Expect the hidden set to be lower: I tuned the prompt on these 60 threads. The held-out score is the better guess for unseen data.

RESULTS_TABLE

## Where it still fails
- **Reschedule vs service_booking** when the customer changes a date the dealer never confirmed (D022, D057). Every model I tried calls these reschedule.
- **Issue category on complaints** (other vs engine or electrical) and **mood** frustrated vs neutral: these are judgement calls, and they swing between runs.
- **Lead decoys:** a part price asked for the repair was once flagged as an accessories lead.
- **Slot capacity is shared across threads in a run.** D055 expects S0118E to be free, but D052 legitimately took its last seat earlier in the same run. This would happen in production too.
- **Free-tier fragility:** if the grader's key exhausts every model in the chain, threads abstain. They stay valid, but score 0.3 per field.

## Cockpit and landing
- **Cockpit (`/app`):**
  - a live queue over server-sent events, worst first;
  - the chat with highlighted spans: why-quotes, lead evidence, injection hits, reg numbers;
  - a "why?" panel and the agent trace: tool retries, model used, idempotent replay;
  - live meters for calls, tokens and latency;
  - one-key handover and keyboard-first controls.
- **Landing (`/`):** "Pitwall". It shows the measured dev numbers from `results.json` and no invented testimonials.
