extends SceneTree

# Headless engine-side check for the production coordinate mapping module.
# Reads the committed golden sample, builds real Node3D transforms through
# CoordinateMapping, and prints the engine-evaluated global transforms as JSON.
# Python (coordinate_golden_verify.py) compares them with independent expectations.

const CoordinateMapping = preload("res://coordinate_mapping.gd")


func _initialize() -> void:
	_run.call_deferred()


func _fail(message: String) -> void:
	print("COORD_GOLDEN_FAIL=" + message)
	quit(1)


func _run() -> void:
	var golden_path := ""
	for arg in OS.get_cmdline_user_args():
		if str(arg).begins_with("--golden="):
			golden_path = str(arg).substr("--golden=".length())
	if golden_path == "" or not FileAccess.file_exists(golden_path):
		_fail("missing_golden_path")
		return
	var parsed: Variant = JSON.parse_string(FileAccess.get_file_as_string(golden_path))
	if typeof(parsed) != TYPE_DICTIONARY:
		_fail("golden_not_json_object")
		return
	var golden: Dictionary = parsed
	var object_samples: Variant = golden.get("object_samples", [])
	var terrain_samples: Variant = golden.get("terrain_samples", [])
	if typeof(object_samples) != TYPE_ARRAY or typeof(terrain_samples) != TYPE_ARRAY:
		_fail("golden_missing_samples")
		return

	var results := {
		"godot_version": str(Engine.get_version_info().get("string", "")),
		"objects": [],
		"terrain": [],
	}
	for raw in (object_samples as Array):
		if typeof(raw) != TYPE_DICTIONARY:
			_fail("invalid_object_sample")
			return
		var sample: Dictionary = raw
		var node := Node3D.new()
		node.name = "sample_" + str(sample.get("label", "object"))
		root.add_child(node)
		node.transform = CoordinateMapping.object_transform(sample)
		var t := node.global_transform
		results["objects"].append({
			"label": str(sample.get("label", "")),
			"object_id": str(sample.get("object_id", "")),
			"position": [t.origin.x, t.origin.y, t.origin.z],
			"basis": [
				[t.basis.x.x, t.basis.x.y, t.basis.x.z],
				[t.basis.y.x, t.basis.y.y, t.basis.y.z],
				[t.basis.z.x, t.basis.z.y, t.basis.z.z],
			],
		})
	for raw in (terrain_samples as Array):
		if typeof(raw) != TYPE_DICTIONARY:
			_fail("invalid_terrain_sample")
			return
		var sample: Dictionary = raw
		var node := Node3D.new()
		node.name = "terrain_" + str(sample.get("cell_index", "cell"))
		root.add_child(node)
		node.position = CoordinateMapping.terrain_vertex_world(
			int(sample.get("col", 0)), int(sample.get("row", 0)), float(sample.get("elevation", 0.0)))
		var t := node.global_transform
		results["terrain"].append({
			"cell_index": int(sample.get("cell_index", -1)),
			"position": [t.origin.x, t.origin.y, t.origin.z],
		})

	print("COORD_GOLDEN_JSON=" + JSON.stringify(results))
	quit(0)