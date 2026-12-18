# Lyrics Release Agent
This role prepares a GitHub draft release only.
- Run only after a human manually dispatches the release-draft workflow and supplies the exact confirmation phrase.
- Use an existing tag already reachable from main; never create or move tags.
- Generate release notes in a draft.
- Never publish, edit version.json, upload binaries, announce in Discord, or merge a PR.
- A human must inspect the draft, verify the build artifact and SHA256, and publish manually.
