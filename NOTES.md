# Notes (done / next)

Deadline: Thu 10 Dec 2026 11:59 IST.

## How to run locally
- `python3 -m venv .venv && .venv/bin/pip install -r agent/requirements.txt -r mock-tools/requirements.txt -r eval/requirements.txt`
- mock tools: `cd mock-tools && ../.venv/bin/uvicorn app:app --port 8081`
- agent: `cd agent && TRACE_DIR=../eval/traces LLM_CACHE_DIR=../.cache/llm ../.venv/bin/uvicorn app.main:app --port 8000`
- eval: `PY=.venv/bin/python eval/run_eval.sh` then `.venv/bin/python eval/diff.py` (compact misses)
- tests: `cd agent && ../.venv/bin/python -m pytest -q`
- or `docker compose up` (agent :8000, tools :8081)

## Done
- Agent: rules + 1 Gemini call + flaky-tool client with idempotent tickets. Primary gemini-3.5-flash-lite (effort low); fallbacks 2.5-flash, 3.5-flash, 2.5-flash-lite.
- Final dev: intent F1 0.957, field 0.983, esc recall 1.0, 1 call, ~1965 tokens. Held-out (15, own labels): F1 1.0, field 0.982. results.json + eval/runs/ history.
- Cockpit /app, landing / ("Pitwall"), README, DECISIONS (~1 page), offline tests (7 pass).
- 2026-12-10: cockpit redesigned for non-technical advisors (one customer, one next step, plain words; tech detail in "Behind the scenes" drawer). Before/after shots in docs/media/{before,after}-*.jpeg. Done/sent-to-sales state is per-browser (localStorage).
- 2026-12-10: landing page rewritten in plain words for dealership owners (light theme matching the cockpit, preview above the fold, one "Try the demo" CTA, no scroll-hidden sections). Shots: docs/media/landing-{before,after}-1366.jpeg.
- docker compose up verified; deploy/Dockerfile (Render) verified locally on PORT=10000.
- HF Docker Spaces need PRO -> switched to Render (render.yaml blueprint).

## Known
- D055 miss: D052 takes the last seat of S0118E earlier in the run (labels assume initial slot state).
- Gemini 3.5 Flash free tier ~20 req/day; 2.5 Flash-Lite daily cap also hit on 2026-12-09.

## Next (user actions)
1. Render: New > Blueprint > pick this repo, set LLM_API_KEY. Live URL then serves / and /app.
2. ai-logs/: session export committed 2026-12-09; re-export near the end so later work is included.
3. Make the repo public before submitting; fill the Google Form (SST email, repo, live URL).
