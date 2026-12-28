extends Node3D

const SCENE_REVISION := 7
const VIEWPORT_SIZE := Vector2i(640, 360)
const WORLD_MIN := Vector3(-4, 0, -4)
const WORLD_MAX := Vector3(4, 2, 1)

var camera: Camera3D
var objects: Dictionary = {}
var object_colors := {
	"spawn-a": Color("#2f80ed"),
	"spawn-b": Color("#f2994a"),
	"wall-17": Color("#eb5757"),
	"route-03": Color("#27ae60"),
	"cover-22": Color("#9b51e0"),
}


func _ready() -> void:
	_build_scene()
	await get_tree().process_frame
	await get_tree().process_frame
	var frames := []
	for view in _views():
		frames.append(await _capture(view))
	var manifest := {
		"schema_version": 1,
		"fixture": "grouped-visual-evidence",
		"group_id": "battle-layout-v1",
		"scene_revision": SCENE_REVISION,
		"expected_object_ids": objects.keys(),
		"frames": frames,
	}
	var manifest_file := FileAccess.open("/evidence/evidence.json", FileAccess.WRITE)
	manifest_file.store_string(JSON.stringify(manifest))
	manifest_file.close()
	var complete := FileAccess.open("/evidence/complete", FileAccess.WRITE)
	complete.store_string("visual evidence captured\n")
	complete.close()
	get_tree().quit()


func _build_scene() -> void:
	var environment := WorldEnvironment.new()
	var environment_data := Environment.new()
	environment_data.background_mode = Environment.BG_COLOR
	environment_data.background_color = Color("#17202b")
	environment_data.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	environment_data.ambient_light_color = Color("#ffffff")
	environment_data.ambient_light_energy = 0.7
	environment.environment = environment_data
	add_child(environment)

	var light := DirectionalLight3D.new()
	light.rotation_degrees = Vector3(-55, -25, 0)
	light.light_energy = 1.0
	add_child(light)

	var ground := MeshInstance3D.new()
	var ground_mesh := PlaneMesh.new()
	ground_mesh.size = Vector2(12, 12)
	ground.mesh = ground_mesh
	ground.material_override = _material(Color("#34495e"))
	ground.position = Vector3(0, 0, -1)
	add_child(ground)

	camera = Camera3D.new()
	camera.current = true
	camera.fov = 55
	camera.near = 0.05
	camera.far = 30
	add_child(camera)

	_add_object("spawn-a", Vector3(-2.4, 0.55, -1.3), Vector3(0.8, 1.1, 0.8))
	_add_object("spawn-b", Vector3(2.4, 0.55, -1.3), Vector3(0.8, 1.1, 0.8))
	_add_object("wall-17", Vector3(0, 1.0, 0), Vector3(2.2, 2.0, 0.55))
	_add_object("route-03", Vector3(0, 0.35, -3.0), Vector3(0.55, 0.7, 0.55))
	_add_object("cover-22", Vector3(0, 1.0, -2.2), Vector3(0.7, 1.4, 0.7))


func _add_object(object_id: String, position: Vector3, size: Vector3) -> void:
	var mesh_instance := MeshInstance3D.new()
	var mesh := BoxMesh.new()
	mesh.size = size
	mesh_instance.mesh = mesh
	mesh_instance.material_override = _material(object_colors[object_id])
	mesh_instance.position = position
	mesh_instance.set_meta("object_id", object_id)
	add_child(mesh_instance)
	objects[object_id] = mesh_instance

	var body := StaticBody3D.new()
	body.position = position
	body.set_meta("object_id", object_id)
	var collision := CollisionShape3D.new()
	var shape := BoxShape3D.new()
	shape.size = size
	collision.shape = shape
	body.add_child(collision)
	add_child(body)


func _material(color: Color) -> StandardMaterial3D:
	var material := StandardMaterial3D.new()
	material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	material.albedo_color = color
	return material


func _views() -> Array:
	return [
		{
			"name": "overview",
			"position": Vector3(0, 2.8, 7.0),
			"target": Vector3(0, 0.9, -0.9),
		},
		{
			"name": "team-a",
			"position": Vector3(-5.5, 2.5, 3.5),
			"target": Vector3(-0.5, 0.8, -1.4),
		},
		{
			"name": "route",
			"position": Vector3(5.0, 5.5, 5.0),
			"target": Vector3(0.2, 0.4, -2.0),
		},
	]


func _capture(view: Dictionary) -> Dictionary:
	camera.position = view["position"]
	camera.look_at(view["target"], Vector3.UP)
	await get_tree().process_frame
	await get_tree().process_frame
	var image := get_viewport().get_texture().get_image()
	var name: String = view["name"]
	var png_path := "/evidence/" + name + ".png"
	image.save_png(png_path)
	var frame := {
		"name": name,
		"image": name + ".png",
		"scene_revision": SCENE_REVISION,
		"camera": {
			"position": _vector(camera.global_position),
			"rotation": _vector(camera.global_rotation),
			"fov": camera.fov,
			"near": camera.near,
			"far": camera.far,
		},
		"world_bounds": {"min": _vector(WORLD_MIN), "max": _vector(WORLD_MAX)},
		"visible_object_ids": [],
		"occluded_object_ids": [],
		"object_samples": [],
		"occlusion_witnesses": [],
		"logs": [],
		"warnings": [],
	}
	var state := get_world_3d().direct_space_state
	for object_id in objects:
		var node: MeshInstance3D = objects[object_id]
		var world_position: Vector3 = node.global_position
		var screen := camera.unproject_position(world_position)
		var pixel := Vector2i(round(screen.x), round(screen.y))
		var in_frustum := camera.is_position_in_frustum(world_position)
		var query := PhysicsRayQueryParameters3D.create(camera.global_position, world_position)
		query.collide_with_areas = false
		var hit := state.intersect_ray(query)
		var hit_id := ""
		if not hit.is_empty() and hit["collider"].has_meta("object_id"):
			hit_id = str(hit["collider"].get_meta("object_id"))
		var visible: bool = in_frustum and hit_id == object_id
		var occluded: bool = in_frustum and not visible and hit_id != ""
		if visible:
			frame["visible_object_ids"].append(object_id)
		elif occluded:
			frame["occluded_object_ids"].append(object_id)
			frame["occlusion_witnesses"].append({
				"object_id": object_id,
				"blocking_object_id": hit_id,
				"method": "camera_center_ray",
			})
		var sample_color := Color(0, 0, 0, 1)
		if pixel.x >= 0 and pixel.x < image.get_width() and pixel.y >= 0 and pixel.y < image.get_height():
			sample_color = image.get_pixel(pixel.x, pixel.y)
		frame["object_samples"].append({
			"object_id": object_id,
			"pixel": [pixel.x, pixel.y],
			"color": _color(sample_color),
			"in_frustum": in_frustum,
			"visible": visible,
			"hit_object_id": hit_id,
		})
	var output := FileAccess.open("/evidence/" + name + ".json", FileAccess.WRITE)
	output.store_string(JSON.stringify(frame))
	output.close()
	print("VISUAL captured ", name, " visible=", frame["visible_object_ids"], " occluded=", frame["occluded_object_ids"])
	return frame


func _vector(value: Vector3) -> Array:
	return [snappedf(value.x, 0.001), snappedf(value.y, 0.001), snappedf(value.z, 0.001)]


func _color(value: Color) -> Array:
	return [round(value.r * 255), round(value.g * 255), round(value.b * 255), round(value.a * 255)]
