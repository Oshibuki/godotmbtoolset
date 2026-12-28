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
