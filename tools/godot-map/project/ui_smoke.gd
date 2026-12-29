extends SceneTree

# Optional callback-level interaction smoke for tools/godot-map/accept.py.
# It is not the main scene. It instantiates the real main.tscn, invokes the same
# handlers wired to the GUI buttons, and checks the real backend snapshots. The
# left-click pick check sends one synthetic InputEventMouseButton to the real
# viewport handler; no screenshot pixels or backend responses are mocked.

var checks: Dictionary = {}


func _initialize() -> void:
	_run.call_deferred()


func _wait(frames: int = 4) -> void:
	for _i in range(frames):
		await process_frame


func _fail(message: String) -> void:
	print("UI_SMOKE_FAIL=" + message)
	quit(1)


func _run() -> void:
	var packed: PackedScene = load("res://main.tscn")
	var main: Control = packed.instantiate()
	root.add_child(main)
	await _wait(5)
	if main.revision != 0 or main.object_count != 624:
		_fail("snapshot not loaded")
		return
	if bool(main.validation.get("ai_mesh_stale", true)):
		_fail("initial snapshot is not AI fresh")
		return
	if not main.terrain_available or main.terrain_status != "available":
		_fail("real terrain is not available: status=%s diagnostic=%s" % [
			main.terrain_status, main.terrain_diagnostic])
		return
	if main.terrain_width != 101 or main.terrain_height != 101:
		_fail("terrain dimensions are not 101x101")
		return
	if not main.terrain_mesh_present or main.terrain_vertex_count != 10201 or main.terrain_triangle_count != 20000:
		_fail("real 101x101 terrain mesh was not built")
		return
	checks["terrain_available"] = main.terrain_available
	checks["terrain_status"] = main.terrain_status
	checks["terrain_dimensions"] = [main.terrain_width, main.terrain_height]
	checks["terrain_mesh_present"] = main.terrain_mesh_present
	checks["terrain_vertex_count"] = main.terrain_vertex_count
	checks["terrain_triangle_count"] = main.terrain_triangle_count
	checks["terrain_material_layers"] = main.terrain_material_layers.duplicate()

	var prop_id := ""
	for item in main.objects:
		if str(item.get("kind", "")) == "Prop":
			prop_id = str(item["id"])
			break
	if prop_id == "":
		_fail("no Prop")
		return
	main._select_object(prop_id)
	var hash0: String = main.content_hash
	var pos0: Dictionary = main.selected_object["position"].duplicate()

	# Real viewport pick handler: deselect, then send a synthetic left-click at the
	# selected Prop's projected marker location.
	main._select_object("")
	var center: Vector3 = main._marker_center(main._find_object(prop_id))
	var projected: Vector2 = main.camera.unproject_position(center)
	var event := InputEventMouseButton.new()
	event.button_index = MOUSE_BUTTON_LEFT
	event.pressed = true
	event.position = projected
	main._on_viewport_gui_input(event)
	checks["pick_click_selected_same_prop"] = main.selected_id == prop_id
	if main.selected_id != prop_id:
		_fail("synthetic left click did not pick the projected Prop")
		return

	# Zero-offset error is shown in the status area and leaves state unchanged.
	main.spin_x.value = 0.0
	main.spin_y.value = 0.0
	main.spin_z.value = 0.0
	main._on_commit_pressed()
	await process_frame
	checks["no_change_status"] = main.status_label.text
	checks["no_change_kept_revision"] = main.revision == 0
	if main.revision != 0 or not main.status_label.text.contains("no_change"):
		_fail("zero-offset commit was not rejected in the GUI")
		return

	# Commit Move: the same callback wired to the Commit Move button.
	main.spin_y.value = 5.0
	main._on_commit_pressed()
	await _wait(2)
	checks["commit_status"] = main.status_label.text
	checks["commit_revision"] = main.revision
	checks["commit_stale"] = bool(main.validation.get("ai_mesh_stale", false))
	checks["commit_can_export"] = bool(main.validation.get("can_export", false))
	checks["commit_pos_y"] = main.selected_object["position"]["y"]
	checks["commit_moved_by_five"] = absf(
		float(main.selected_object["position"]["y"]) - (float(pos0["y"]) + 5.0)) <= 1e-4
	if main.revision != 1 or not checks["commit_stale"] or not checks["commit_moved_by_five"]:
		_fail("Commit Move callback did not commit the real revision 1 move")
		return

	# Export callback: real staging + validation shown in the export area.
	main._on_export_pressed()
	await _wait(2)
	checks["export_status"] = main.status_label.text
	checks["export_validated"] = bool(main.last_export.get("validated", false))
	checks["export_staged_path"] = str(main.last_export.get("staged_path", ""))
	checks["export_label"] = main.export_label.text
	checks["export_gates"] = main.last_export.get("gates", {})
	if not checks["export_validated"]:
		_fail("Export callback did not validate the staged SCO")
		return
	if not checks["export_staged_path"].ends_with("/scn_multi_scene_1.sco"):
		_fail("Export callback did not report the staged SCO path")
		return

	# Focus / Overview callbacks.
	var focus_center_before: Vector3 = main.orbit_center
	main._on_focus_pressed()
	checks["focus_moved_center"] = main.orbit_center.distance_to(focus_center_before) > 0.01
	main._on_overview_pressed()
	checks["overview_center"] = main.orbit_center.distance_to(main.overview_center) < 0.01
	if not checks["focus_moved_center"] or not checks["overview_center"]:
		_fail("Focus/Overview callbacks did not change the camera")
		return

	# Undo callback.
	main._on_undo_pressed()
	await _wait(2)
	checks["undo_status"] = main.status_label.text
	checks["undo_revision"] = main.revision
	checks["undo_hash_restored"] = main.content_hash == hash0
	checks["undo_stale"] = bool(main.validation.get("ai_mesh_stale", true))
	checks["undo_position_restored"] = main.selected_object["position"]["y"] == pos0["y"]
	if main.revision != 2 or not checks["undo_hash_restored"] or checks["undo_stale"]:
		_fail("Undo callback did not restore the initial state")
		return
	if not checks["undo_position_restored"]:
		_fail("Undo callback did not restore the Prop position")
		return

	# Empty undo error stays in the status area and does not change state.
	main._on_undo_pressed()
	await _wait(2)
	checks["no_undo_status"] = main.status_label.text
	checks["no_undo_kept_revision"] = main.revision == 2
	if main.revision != 2 or not main.status_label.text.contains("no_undo"):
		_fail("empty undo was not rejected in the GUI")
		return

	# Quick Y +5 / Y -5 callbacks.
	main._on_plus_y_pressed()
	await _wait(2)
	checks["quick_plus_revision"] = main.revision
	if main.revision != 3:
		_fail("Y +5 quick callback did not commit revision 3")
		return
	main._on_minus_y_pressed()
	await _wait(2)
	checks["quick_minus_revision"] = main.revision
	checks["quick_minus_hash_restored"] = main.content_hash == hash0
	if main.revision != 4 or not checks["quick_minus_hash_restored"]:
		_fail("Y -5 quick callback did not restore the initial hash at revision 4")
		return

	print("UI_SMOKE_PASS=" + JSON.stringify(checks))
	quit(0)