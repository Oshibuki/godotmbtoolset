# Godot map editor usability backlog

- Status: proposed feature specification for agent implementation
- Priority bands: P0, P1, P2
- Implementation status (story counts, per the numbered list below): P0 22/22, P1 16/16, P2 8/9 (portable Windows packaging pending; M1 human checklist sign-off for the production plugin pending). See per-story [DONE #XX] markers. Reconciled by wayfinder #90.
- Tracker issue: [#29](https://github.com/Oshibuki/godotmbtoolset/issues/29) (`ready-for-agent`)
- Related design: [Godot map GUI prototype](../design/godot-map-gui.md)

## Problem Statement

The current Godot map GUI is a real, working vertical slice: it loads the
actual Native scene through bounded MCP pages, projects 624 object markers,
supports selection and camera movement, and commits Prop moves, Undo and
staged Export through MapCore. It is still an early projection prototype
rather than an editor a map author can comfortably use.

A user cannot yet see the SCO terrain heightfield or real BRF meshes and
materials, so the map looks like colored blocks rather than a Warband scene.
With hundreds of objects, finding a specific object is slow. Free ground-plane
movement, snapping, change visualization, multi-step history, richer object
details, import/session recovery and preflight guidance are missing. The
existing AI/MCP capability also is not surfaced as a reviewable editing
workflow in the GUI.

Without a prioritized usability backlog, the next work can drift into isolated
buttons with weak user value or into presentation changes that bypass the
canonical MapCore transaction boundary. G3-G5 also remain separate live game
and human gates; UI progress must not be reported as gate evidence.

## Solution

Add a prioritized, independently landable usability roadmap on top of the
existing derived Godot projection. P0 makes the map readable and the main edit
loop convenient. P1 makes advanced authoring, history, AI assistance and
evidence inspection comfortable. P2 extends the product into a production
editor plugin and broader domain/platform capabilities.

Every item stays behind the existing ownership boundary:

- MapCore remains the only owner of canonical scene state, revisions, journal,
  savepoints, validation and staged SCO bytes.
- Godot renders a derived projection and sends mutations through the public
  MCP/MapCore transaction path. Godot never parses or writes SCO directly.
- Preview-only UI state is clearly separate from committed state. A preview,
  canceled drag or rejected proposal never mutates the project.
- New read fields stay bounded and revision-aware. New mutations use expected
  revisions and atomic transactions.
- Export still targets private staged runs only. The GUI may display and launch
  existing isolation workflows, but cannot claim G3-G5 from a screen or log.

The recommended first slice is P0: real terrain and BRF presentation, object
search/filter/layers/minimap, ground-plane Prop drag with snapping and diff,
preflight/export center, and history/savepoint visibility. P1 and P2 remain in
the project checklist and should be split into separately landable tickets
before implementation.

## User Stories

### P0: make the prototype comfortable and trustworthy

1. As a map author, I want to see the SCO terrain heightfield with its shape
   and surface colors, so that I can understand slopes, low ground and the
   playable boundary instead of looking at a flat grid.
2. As a map author, I want Prop, Plant and Entry objects resolved to real BRF
   models and textures when the module resources are available, so that the
   scene looks like the intended Warband map.
3. As a map author, I want a missing or unresolved BRF resource to appear as an
   explicit, diagnosable placeholder, so that I never mistake a failed asset
   load for real model geometry.
4. As a map author, I want to search objects by name, stable ID or kind, so
   that I can find a known object without paging through the scene.
5. As a map author, I want to filter objects by kind, Entry/Passage status and
   native-coordinate region, so that I can work on just the relevant subset.
6. As a map author, I want search results and the 3D view to select and focus
   the same object in both directions, so that navigating the scene is quick
   and unambiguous.
7. As a map author, I want to toggle terrain, Props, Plants, Entries, AI mesh
   and entry-point overlays independently, so that dense vegetation does not
   hide the objects I am editing.
8. As a map author, I want a top-down mini-map that shows the camera footprint
   and jumps to a clicked area, so that I can keep spatial context while
   orbiting close to a structure.
9. As a map author, I want to drag a selected Prop on the ground plane instead
   of editing three numeric fields, so that placement feels direct.
10. As a map author, I want selectable snapping of 0.5, 1 or 5 native units
    while dragging, so that I can make both precise and coarse adjustments.
11. As a map author, I want a drag to create only a visible preview until I
    commit it, so that an accidental release never changes canonical state.
12. As a map author, I want to see the original position ghost, an arrow and
    the displacement vector for my pending change, so that I know exactly
    which object is moving and how far.
13. As a map author, I want a change list for the selected revision showing
    each moved stable ID and its before/after position, so that I can review a
    commit before trusting it.
14. As a map author, I want Undo and redo-style history navigation, including
    a history panel, so that I can step backward and forward without guessing
    which operation will be undone.
15. As a map author, I want an export center listing current and past staged
    runs with revision, hash, validation and gate status, so that I can choose
    the right artifact without reading raw JSON.
16. As a map author, I want the export center to open or copy the staging
    location and show its validation manifest, so that I can hand the artifact
    to the next verification step without hunting in temporary directories.
17. As a map author, I want a revalidate action for an existing staged run, so
    that I can confirm its on-disk files still match the recorded revision and
    hash.
18. As a returning map author, I want to choose a source SCO and see recent
    private projects, so that I can reopen work without remembering temporary
    paths.
19. As a returning map author, I want to resume a saved edit or savepoint, so
    that an interrupted edit does not force me to start over.
20. As a map author, I want a clear warning when another process owns or
    updates a project, with recovery guidance, so that concurrent sessions
    cannot silently overwrite each other.
21. As a map author, I want a preflight panel summarizing export eligibility,
    AI mesh staleness, unknown-byte risk and advisory spatial findings, so that
    I know whether the scene is safe to publish before clicking Export.
22. As a map author, I want to click a preflight finding to select and focus
    the responsible object or overlay, so that problems are actionable rather
    than just a warning count.

### P1: advanced authoring, AI assistance and evidence access

23. [DONE #70] As a map author, I want a complete object inspector showing name, kind,
    stable ID, rotation, scale, native position and Entry/Passage numbering,
    so that I can understand and edit all fields exposed by the domain core.
24. [DONE #43] As a map author, I want camera presets for overview, top-down, Team A,
    Team B and entry points, plus bookmarks, so that I can move between common
    review angles instantly.
25. [DONE #43] As a map author, I want to capture screenshots with or without the HUD and
    export them with revision/camera metadata, so that visual evidence is
    useful without leaking editor chrome.
26. [DONE #44] As a map author, I want multi-select using additive clicks and marquee
    selection, so that I can operate on a group of Props.
27. [DONE #44] As a map author, I want a batch transform preview and confirmation step for
    selected objects, so that one action can move a group safely.
28. [DONE #45] As a map author, I want to duplicate and delete existing objects, so that I
    can build repeated structures without round-tripping through another tool.
29. [DONE #45] As a map author, I want line and array placement modes for copies, so that I
    can create rows of palisades, trees, rocks or cover efficiently.
30. [DONE #46] As a map author, I want a savepoint browser with restore, rollback and
    discard actions, so that checkpoint management is visible and safe.
31. [DONE #47] As a map author, I want a command palette and complete keyboard shortcuts
    for focus, overview, undo, save, export, layer toggles and selection, so
    that repeated work is fast.
32. [DONE #52] As a Chinese-speaking map author, I want the interface, error messages and
    shortcut help available in Chinese while retaining canonical domain terms,
    so that I can use the editor comfortably.
33. [DONE #53] As a map author, I want an AI sidebar where I can describe a change in
    natural language and receive an operation plan, affected object list and
    visual diff before anything commits, so that AI assistance is transparent.
34. [DONE #53] As a map author, I want to approve, edit or reject an AI-proposed plan and
    see each committed AI operation in history, so that automation never makes
    unreviewable canonical changes.
35. [DONE #49] As a reviewer, I want to launch the existing isolated Warband test flow
    from an export entry and inspect the resulting map-load log and evidence,
    so that G2 verification is convenient without pretending that G3/G4 auto-
    pass.
36. [DONE #50] As a reviewer, I want a G1-G5 evidence dashboard with status, evidence
    links, unresolved reasons and human checklist items, so that I can see
    exactly what is verified and what still needs playtesting.
37. [DONE #51] As a user, I want domain errors such as invalid_operation, stale_revision
    and export_blocked translated into plain guidance with a next action, so
    that recoverable mistakes do not look like crashes.
38. [DONE #51] As a new user, I want built-in shortcut, gesture and workflow help, so
    that I can learn selection, camera, preview, commit and export quickly.

### P2: platform, deeper scene capabilities and ecosystem

39. [DONE #97] As a map author, I want a production Godot Editor plugin with a docked map
    projection, inspector and export panel, so that the workflow lives inside
    the editor I already use rather than a separate prototype window.
40. [DONE #72] As a map author, I want terrain elevation and material brush workflows with
    preview, validation and rollback, so that terrain changes are possible only
    where the SCO grid is compatible.
41. [DONE #58] As a map author, I want Entry, Passage and AI mesh editing overlays with
    clear canonical/advisory distinctions, so that spawn and navigation work
    is visible and controllable.
42. [DONE #55] As a map author, I want connectivity/route findings, spatial risk findings
    and an estimated nature layer rendered as toggleable advisories, so that I
    can evaluate gameplay problems without confusing estimates with canonical
    objects.
43. [DONE #56] As a map author, I want to generate a deterministic layout plan for spawns,
    routes and cover, preview it, and apply it only as a reviewed batch of
    operations, so that higher-level planning feeds the same safe edit path.
44. [DONE #57] As a reviewer, I want to compare two revisions, two exports or stock versus
    edited scenes with object counts and moved/added/removed markers, so that
    regressions and intended changes are obvious.
45. As a Windows user, I want a portable packaged app with clear runtime/cache
    requirements and path handling, so that the editor behaves consistently
    across supported desktop platforms.
46. [DONE #59] As a developer, I want a test/performance panel reporting object counts,
    frame timing, MCP round-trip timing and acceptance status, so that I can
    spot large-scene regressions without external profiling tools.
47. [DONE #60] As an integrator, I want a local HTTP/WebSocket adapter layer that exposes
    the same bounded domain tools to other local clients, so that tools beyond
    stdio MCP can collaborate with the same canonical project safely.

## Implementation Decisions

- The backlog is deliberately phased and each numbered feature above should
  become a small, independently landable ticket before coding. Do not implement
  the entire specification as one change or start P1/P2 before the enabling P0
  slices are usable.
- Godot remains a derived projection. Terrain, BRF models, overlays, drag
  ghosts, selection and AI plans are presentation or advisory layers; only a
  validated MapCore transaction can change canonical state.
- All reads must stay within the bounded read contract. Extending object
  inspection with name, rotation, scale and Entry/Passage fields requires a
  revision-checked bounded read contract and revision-keyed synchronization,
  not reintroducing a full-scene dump.
- Terrain and BRF projection consumes read-only scene/module resources. Missing
  resources must be explicit placeholders with diagnostic reasons. Production
  coordinate and rotation mapping must be verified before replacing the
  prototype mapping.
- Interactive drag stores a transient preview projection derived from a real
  MapCore preview and commits through the usual preview-to-commit path. Escape
  or cancel discards local preview only; it never mutates the project.
- Redo and jump-to-revision are new MapCore history semantics, not a UI cache:
  revisions remain monotonic and content hashes stay consistent. This requires
  an explicit domain decision before implementation.
- Add/duplicate/delete, batch transforms, line/array placement, terrain brushes
  and AI-proposed edits use versioned Edit requests inside one transaction with
  expected revision, savepoints and undo. A Godot node is never canonical
  identity.
- Savepoint UI surfaces existing MapCore savepoint/resume/rollback semantics.
  Import and recent-project UI keeps the read-only source rule, private random
  project directories and exclusive ownership warnings.
- Preflight and evidence dashboards are read views over validation, export
  manifests and existing evidence. They must keep G1-G5 separate; P0 spatial
  findings arrive only when the corresponding capability exists and remain
  advisory.
- AI plans are deterministic operation proposals with bounded object references
  and diffs. User approval is explicit and commits through the same transaction
  path; rejection leaves state untouched.
- Export center only uses staged export, never writes a MOD or game directory.
  Launching an isolated Warband test is a convenience entry to existing
  evidence tooling; human/interactive gates are not auto-promoted.
- Local-first behavior remains the default. P2 local adapter work exposes the
  domain tool surface, not a cloud account or collaborative store.
- Each UI feature must expose its state honestly: revision, content hash,
  validation, AI mesh staleness and gate boundaries remain visible.

## Testing Decisions

- Test at the highest existing seam: public MCP/MapCore state plus bounded read
  snapshots, staged export validation and a real Godot window or running
  Godot callback harness. Prefer extending the existing real-backend acceptance
  and manual wizard over UI-only mocks.
- A good test asserts externally visible behavior: selected object identity,
  native position, revision, content hash, validation, staged bytes, rendered
  frame/non-blank UI and closed error paths. Avoid asserting private Godot
  layout details unless a visual regression requires them.
- Canvas/Godot features must verify that preview does not alter the journal,
  commit advances revision once, undo restores content, source SCO hash stays
  unchanged and the staged artifact matches its manifest.
- Terrain/BRF projection tests need real Native input, explicit missing-asset
  cases and at least one non-Native or missing-resource fixture so detection
  cannot be mocked away. Coordinate mapping tests compare selected object
  projection against recorded native coordinates.
- Search/filter/layer/minimap tests verify stable IDs, filter combinations,
  pagination boundaries and selection synchronization; they reuse the existing
  bounded object page tests as prior art.
- History/redo/savepoint tests exercise process reopen and interrupted work,
  not only in-memory UI state, and build on existing transaction/recovery
  replay tests.
- Batch/CRUD/Edit-request tests use real read-only SCO bytes, expected-revision
  conflicts, undo restoration and export guard behavior, following the current
  MapCore and MCP replay prior art.
- AI sidebar tests validate that any proposed plan is visibly bounded, requires
  explicit confirmation and yields the same canonical changes as a normal edit;
  rejecting or failing the plan leaves revision/hash unchanged.
- Preflight/evidence dashboard tests replay existing evidence records and
  reject missing/stale/tampered records; never derive gate status from UI text
  alone.
- Extend the acceptance replay and manual wizard only when a human-facing step
  needs a new interaction. Existing automated acceptance, real-backend UI
  callback smoke and guided manual wizard remain the prior art. No mock may
  substitute for canonical changes.

## Out of Scope

- Cloud accounts, hosted collaboration, multi-user live co-editing, plugin
  marketplace or public scene-sharing service.
- Free-form 3D sculpting, arbitrary polygon modeling or editing beyond the SCO
  data model.
- Mobile and VR viewers, elaborate themes/skins, cosmetic animation systems.
- Automatic promotion of G3-G5 from screenshots, logs, UI state or automated
  scripts. Live playtesting and human acceptance remain required.
- Rewriting MapCore outside the existing ownership boundary or replacing the
  C# map core with Godot-owned state.
- Packaging/distribution work beyond the listed Windows packaging feature or
  cloud deployment.

## Further Notes

- This specification records the prioritized feature pool; it does not change
  the status of any existing gate or close any existing Issue.
- The current prototype records its real capability and limits in the Godot
  map GUI design record and evidence JSON. The project checklist mirrors this
  backlog so implementation progress can be checked off in one place.
- P0 should be split into vertical slices with visible acceptance first. P1
  should start with object inspector/search/history and AI plan review. P2
  begins only after the editor workflow is stable and coordinate/resource
  projection is verified.
- Related project docs: roadmap, product scope, staged Battle load evidence,
  Godot map GUI design and manual acceptance wizard.

> AI生成
