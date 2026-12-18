# Lyrics Agent System — Safe Bootstrap

## Roles
- Manager: manual planning only; no GitHub write access.
- Developer: isolated feature branch and PR only; never merges or releases.
- QA: independent reviewer and CI gate; cannot edit reviewed code.
- Release: later deterministic automation; draft-only after QA and explicit human authorization. A human publishes.

## Cost and safety
- No scheduled runs or automatic calls on pushes.
- Manager makes at most one OpenAI Responses API call per manual run.
- Input cap 12,000 characters; output cap 1,200 tokens.
- Store OPENAI_API_KEY only as a GitHub Actions secret. Never commit or print it.
- OPENAI_MODEL is an optional Actions variable; default gpt-6-luna.
- API usage is billed separately from ChatGPT. A responsible adult account owner must manage API billing and spending limits.
- Never use pull_request_target for privileged AI jobs or expose secrets to untrusted PR code.
- No agent may push to main, merge, tag, publish, or edit version.json.
- Existing build and Discord workflows remain untouched.

This is infrastructure scaffolding, not an autonomous fleet. Developer execution and release preparation require separate review.
