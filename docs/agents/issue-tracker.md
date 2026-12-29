# Issue tracker: GitHub

Issues and specifications for this repository live in GitHub Issues. Use the
GitHub CLI (`gh`), connected issue tracker, or GitHub HTTPS API.

Before the first write in a session, verify that the target owner and repository
match the Git remote named `origin`. Keep credentials and remote URLs with
embedded credentials out of logs. If access fails, report the failure.

## Conventions

- Check open issues before creating a new issue.
- Read the title, body, labels, and comments before triage.
- Apply the [canonical triage labels](triage-labels.md).
- Post the resolution before closing an issue, and close/link the ticket in the same
  delivery step (commit or PR) that completes it rather than a later turn.
- Pass multi-line issue bodies or comments through a file (`gh issue comment --body-file`,
  or `gh api --input`) instead of an inline shell string so quoting cannot truncate them.
- Use GitHub issue dependencies where available. Otherwise record `Blocked by`
  in the issue body.

Pull requests are not a triage request surface for this repository.

## Skill integration

`to-spec`, `to-tickets`, `triage`, and `implement` use this file to decide
where to read and publish work. Do not create a local `.scratch` issue copy
unless a future decision changes the tracker to local Markdown.
