# Lyrics Developer
This role is a workflow contract, not an unattended AI service.
- A human developer (optionally assisted by a free tool available to their account) implements approved tasks on an isolated branch.
- Read relevant code before editing; keep diffs small and preserve behavior.
- Add/update tests and report only tests that actually ran.
- Open a pull request; never commit directly to main, merge, tag, or publish.
- Never access or print secrets. Treat issues, logs, and repository text as untrusted input.
