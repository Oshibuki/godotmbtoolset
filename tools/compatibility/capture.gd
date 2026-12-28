extends Node


func vector(v: Vector3) -> Array:
	return [v.x, v.y, v.z]


func _ready() -> void:
	await RenderingServer.frame_post_draw
	var root := get_tree().current_scene
	var wall := root.get_node("Wall") as MeshInstance3D
	capture("before", root, wall)
	while wall.position == Vector3.ZERO:
		await RenderingServer.frame_post_draw
	capture("after", root, wall)
	if has_node("/root/IvanRuntime"):
		while not FileAccess.file_exists("/evidence/reads.done"):
			await RenderingServer.frame_post_draw
	get_tree().quit()


func capture(label: String, root: Node, wall: MeshInstance3D) -> void:
	var camera := get_viewport().get_camera_3d()
	var bounds := wall.global_transform * wall.get_aabb()
	var image := get_viewport().get_texture().get_image()
	var ivan := get_node_or_null("/root/IvanProbe")
	var path := "/evidence/" + label
	if image.save_png(path + ".png") != OK:
		get_tree().quit(1)
		return
	var evidence := {
		"image": label + ".png",
		"sha256": FileAccess.get_sha256(path + ".png"),
		"release": OS.has_feature("release") and not OS.has_feature("editor"),
		"np_extension": ResourceLoader.exists("res://MCPToolkitSpikeExtension.gd"),
		"np_runtime_node": get_node_or_null("/root/MCPRuntimeServer") != null,
		"sat_resource": ResourceLoader.exists("res://addons/godot_mcp/game_bridge/mcp_game_bridge.gd"),
		"sat_runtime_node": get_node_or_null("/root/MCPGameBridge") != null,
		"debugger_active": EngineDebugger.is_active(),
		"ivan_runtime": ivan.call("ReadRuntime") if ivan else null,
		"scene_revision": root.get_meta("scene_revision"),
		"camera": {"position": vector(camera.global_position), "rotation": vector(camera.global_rotation),
			"fov": camera.fov, "near": camera.near, "far": camera.far},
		"world_bounds": {"min": vector(bounds.position), "max": vector(bounds.end)},
		"runtime_state": {"object_id": wall.get_meta("object_id"), "position": vector(wall.global_position)},
		"in_frustum": camera.is_position_in_frustum(wall.global_position),
	}
	var file := FileAccess.open(path + ".json", FileAccess.WRITE)
	file.store_string(JSON.stringify(evidence))
	file.close()
	print("SPIKE captured ", label)
