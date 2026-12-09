# Hugging Face Docker Space: agent (public, :7860) + mock tools (localhost only) in one container.
FROM python:3.12-slim
RUN useradd -m -u 1000 user
WORKDIR /home/user/srv
COPY agent/requirements.txt agent-req.txt
COPY mock-tools/requirements.txt tools-req.txt
RUN pip install --no-cache-dir -r agent-req.txt -r tools-req.txt
COPY --chown=user agent ./agent
COPY --chown=user mock-tools ./mock-tools
COPY --chown=user start.sh .
USER user
ENV MOCK_TOOLS_URL=http://127.0.0.1:8081 LLM_PROVIDER=gemini LLM_MODEL=gemini-2.5-flash \
    LLM_FALLBACK_MODEL=gemini-2.5-flash-lite,gemini-3.5-flash-lite LLM_REASONING_EFFORT=none LLM_RPM=10
EXPOSE 7860
CMD ["sh", "start.sh"]
