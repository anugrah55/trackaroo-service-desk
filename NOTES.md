# Notes (done / next)

Plan: ~/.claude/plans/cozy-kindling-lemon-of-8b3a1d4d-825d-4d74-983e-19a62c690fc1.md
Deadline: Thu 10 Dec 2026 11:59 IST.

## How to run locally
- `python3 -m venv .venv && .venv/bin/pip install -r agent/requirements.txt -r mock-tools/requirements.txt -r eval/requirements.txt`
- mock tools: `cd mock-tools && ../.venv/bin/uvicorn app:app --port 8081`
- agent: `cd agent && TRACE_DIR=../eval/traces LLM_CACHE_DIR=../.cache/llm ../.venv/bin/uvicorn app.main:app --port 8000`
- eval: `PY=.venv/bin/python eval/run_eval.sh` then `.venv/bin/python eval/diff.py` (compact misses)
- tests: `cd agent && ../.venv/bin/python -m pytest -q`
- or `docker compose up` (agent :8000, tools :8081)

## Done
- Agent: rules + 1 Gemini call (2.5 Flash, thinking off; fallback Flash-Lite, 3.5 Flash-Lite) + flaky-tool client with idempotent ticket.
- Cockpit /app, landing / (name: Pitwall), HF Space packaging (deploy/), offline tests.
- Dev runs: eval/runs/. Baseline field 0.965, intent F1 0.946; run 2 field 0.970.
- Abstain rule: booking with no concrete slot, or multi-car customer with car unclear (matches all 3 acceptable_abstain labels, nothing else).

## Known
- D055 misses because D052 takes the last seat of S0118E earlier in the same run (labels assume initial slot state).
- Gemini free tier: ~60 requests per full dev run; don't burn Flash quota with many reruns.

## Next
1. Hand-label ~15 unlabelled threads (held-out) and score them.
2. results.json + DECISIONS.md.
3. Deploy HF Space (anugrah55/pitwall), user adds LLM_API_KEY secret.
4. ai-logs/ (user exports sessions), final NOTES.
