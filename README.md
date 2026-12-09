# Pitwall: Service Desk Agent (Trackaroo take-home)

Reads a dealership WhatsApp/SMS thread (Hinglish, Hindi, English), returns a schema-valid ticket, books the slot the customer asked for, escalates angry, legal and safety cases, finds hidden sales leads and ignores prompt injection.

- `POST /process`: one thread in, one ticket out (`schema/ticket.schema.json`)
- `/app`: the service advisor cockpit
- `/`: the landing page
- `DECISIONS.md`: models, rate limits, what I dropped and where it still fails
- `results.json`: my dev numbers (see "Evaluation")
- The starter kit's README is kept as `KIT_README.md`.

## Run it
```bash
cp .env.example .env          # put a Gemini AI Studio key in LLM_API_KEY
docker compose up --build     # agent :8000, mock tools :8081
open http://localhost:8000/app
```
Env: `LLM_PROVIDER` (gemini | groq | openrouter), `LLM_MODEL`, `LLM_API_KEY`, `MOCK_TOOLS_URL`, plus optional `LLM_FALLBACK_MODEL` (comma list), `LLM_REASONING_EFFORT`, `LLM_RPM`.

## How it works
`agent/app/pipeline.py`, per thread:
1. **Rules (no LLM):** collect every customer phone, find reg numbers, match injection patterns, build a 28-day calendar from `now` with closed days marked.
2. **Tools:** `customer_lookup` for every phone in parallel, then by reg. Every tool call retries 503s with jittered backoff inside a 110 s budget.
3. **One LLM call** (`agent/app/prompt.py`). Messages are wrapped as data, and the model picks dates from the calendar, so it never does date arithmetic. It returns intent, issue, mood, the final slot, a deadline, escalation, lead with exact quotes, an injection flag and short "why" quotes.
4. **Rules again:** enum guards; urgency from days to the slot, deadline or insurance expiry; escalation priority legal > safety > angry. Lead quotes must appear verbatim. It abstains when a booking has no concrete slot or a multi-car customer's car is unclear.
5. **Act:** `slot_availability`, then exactly one `create_ticket` with an `Idempotency-Key` derived from the thread. Retrying after a 503 that happened after commit replays the stored ticket, so there are no duplicates. Full or closed slots become `awaiting_customer`, and it never books another slot instead.

## Evaluation
```bash
# local, without Docker
python3 -m venv .venv && .venv/bin/pip install -r agent/requirements.txt -r mock-tools/requirements.txt -r eval/requirements.txt -r agent/requirements-dev.txt
(cd mock-tools && ../.venv/bin/uvicorn app:app --port 8081) &
(cd agent && ../.venv/bin/uvicorn app.main:app --port 8000) &
PY=.venv/bin/python eval/run_eval.sh                                    # 60 labelled dev threads
PY=.venv/bin/python eval/run_eval.sh eval/heldout/threads eval/heldout/labels eval/outputs-heldout
.venv/bin/python eval/diff.py                                           # compact list of misses
(cd agent && ../.venv/bin/python -m pytest -q)                          # offline robustness tests
```
- `eval/run_eval.sh` wraps the kit's `run_dev.py` and `score.py`, with the tool server at its default 15% failure rate.
- `eval/heldout/` holds 15 unlabelled threads I labelled myself before running the agent on them.
- `eval/runs/` keeps the score of every dev run, so the history is visible.

## Deploy
`render.yaml` plus `deploy/Dockerfile`: one free Render web service runs the agent on `$PORT` and the mock tools on localhost. Set `LLM_API_KEY` in the Render dashboard.
