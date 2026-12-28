# Agent instructions

## GitHub access

Never run the GitHub CLI (`gh`) in this project, directly or through scripts,
aliases, subprocesses, or fallback commands. This includes version checks.
Use the available GitHub integration or the HTTPS API for GitHub operations.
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

## Project direction

Read `docs/product-scope.md` before making product or architecture decisions.
The initial end-to-end target is an AI-editable multiplayer Battle scene for
Mount & Blade: Warband, with headless and Godot editor workflows sharing one
scene model.

## Session handoff

Apply this rule during every execution in this repository. The environment
allows at most 100 calls per session. From the start of each session, track
the combined count of assistant turns and tool calls and estimate the input
context size. Reserve the remaining calls for writing and verifying the handoff.

Begin the handoff as soon as either threshold approaches, whichever comes first.

- 78 to 80 assistant turns and tool calls combined.
- 180K to 200K tokens of input context.

When a trigger is reached, finish only the smallest change needed to leave the
work in a compilable or clearly locatable state. Do not start a large
refactor. Create or overwrite `HANDOFF.md` at the repository root before
ending the session. It must contain these five sections:

1. **Current goal and acceptance criteria**. State the final outcome and how
   to decide that it passes.
2. **Completed changes**. List exact file paths, symbols, and key changes.
3. **Validation and real results**. List commands, passed checks, remaining
   failures, and short verbatim error summaries.
4. **Unfinished work and the first next command**. Give the next one to three
   steps in order, with the first command stated explicitly.
5. **Constraints and eliminated approaches**. Record boundaries that must be
   preserved and approaches already tried that do not work.

Do not put API keys, tokens, private keys, personal data, or private source
content in `HANDOFF.md`. Verify that all five sections are present, then stop
the active task and tell the user exactly:

> 当前会话已接近 80 轮安全交接点，我已把完整进度、文件清单与下一步指令写入 `HANDOFF.md`。请新开一个会话，首句直接发送：`阅读 HANDOFF.md 继续执行`，即可无缝续接。

The new session must read the complete `HANDOFF.md` and every key file it
names before doing work. It must continue from the first next command and
must not repeat completed changes. Remove or update `HANDOFF.md` after the
task reaches its final acceptance state.
