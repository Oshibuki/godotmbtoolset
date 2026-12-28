# ADR 0001: Build an AI-first Warband scene editor

- Status: accepted
- Date: 2026-12-28

## Context

The project needs a map editing workflow that an AI agent can operate, inspect,
undo, validate, and hand off to a human. UnityMBToolset shows a broad set of
Warband editing capabilities, while the local Warband MCP agent kit shows
useful agent-facing tool contracts. This repository has no implementation yet.

## Decision

Build the editor around one engine-independent scene model and one MCP-facing
operation layer. Expose that layer in two modes.

- Headless mode runs import, query, mutation, validation, and export without a
  visible editor.
- Godot editor mode renders the same model and lets a human inspect or take
  over.

Prioritize multiplayer Battle, then Team Deathmatch and Siege. Support
compiled modules as the baseline input. Treat Module System source as an
optional enhancement.

Use transactions, scene revisions, persistent undo records, deterministic
layout plans, and explicit validation gates as first-class domain concepts.

Godot editor integration may reuse a community Godot MCP project through the
replaceable adapter defined in ADR 0002. The community project does not own the
canonical Warband map model.

## Consequences

- MCP operations cannot depend on Godot editor widgets.
- The exporter and validator must work in headless mode.
- Visual editor features need a corresponding model operation or inspection
  path when an agent must use them.
- Community Godot MCP tools must enter the canonical model through the
  GodotMBToolset adapter and a validated domain transaction.
- Unity-specific assumptions need a verification gate before they become
  shared contracts.
- Initial scope is narrower than full UnityMBToolset parity. Particle, shader,
  and lighting work follows the core multiplayer map loop.

## Rejected alternatives

### Unity-only editor

Rejected because it would make the new project depend on the reference engine
and would not provide the required standalone headless workflow.

### Visual editor first

Rejected because an agent could not reliably automate or validate the core map
loop before the UI existed.

### Full feature parity before a multiplayer slice

Rejected because it would delay the first end-to-end proof that an exported
scene can load and play in Warband.

## Verification required before implementation claims these contracts

- Confirm Godot-to-Warband coordinate, rotation, and unit conversion.
- Confirm `.sco` byte-level round-trip behavior against a target Warband build.
- Confirm the exported scene loads in multiplayer Battle.
- Confirm transaction undo restores the prior scene hash.
