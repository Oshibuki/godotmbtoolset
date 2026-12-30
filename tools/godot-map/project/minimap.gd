@tool
extends Control

# Top-down mini-map overlay for the Godot map projection. It draws a bounded
# 2D footprint of the real scene objects plus the live camera coverage rectangle,
# and emits jump_requested when the user clicks an area so the main camera can
# move there. It is presentation-only and never mutates canonical state.

signal jump_requested(native_x: float, native_y: float)

var native_scale := 0.1
var bounds_min := Vector2(-50.0, -50.0)
var bounds_max := Vector2(50.0, 50.0)
var objects: Array = []
var camera_footprint: Array = []

# objects: [{x,y,kind,name}] in native coordinates
# camera_footprint: [[x,y],[x,y],[x,y],[x,y]] native coordinates (ground plane polygon)

func _ready() -> void:
	mouse_filter = Control.MOUSE_FILTER_STOP
	custom_minimum_size = Vector2(190, 190)
	size_flags_horizontal = Control.SIZE_SHRINK_END
	size_flags_vertical = Control.SIZE_SHRINK_END


func set_scene(native_scale_value: float, min_value: Vector2, max_value: Vector2,
		obj_data: Array, footprint: Array) -> void:
	native_scale = native_scale_value
	bounds_min = min_value
	bounds_max = max_value
	objects = obj_data
	camera_footprint = footprint
	queue_redraw()


func _to_canvas(native_pos: Vector2) -> Vector2:
	var w := size.x - 8.0
	var h := size.y - 8.0
	var nx := (native_pos.x - bounds_min.x) / maxf(bounds_max.x - bounds_min.x, 1.0)
	var ny := (native_pos.y - bounds_min.y) / maxf(bounds_max.y - bounds_min.y, 1.0)
	return Vector2(4.0 + nx * w, 4.0 + (1.0 - ny) * h)


func _to_native(canvas_pos: Vector2) -> Vector2:
	var w := size.x - 8.0
	var h := size.y - 8.0
	var nx := clampf((canvas_pos.x - 4.0) / w, 0.0, 1.0)
	var ny := clampf(1.0 - (canvas_pos.y - 4.0) / h, 0.0, 1.0)
	return Vector2(
		bounds_min.x + nx * (bounds_max.x - bounds_min.x),
		bounds_min.y + ny * (bounds_max.y - bounds_min.y))


func _draw() -> void:
	var bg := Color(0.035, 0.06, 0.09, 0.9)
	var border := Color(0.30, 0.43, 0.57, 0.9)
	draw_rect(Rect2(Vector2.ZERO, size), bg)
	draw_rect(Rect2(Vector2(2, 2), size - Vector2(4, 4)), border, false, 1.0)

	# Object footprint dots, coloured by kind.
	for item in objects:
		if typeof(item) != TYPE_DICTIONARY:
			continue
		var pos := _to_canvas(Vector2(float(item.get("x", 0.0)), float(item.get("y", 0.0))))
		var color := Color("#8fa4bb")
		match str(item.get("kind", "")):
			"Prop":
				color = Color("#f2994a")
			"Plant":
				color = Color("#55c97a")
			"Entry":
				color = Color("#37d7e6")
		draw_circle(pos, 1.6, color)

	# Camera coverage polygon.
	if camera_footprint.size() == 4:
		var polygon := PackedVector2Array()
		for point in camera_footprint:
			polygon.append(_to_canvas(Vector2(float(point[0]), float(point[1]))))
		draw_colored_polygon(polygon, Color(0.30, 0.64, 1.0, 0.16))
		draw_polyline(polygon, Color(0.55, 0.82, 1.0, 0.9), 1.4)

	# Title + hint.
	var title: Font = ThemeDB.fallback_font
	draw_string(title, Vector2(8, 14), "MINIMAP  |  click to jump", HORIZONTAL_ALIGNMENT_LEFT,
		-1, 10, Color("#8fa4bb"))


func _gui_input(event: InputEvent) -> void:
	if event is InputEventMouseButton:
		var button := event as InputEventMouseButton
		if button.button_index == MOUSE_BUTTON_LEFT and button.pressed:
			var native := _to_native(button.position)
			jump_requested.emit(native.x, native.y)
			accept_event()
