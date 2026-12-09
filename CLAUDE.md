# Rules for this project (from Anugrah)

- Deadline: Thu 10 Dec 2026, 11:59 IST. Only commits before that count.
- Free LLMs only (Gemini AI Studio free tier is the chosen provider). No Ollama: the Mac has 16 GB.
- Limited credits: don't re-read files already read, don't print huge outputs (pipe through head/tail, use --json and jq).
- Git: small commits per logical step, push as you go. Remote is GitHub over SSH (anugrah55/trackaroo-service-desk, private for now).
- Never commit API keys. `.env` is the user's to fill; only `.env.example` is committed.
- No LICENSE file. No Co-Authored-By Claude or "Generated with Claude" lines in commits.
- Keep NOTES.md current (done / next) so a reset session can pick up.
- Plan reviews: use an Opus 5.5 agent, not the built-in advisor tool.
- Kit files (mock-tools/, schema/, eval/score.py, eval/run_dev.py, dev/) are from the starter kit; don't change their behaviour.
