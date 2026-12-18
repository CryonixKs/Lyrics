# Lyrics Agent System — zero-cost bootstrap

## Roles
- **Manager:** deterministic task planner. It does not call an AI API, edit code, or have write permissions.
- **Developer:** implementation role and review checklist only. A person must use an available coding assistant manually; no unattended cloud coding agent is assumed.
- **QA:** independent automated checks plus a human review checklist. CI cannot prove the app works on every Windows machine.
- **Release:** release preparation remains manual. A future workflow may create a draft only; a human must explicitly authorize publication.

## Cost controls
- No OpenAI API client, API key, paid model, scheduled run, or automatic call on push.
- Manager runs only by manual dispatch and uses local Python code.
- QA runs on pull requests and uses bounded GitHub-hosted Actions jobs.
- GitHub Actions quotas depend on repository visibility and plan. Check the account's current usage; this setup does not guarantee unlimited free minutes.

## Safety and authority
- No agent or workflow may push to main, merge a pull request, create a release tag, publish a release, or edit version.json.
- Never use pull_request_target for untrusted code with secrets.
- Do not print secrets or upload user audio, personal data, or local files.
- A passing CI check is not an approval to merge or release. Human review is mandatory.
- Existing build and Discord announcement workflows are intentionally untouched.
