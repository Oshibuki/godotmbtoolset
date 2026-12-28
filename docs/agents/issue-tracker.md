# Issue tracker: GitHub

Issues and specifications for this repository live in GitHub Issues. Use the
connected issue tracker or the GitHub HTTPS API. The project forbids the
GitHub CLI (`gh`), including indirect calls.

Before the first write in a session, verify that the target owner and repository
match the Git remote named `origin`. Keep credentials and remote URLs with
embedded credentials out of logs. If access fails, report the failure.

## Conventions

- Check open issues before creating a new issue.
- Read the title, body, labels, and comments before triage.
- Apply the [canonical triage labels](triage-labels.md).
- Post the resolution before closing an issue.
- Use GitHub issue dependencies where available. Otherwise record `Blocked by`
  in the issue body.

Pull requests are not a triage request surface for this repository.

## Skill integration

`to-spec`, `to-tickets`, `triage`, and `implement` use this file to decide
where to read and publish work. Do not create a local `.scratch` issue copy
unless a future decision changes the tracker to local Markdown.
