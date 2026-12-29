# Glossary

## Warband scene

A playable Mount & Blade: Warband map described by scene metadata, terrain,
scene objects, entry points, and AI navigation data.

## Scene object

An instance placed in a Warband scene. It can be a prop, spawn marker,
collision object, or another game-recognized scene entity.

## SceneObj / SCO

Warband's binary scene-object file format. A `.sco` file contains the placed
scene objects and related scene data. The observed golden-sample byte layout
is recorded in `docs/design/sco-byte-layout.md`; in-game export remains to be
verified.

## Module

A Warband game or mod directory containing compiled module data, resources,
scene files, and optional Module System source.

## Module System

The Python source and build inputs used to define a Warband module. A compiled
module remains a supported input when these sources are absent.

## MCP tool

An operation exposed to an AI agent through the Model Context Protocol. Read
tools inspect a scene. Mutating tools change scene state through a transaction.

## Scene revision

The monotonic revision number for the editable scene state. A successful
mutation and an undo advance it. A complete rollback does not.

## Transaction

An atomic group of scene mutations with savepoints, a journal, and an undo
record. A transaction is committed only after its close operation succeeds.

## Layout plan

A deterministic JSON description of a generated map layout. It is an agent
planning artifact, not a `.sco` file or a substitute for export.

## AI mesh

The navigation data that tells Warband AI which parts of a scene are
traversable. Export and in-game behavior still require validation against the
target Warband build.

## Battle

The first multiplayer mode targeted by this project. Team Deathmatch and
Siege follow after the Battle workflow is reliable.

## Headless mode

Running the map model, MCP server, importers, validators, or exporters without
opening a visible editor window.

## Canonical state

The authoritative scene data owned by the map core. A Godot scene is a derived
projection, not canonical state.

## Projection

A derived view of canonical state rendered in Godot or another consumer. It
can be rebuilt and never owns scene object identity.

## Content hash

A hash of canonical scene content that excludes the scene revision. Undo
restores the prior content hash while the revision still advances.

## Evidence group

A set of captures tied to one scene revision with camera data, world bounds,
stable object IDs, visibility or occlusion witnesses, logs, and warnings.

## Acceptance gate

A named, falsifiable condition for accepting the map pipeline. G1 through G5
are defined in the product scope. Environment probes do not satisfy a gate.

## Staged export

A published scene artifact from a committed scene revision, with a record of
its source project and file hash.

## Environment probe

A run that records observations about a Warband runtime, such as process
startup, map messages or a port binding.

## Terrain code

A six-word packed value in `scenes.txt` that describes a Warband scene's base
height field, biome, dimensions, river, and natural vegetation parameters.

## Preview-only surface

A terrain height estimate displayed for visual comparison when the SCO ground
grid and the terrain-code grid disagree. It is not valid for placement,
brushes, or navigation.

## Edit request

A bounded, versioned batch of scene operations evaluated against one scene
revision inside a transaction. It is distinct from a Layout plan, which is a
generated layout artifact rather than an operation batch.

## Placement anchor

The reference surface or object point used to resolve where an object sits,
such as ground, water, a navmesh face, or a model face.

## Nature layer

Estimated grass, shrubs, trees, and rocks derived from biome, density, and
seed. It is not part of canonical scene objects, navigation, or collision.

## Risk finding

An offline, advisory spatial issue tied to a scene revision and stable object
ID, such as submersion, navmesh obstruction, or excessive slope.
