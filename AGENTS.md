# Agent instructions

## GitHub access

The GitHub CLI (`gh`) is allowed for GitHub operations in this project.
Use `gh`, the available GitHub integration, or the HTTPS API.
Use Git for local version control.

## Agent skills

### Issue tracker

GitHub Issues is the source of truth for work in this repository. See
`docs/agents/issue-tracker.md`.

### Triage labels

Use the five canonical labels `needs-triage`, `needs-info`, `ready-for-agent`,
`ready-for-human`, and `wontfix`. See `docs/agents/triage-labels.md`.

### Domain docs

This is a single-context repository. Read `GLOSSARY.md` and relevant ADRs in
`docs/adr/` before exploring or changing the domain. See `docs/agents/domain.md`.

## Working state and verification

Start with `docs/roadmap.md` and `todo.md`; check `git branch -vv` before editing
progress docs so work on feature branches is not duplicated or left unintegrated.
Run `bash tools/check.sh --fast` for routine changes, `--native` when touching
MapCore/MCP/Wine compatibility, and `--godot` for Godot projection/acceptance.
For multi-line GitHub issue bodies or comments, pass a file (`--body-file` or
`gh api --input`) instead of an inline shell string.

## Project direction

Read `docs/product-scope.md` before making product or architecture decisions.
The initial end-to-end target is an AI-editable multiplayer Battle scene for
Mount & Blade: Warband, with headless and Godot editor workflows sharing one
scene model.

## Privacy

Keep credentials, private keys, personal data, and private source content
out of project notes and handoff files.
