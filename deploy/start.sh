#!/bin/sh
# Mock tools keep their default failure rate (15% 503s, 1-3 s delay) so the demo is honest.
(cd mock-tools && uvicorn app:app --host 127.0.0.1 --port 8081 --log-level warning) &
cd agent && exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
