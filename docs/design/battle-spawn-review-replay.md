# Strict replay of Battle spawn reviews

## Problem statement

[Issue #9](https://github.com/Oshibuki/godotmbtoolset/issues/9) requires evidence
that both teams spawned in one Battle. The independent review of T9 at
`ff4cfe6` on `t3/capture-battle-team-spawns` reproduced five ways for strict
replay to accept an unsupported review. That diagnostic change is absent
from `main` at `80b3215`. This document specifies the fixes.

**G3 remains NOT VERIFIED.** The stock WSE2 probe reached Battle start and
the faction menu. Neither team has a verified spawn.

## Goal and solution

Only report `probe.reviewed_spawns` when the run and both observations pass
the checks below. Reject the whole review if either team fails. Keep ordinary
probe replay available for diagnosis without reporting reviewed spawns.

## User stories

1. As a reviewer, I want evidence of the expected game process so I can rule
   out a run that observed only a window or a log.
2. As an operator, I want a failed input to invalidate the review so I can
   diagnose the failed run without attributing a spawn to it.
3. As a reviewer, I want to trace a shot to the captured plan and Battle
   start so I can tell when the capture happened.
4. As an observer, I want replay to flag reused menu frames so a frozen
   screen cannot support a spawn claim.
5. As a reviewer, I want two independent observations so extra JSON fields
   cannot make a duplicate count for the other team.

## Implementation decisions and acceptance criteria

Use the existing `verify()` replay boundary with a requested scene revision
and a separate review. Preserve the manifest digest, scene revision, scene
hash, file hashes, PNG checks, and the requirement for teams `"1"` and `"2"`.
The CLI must exit nonzero on rejection. Never return a partial review.

### A. Require a matching process and a run without input errors

- **A1 (finding 1).** Require at least one recorded process. Apply the
  existing PID and profile-specific executable checks. Reject missing or
  empty `processes` and a wrong executable even with a matching Battle log,
  window, port, or `probe.process` flag. An empty `final_processes` after
  cleanup is valid when the game was observed during capture.
- **A2 (finding 4).** Reject a recorded `launch_error`, including an
  `xdotool` failure after both candidates were saved. A normal cleanup
  exit alone does not indicate an input failure.

### B. Trace both observations to eligible captures

- **B1 (finding 2).** Require the captured, manifest-hashed `actions.json`
  to agree with the manifest's `actions` for the steps used as evidence.
  Match each `executed_actions` step in order against that plan through
  the last referenced shot. Reject an absent plan, inserted, skipped,
  reordered, or changed steps, and candidate flags added only at replay.
  Unrecorded control input cannot establish provenance. Unexecuted trailing
  steps need no result.
- **B2 (finding 2).** Require a successful `wait_log` with result
  `log-observed` for the single matching Native Battle start. Each referenced
  shot must follow that event in both execution order and recorded time.
  Require finite, nonnegative `elapsed` values for those events and a
  strictly later shot time. Reject missing, equal, or earlier shot times,
  a timed-out wait, or a shot result that names another file. Only a planned
  shot with `spawn_candidate: true` can qualify.
- **B3 (finding 3).** Exclude candidate PNGs whose SHA-256 matches any
  pre-start shot or any recorded noncandidate shot, including the
  faction menu after start. Test a byte-for-byte menu copy under a fresh
  candidate filename with consistent hashes. A pre-start shot itself is
  ineligible even if marked as a candidate.
- **B4 (finding 5).** Compare the required observation fields `actor`,
  `observation`, `shot`, and `sha256` independently of extra metadata.
  Reject the same observation under both team keys, with or without a
  different optional field. Preserve valid, independent observations.

## Testing decisions

Extend the synthetic `SpawnReviewTest` coverage with temporary on-disk
captures and separate reviews. Exercise `verify()` so each test includes
the manifest and evidence checks. Change one condition per negative case.
Refresh affected hashes, including `manifest_sha256`, unless testing a
stale hash. Assert the intended rejection reason. A stale digest alone
would hide a failure in the new checks.

Run this command in a checkout containing T9 and the proposed fix.

```bash
python3 -B -m unittest discover -s tools/compatibility -p test_wine_no_steam.py -v
```

Require the suite to discover the new cases and pass. A valid synthetic
run returns both team keys under `probe.reviewed_spawns`. Ordinary replay
of the same run omits that field. All five gates remain `NOT VERIFIED`.
These checks establish replay behavior only. An observer must still identify
a spawned actor for each team in the world.

## Out of scope

No new game runs, input automation, pixel classification, control capture
redesign, historical revision backfills, or changes to isolation. Preserve
private evidence and prefixes, loopback-only networking, and read-only
game files per [ADR 0003](../adr/0003-wine-acceptance-environment.md).
No change to the [acceptance gates](../product-scope.md#project-storage-and-acceptance-contract).
Neither ticket closes #9 or supplies in-game evidence.

## Ticket mapping

Both tickets target the T9 diagnostic change. Each can use a complete
synthetic capture without waiting for the other ticket or a live run.

| Ticket | Findings | Acceptance criteria | Blocked by |
| --- | --- | --- | --- |
| [#15](https://github.com/Oshibuki/godotmbtoolset/issues/15) A. Run eligibility | 1, 4 | A1, A2 | None |
| [#16](https://github.com/Oshibuki/godotmbtoolset/issues/16) B. Candidate and observation checks | 2, 3, 5 | B1, B2, B3, B4 | None |
