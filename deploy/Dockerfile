# Live demo container (Render): agent on $PORT (public) + mock tools on localhost:8081.
# Build context is the repo root.
FROM python:3.12-slim
WORKDIR /srv
COPY agent/requirements.txt agent-req.txt
COPY mock-tools/requirements.txt tools-req.txt
RUN pip install --no-cache-dir -r agent-req.txt -r tools-req.txt
COPY agent ./agent
COPY mock-tools ./mock-tools
COPY deploy/start.sh .
# Dev numbers shown on the landing page (optional at build time).
COPY results.jso[n] ./agent/web/
ENV MOCK_TOOLS_URL=http://127.0.0.1:8081 LLM_PROVIDER=gemini
CMD ["sh", "start.sh"]
