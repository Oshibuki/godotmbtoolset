@tool
class_name MCPToolkitSpikeExtension
extends MCPToolkitExtension


func register(registry: MCPToolkitCommandRegistry, _server: Node) -> void:
	var options := MCPToolkitExtensionOptions.new("Read the compatibility fixture state") \
		.mark_read_only() \
		.mark_idempotent() \
		.with_input_schema({
			"type": "object",
			"properties": {"expected_revision": {"type": "integer"}},
			"required": ["expected_revision"],
		}) \
		.with_group("spike_extension", "Compatibility fixture extension tools")
	registry.add("spike_fixture_state", _read_fixture_state, options)


func _read_fixture_state(params: Dictionary) -> Dictionary:
	var root := EditorInterface.get_edited_scene_root()
	if root == null:
		return {"success": false, "code": "NO_SCENE", "error": "Missing fixture scene"}
	var revision: int = root.get_meta("scene_revision", -1)
	if params.get("expected_revision") != revision:
		return {"success": false, "code": "STALE_REVISION", "error": "Unexpected fixture revision"}
	var wall := root.get_node_or_null("Wall") as Node3D
	if wall == null:
		return {"success": false, "code": "NO_WALL", "error": "Missing fixture wall"}
	return MCPToolkitSuccess.ok({
		"scene_revision": revision,
		"object_id": str(wall.get_meta("object_id", "")),
		"position": {
			"x": wall.position.x,
			"y": wall.position.y,
			"z": wall.position.z,
		},
	})
