# 14 (GitHub #82): P2 portable Windows packaging with runtime/cache handling

**What to build:** A portable Windows packaged app with clear runtime/cache requirements and cross-platform path handling. The app bundles the Godot runtime, MapCore MCP server, and all dependencies. This ensures the editor behaves consistently across supported desktop platforms.

**Blocked by:** #80 (P2 production plugin)

**Status:** ready-for-agent

- [ ] Godot export template produces a Windows desktop executable
- [ ] App bundles the pinned Godot 4.5.1 Mono runtime
- [ ] App bundles the MapCore MCP server (Mcp.dll) and .NET SDK
- [ ] App bundles the IvanMurzak adapter addon
- [ ] Runtime and cache directories are clearly documented and configurable
- [ ] Cross-platform path handling uses OS-agnostic paths (no hardcoded Unix/Windows paths)
- [ ] App launches without requiring system-wide Godot or .NET installation
- [ ] Source SCO paths are configurable through the import picker
- [ ] Export staging uses private per-project directories (never writes to game directory)
- [ ] Package includes a README with runtime requirements and first-run instructions

> AI生成
