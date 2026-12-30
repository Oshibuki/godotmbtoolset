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

	var initial_hash: String = main.content_hash
	# Real inbox commands reopen a question-only MCP process and preserve scene state.
	var ask: Dictionary = main._run_backend(["ask-question", "--revision", str(main.revision), "--question", "Which spawn should remain clear?"])
	if ask.get("ok", false) != true:
		_fail("could not ask clarification")
		return
	var question_id: String = str(ask.get("result", {}).get("question_id", ""))
	main._on_questions_refresh_pressed()
	checks["questions_visible"] = main.question_list.item_count > 0
	var question_index := -1
	for index in range(main._questions.size()):
		if str(main._questions[index].get("question_id", "")) == question_id:
			question_index = index
	if question_index < 0:
		_fail("clarification missing from inbox")
		return
	main.question_list.select(question_index)
	main._on_question_selected(question_index)
	main.question_answer.text = "Keep both clear"
	main._on_question_answer_pressed()
	var answered: Dictionary = main._run_backend(["list-questions", "--question-id", question_id])
	checks["question_answer_persisted"] = answered.get("ok", false) == true and str(answered.get("result", {}).get("questions", [{}])[0].get("answer", "")) == "Keep both clear"
	checks["questions_no_scene_mutation"] = main.revision == 0 and main.content_hash == initial_hash
	main.search_input.text = "destroy_castle_b"
	main._apply_search_filters()
	checks["search_name_total"] = main.search_filtered_ids.size() > 0 and main.search_list.item_count > 0
	checks["search_summary_has_total"] = main.search_summary_label.text.contains("matching stable IDs") or main.search_summary_label.text.contains("个匹配")
	var kind_index := 1
	for index in range(main.kind_filter.item_count):
		if main.kind_filter.get_item_text(index) == "Prop":
			kind_index = index
			break
	main.kind_filter.select(kind_index)
	main._apply_search_filters()
	checks["search_combined_prop"] = main.search_filtered_ids.size() > 0
	var plant_index := 1
	for index in range(main.kind_filter.item_count):
		if main.kind_filter.get_item_text(index) == "Plant":
			plant_index = index
			break
	main.kind_filter.select(plant_index)
	main._apply_search_filters()
	checks["search_combined_empty"] = main.search_filtered_ids.is_empty() and main.search_list.item_count == 0
	var first_match_id: String = ""
	for item in main.objects:
		if str(item.get("name", "")) == "spr_destroy_castle_b":
			first_match_id = str(item["id"])
			break
	if first_match_id != "":
		var match_position: Dictionary = main._find_object(first_match_id).get("position", {})
		main.kind_filter.select(kind_index)
		main.region_filter_check.button_pressed = true
		for axis_index in range(3):
			var value := float(match_position.get(["x", "y", "z"][axis_index], 0.0))
			main.region_min_spins[axis_index].value = value - 1.0
			main.region_max_spins[axis_index].value = value + 1.0
		main._apply_search_filters()
		checks["search_combined_region"] = main.search_filtered_ids.has(first_match_id)
		main.region_filter_check.button_pressed = false
	main.kind_filter.select(0)
	main.search_input.text = "zzz_no_match"
	main._apply_search_filters()
	checks["search_empty"] = main.search_filtered_ids.is_empty() and main.search_list.item_count == 0
	checks["search_empty_label"] = main.search_page_label.text.contains("0 matches")
	main.search_input.text = "big_bush"
	main._apply_search_filters()
	checks["search_pagination_first"] = main.search_filtered_ids.size() > 0 and main.search_list.item_count == 20 and main.search_page == 0
	main._on_search_next_pressed()
	checks["search_pagination_next"] = main.search_page == 1 and main.search_list.item_count == 20
	for _i in range(4):
		main._on_search_next_pressed()
	checks["search_pagination_last"] = main.search_page > 0 and main.search_next_button.disabled
	checks["search_pagination_label"] = main.search_page_label.text.contains("Page") and main.search_page_label.text.contains("matches")
	main._on_search_prev_pressed()
	checks["search_pagination_prev"] = main.search_page == 4 and not main.search_prev_button.disabled
	main.search_input.text = ""
	main.status_filter.select(1)
	main._apply_search_filters()
	checks["search_status_entry_filter"] = main.search_filtered_ids.size() > 0
	main.status_filter.select(0)
	main.search_input.text = "destroy_castle_b"
	main._apply_search_filters()
	var selected_match := ""
	if main.search_filtered_ids.size() >= 3:
		selected_match = str(main.search_filtered_ids[2])
		main.search_list.select(0)
		main._on_search_result_selected(0)
		checks["search_select_first"] = main.selected_id == str(main.search_filtered_ids[0])
		checks["search_select_list_row"] = main.search_list.get_selected_items().size() == 1 and main.search_list.get_selected_items()[0] == 0
		var target_center: Vector3 = main._marker_center(main._find_object(main.selected_id))
		checks["search_select_focus"] = main.orbit_center.distance_to(target_center) < 0.01
		main._select_object(selected_match)
		var selected_rows: PackedInt32Array = main.search_list.get_selected_items()
		checks["search_3d_selection_sync"] = main.selected_id == selected_match and selected_rows.size() == 1 and selected_rows[0] == 2
	checks["search_state_unchanged"] = main.revision == 0 and main.content_hash == initial_hash
	main.search_input.text = ""
	main.kind_filter.select(0)
	main.status_filter.select(0)
	main.region_filter_check.button_pressed = false
	main._apply_search_filters()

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

	# Ground-plane Prop drag: preview-only ghost, cancel keeps state, commit advances once.
	main._select_object(prop_id)
	var hash_before_drag: String = main.content_hash
	main._begin_drag()
	checks["drag_ghost_visible"] = main.drag_ghost.visible
	main._update_drag_to(Vector2(main.subviewport.size.x * 0.6, main.subviewport.size.y * 0.6))
	checks["drag_preview_only"] = main.revision == 4 and main.content_hash == hash_before_drag
	if not checks["drag_preview_only"] or not checks["drag_ghost_visible"]:
		_fail("drag preview mutated state or did not show the ghost")
		return
	main._cancel_pending_drag()
	checks["drag_cancel_no_mutation"] = main.revision == 4 and main.content_hash == hash_before_drag \
		and not main.drag_ghost.visible
	main._begin_drag()
	main._update_drag_to(Vector2(main.subviewport.size.x * 0.75, main.subviewport.size.y * 0.75))
	main._commit_pending_drag()
	await _wait(2)
	checks["drag_commit_revision"] = main.revision
	checks["drag_commit_changed_hash"] = main.content_hash != hash_before_drag
	if main.revision != 5 or not checks["drag_commit_changed_hash"]:
		_fail("drag commit did not advance revision 5 with a new hash")
		return

	# Redo after an undo re-applies the undone commit as a new monotonic commit.
	main._on_undo_pressed()
	await _wait(2)
	checks["redo_pre_undo_revision"] = main.revision
	if main.revision != 6:
		_fail("undo before redo did not reach revision 6")
		return
	main._on_redo_pressed()
	await _wait(2)
	checks["redo_final_revision"] = main.revision
	if main.revision != 7:
		_fail("redo did not advance to revision 7")
		return

	# Export center: list-runs and revalidate-run go through the real backend.
	main._on_export_pressed()
	await _wait(2)
	checks["export_center_runs_listed"] = main._staged_runs.size() >= 1 and main.export_center_list.item_count >= 1
	if not checks["export_center_runs_listed"]:
		_fail("export center did not list the staged run")
		return
	checks["export_center_has_current_run"] = false
	for run_value in main._staged_runs:
		if typeof(run_value) == TYPE_DICTIONARY and int((run_value as Dictionary).get("revision", -1)) == main.revision:
			checks["export_center_has_current_run"] = true
	if not checks["export_center_has_current_run"]:
		_fail("export center did not list the current revision staged run")
	var selected: PackedInt32Array = main.export_center_list.get_selected_items()
	if selected.is_empty():
		main.export_center_list.select(0)
		selected = main.export_center_list.get_selected_items()
	if selected.is_empty():
		_fail("no staged run selected for revalidate")
		return
	var run_id := str(main.export_center_list.get_item_metadata(selected[0]))
	var resp: Dictionary = main._run_backend(["revalidate-run", "--run-id", run_id])
	print("REVALIDATE_RAW=" + JSON.stringify(resp))
	checks["export_center_revalidate_status"] = bool(resp.get("ok", false)) and bool(resp.get("matches", false))
	if not checks["export_center_revalidate_status"]:
		_fail("revalidate did not confirm the staged run matches")
		return

	# Savepoint create + resume go through the real backend.
	main._select_object(prop_id)
	main._on_savepoint_create_pressed()
	await _wait(2)
	checks["savepoint_created"] = main.savepoint_id_input.text.length() == 36 and (main.savepoint_status.text.contains("created") or main.savepoint_status.text.contains("创建"))
	if not checks["savepoint_created"]:
		_fail("savepoint was not created")
		return
	var saved_id: String = main.savepoint_id_input.text
	main._on_savepoint_resume_pressed()
	await _wait(2)
	checks["savepoint_resume_status"] = main.savepoint_status.text.contains("inspection only") or main.savepoint_status.text.contains("仅检查")
	if not checks["savepoint_resume_status"]:
		_fail("savepoint resume did not report the candidate")
		return
	checks["savepoint_no_mutation"] = main.revision == 7
	if main.revision != 7:
		_fail("savepoint resume mutated canonical revision")
		return

	# Recent private projects registry is populated read-only from the backend.
	checks["recent_listed"] = main.recent_list.item_count >= 1
	if not checks["recent_listed"]:
		_fail("recent private projects were not listed")
		return

	# Command palette: Ctrl+K opens, filter narrows, Enter executes.
	main._show_command_palette()
	checks["palette_visible"] = main.command_palette.visible
	if not checks["palette_visible"]:
		_fail("command palette did not open")
		return
	main.command_search.text = "undo"
	main._on_command_search_changed("undo")
	checks["palette_filtered"] = main.command_list.item_count == 1 and main.command_list.get_item_text(0).contains("Undo") or main.command_list.get_item_text(0).contains("撤销")
	if not checks["palette_filtered"]:
		_fail("command palette did not filter to Undo")
		return
	main.command_list.select(0)
	main._on_command_selected(0)
	checks["palette_hidden_after_select"] = not main.command_palette.visible
	checks["palette_undo_status"] = main.status_label.text.contains("Undo") or main.status_label.text.contains("撤销")
	if not checks["palette_hidden_after_select"] or not checks["palette_undo_status"]:
		_fail("command palette did not execute Undo")
		return

	# Camera presets move the camera without canonical mutation.
	var center_before: Vector3 = main.orbit_center
	main._camera_preset("topdown")
	checks["preset_topdown_pitch"] = main.orbit_pitch > 1.4
	main._camera_preset("overview")
	checks["preset_overview_center"] = main.orbit_center.distance_to(main.overview_center) < 0.01
	if not checks["preset_topdown_pitch"] or not checks["preset_overview_center"]:
		_fail("camera presets did not move the camera")
		return
	checks["preset_no_mutation"] = main.revision == 8

	# Bookmark add + jump.
	main._on_bookmark_add_pressed()
	checks["bookmark_added"] = main._bookmarks.size() == 1 and main.bookmark_list_container.item_count == 1
	var saved_center: Vector3 = main.orbit_center
	main.orbit_center = main.overview_center
	main._on_bookmark_jump_pressed()
	checks["bookmark_jump"] = main.orbit_center.distance_to(saved_center) < 0.01
	if not checks["bookmark_added"] or not checks["bookmark_jump"]:
		_fail("bookmark add/jump did not work")
		return

	# Multi-select: additive Shift+click toggles into selected_objects.
	var prop_ids: Array = []
	for item in main.objects:
		if str(item.get("kind", "")) == "Prop":
			prop_ids.append(str(item["id"]))
			if prop_ids.size() >= 2:
				break
	main._toggle_multi_select(prop_ids[0])
	main._toggle_multi_select(prop_ids[1])
	checks["multi_select_count"] = main.selected_objects.size() == 2
	if not checks["multi_select_count"]:
		_fail("multi-select did not accumulate 2 Props")
		return

	# Batch preview shows ghosts for the selected Props without mutation.
	var rev_before_batch: int = main.revision
	main._on_batch_preview_pressed()
	var ghost_visible_count := 0
	for node in main.batch_ghosts:
		if node != null and node.visible:
			ghost_visible_count += 1
	checks["batch_preview_ghosts"] = ghost_visible_count == 2 and main.revision == rev_before_batch
	if not checks["batch_preview_ghosts"]:
		_fail("batch preview did not show 2 ghosts without mutation")
		return

	# Batch commit advances revision by 2 (one per Prop) with new hash.
	main._on_batch_commit_pressed()
	await _wait(3)
	checks["batch_commit_revision"] = main.revision
	checks["batch_commit_advanced"] = main.revision == rev_before_batch + 2
	if not checks["batch_commit_advanced"]:
		_fail("batch commit did not advance revision by 2")
		return

	# Savepoint browser: create a savepoint then refresh the browser list.
	main._select_object(prop_id)
	main._on_savepoint_create_pressed()
	await _wait(2)
	checks["savepoint_browser_has_item"] = main.savepoint_browser_list.item_count >= 1
	if not checks["savepoint_browser_has_item"]:
		_fail("savepoint browser did not list the created savepoint")
		return
	checks["savepoint_browser_no_mutation"] = main.revision == rev_before_batch + 2

	# AI assistant: generate plan from natural language, preview ghosts, approve commits.
	var rev_before_ai: int = main.revision
	var first_prop_name: String = ""
	var prop_obj: Dictionary = main._find_object(prop_id) if prop_id != "" else {}
	if not prop_obj.is_empty():
		first_prop_name = str(prop_obj.get("name", ""))
	if first_prop_name == "":
		_fail("could not find a Prop name for AI test")
		return
	main.ai_input.text = "move %s by dY=5" % prop_id
	main._on_ai_generate_pressed()
	checks["ai_plan_generated"] = (main.ai_plan_text.text.contains("action=move") or main.ai_plan_text.text.contains("操作=move")) and main.ai_objects_list.item_count == 1
	var ai_ghost_visible := 0
	for node in main.ai_ghosts:
		if node != null and node.visible:
			ai_ghost_visible += 1
	checks["ai_preview_ghosts"] = ai_ghost_visible > 0 and main.revision == rev_before_ai
	if not checks["ai_plan_generated"] or not checks["ai_preview_ghosts"]:
		_fail("AI plan did not generate or preview correctly")
		return
	main._on_ai_approve_pressed()
	await _wait(5)
	checks["ai_commit_advanced"] = main.revision > rev_before_ai
	if not checks["ai_commit_advanced"]:
		_fail("AI approve did not commit through MCP")
		return
	# AI history records the approved operation.
	checks["ai_history_recorded"] = main._ai_history.size() >= 1 and main._ai_history[-1].get("outcome", "") == "approved"
	# AI edit plan loads offsets into input for regeneration.
	main.ai_input.text = "move %s by dY=3" % prop_id
	main._on_ai_generate_pressed()
	var editable_plan: Dictionary = main._ai_plan.duplicate(true)
	var edit_revision: int = main.revision
	main._on_ai_edit_pressed()
	checks["ai_edit_loads_offsets"] = main.ai_input.text.contains("dY=")
	main._on_ai_generate_pressed()
	checks["ai_edit_regenerates_target"] = main._ai_plan.get("objects", []) == editable_plan.get("objects", []) and main._ai_plan.get("params", {}) == editable_plan.get("params", {}) and main.revision == edit_revision
	# Stale revision check: plan basis revision should be recorded.
	checks["ai_plan_has_basis_revision"] = not main._ai_plan.is_empty() and main._ai_plan.has("basis_revision")
	var no_edit_revision: int = main.revision
	main._on_ai_reject_pressed()
	main._on_ai_approve_pressed()
	checks["ai_rejected_plan_blocked"] = main._ai_plan.is_empty() and main.ai_objects_list.item_count == 0 and main.revision == no_edit_revision and main._ai_history[-1].get("outcome", "") == "rejected"
	main.ai_input.text = "move %s dY=5" % prop_id
	main._on_ai_generate_pressed()
	main.ai_input.text = "move %s" % prop_id
	main._on_ai_generate_pressed()
	main._on_ai_approve_pressed()
	checks["ai_missing_offsets_blocked"] = main._ai_plan.is_empty() and main.revision == no_edit_revision
	var duplicate_name := ""
	var names: Dictionary = {}
	for item in main.objects:
		if str(item.get("kind", "")) == "Prop":
			var object_name: String = str(item.get("name", ""))
			if names.has(object_name):
				duplicate_name = object_name
				break
			names[object_name] = true
	if duplicate_name == "":
		_fail("fixture has no ambiguous Prop name")
		return
	main.ai_input.text = "move %s dY=5" % prop_id
	main._on_ai_generate_pressed()
	main.ai_input.text = "move %s dY=5" % duplicate_name
	main._on_ai_generate_pressed()
	main._on_ai_approve_pressed()
	checks["ai_ambiguous_target_blocked"] = main._ai_plan.is_empty() and main.ai_objects_list.item_count == 0 and main.revision == no_edit_revision

	# Evidence dashboard: reads G1-G5 status from docs/evidence (read-only).
	checks["evidence_gates_listed"] = main.evidence_gates_list.item_count >= 1
	if not checks["evidence_gates_listed"]:
		_fail("evidence dashboard did not list G1-G5 gates")
		return
	checks["evidence_summary_has_status"] = main.evidence_summary.text.contains("PASS") or main.evidence_summary.text.contains("NOT VERIFIED")

	# Test launcher: shows the test script path.
	main._on_test_launch_pressed()
	checks["test_launcher_shows_path"] = main.test_launcher_status.text.contains("Test flow script") or main.test_launcher_status.text.contains("测试流程脚本")
	if not checks["test_launcher_shows_path"]:
		_fail("test launcher did not show the script path")
		return

	# Duplicate: duplicate a Prop, verify count increases (delete covered by MapCore).
	var rev_before_dup: int = main.revision
	var count_before: int = main.object_count
	main._select_object(prop_id)
	main._on_duplicate_pressed()
	await _wait(3)
	checks["duplicate_advanced"] = main.revision > rev_before_dup
	checks["duplicate_count_increased"] = main.object_count > count_before
	if not checks["duplicate_advanced"] or not checks["duplicate_count_increased"]:
		_fail("duplicate did not advance revision or increase object count")
		return

	# Overlay toggles: Entry/Passage/AI mesh canonical/advisory info.
	checks["overlay_info_shown"] = (main.overlay_info_label.text.contains("canonical") or main.overlay_info_label.text.contains("canonical")) and (main.overlay_info_label.text.contains("advisory") or main.overlay_info_label.text.contains("advisory"))
	if not checks["overlay_info_shown"]:
		_fail("overlay info did not show canonical/advisory labels")
		return
	# Passage markers exist in passages_root.
	checks["passage_markers_built"] = main.passages_root != null and main.passages_root.get_child_count() > 0
	# AI mesh wireframe root exists and has content.
	checks["ai_mesh_root_built"] = main.ai_mesh_root != null and main.ai_mesh_root.get_child_count() > 0
	# Toggle AI mesh overlay visibility.
	var ai_mesh_vis_before = main.ai_mesh_root.visible
	main._on_overlay_toggle_pressed("ai_mesh")
	checks["ai_mesh_overlay_toggle"] = main.ai_mesh_root.visible != ai_mesh_vis_before
	main._on_overlay_toggle_pressed("ai_mesh")
	# Advisories: refresh shows findings from real data (read-only).
	main._on_advisory_refresh_pressed()
	checks["advisory_shown"] = main.advisory_info.text.length() > 0

	# Comparison: compare two revisions (read-only).
	main.compare_a_spin.value = 0
	main.compare_b_spin.value = 1
	main._on_compare_pressed()
	checks["comparison_shown"] = main.comparison_info.text.contains("Comparison:") or main.comparison_info.text.contains("对比:")

	# Performance: refresh shows metrics (read-only).
	main._on_performance_refresh_pressed()
	checks["performance_shown"] = (main.performance_info.text.contains("Objects:") or main.performance_info.text.contains("物体数:")) and (main.performance_info.text.contains("MCP round-trip") or main.performance_info.text.contains("MCP 往返"))

	if not checks["advisory_shown"] or not checks["comparison_shown"] or not checks["performance_shown"]:
		_fail("advisory/comparison/performance panels did not show data")
		return

	# Layout plan: generate from Entry objects (apply covered by duplicate smoke).
	main._on_layout_plan_generate_pressed()
	checks["layout_plan_generated"] = main.layout_plan_list.item_count > 0
	if not checks["layout_plan_generated"]:
		_fail("layout plan did not generate from Entry objects")
		return

	var parent_project: String = main.project_path
	var parent_source: String = main.source_path
	var parent_revision: int = main.revision
	var parent_hash: String = main.content_hash
	var fork_path: String = parent_project + ".gui-branch"
	main.prototype_target_input.text = fork_path
	main.prototype_brief_input.text = "Keep terrain; test cavalry flanks instead of a central fort"
	main._on_prototype_fork_pressed()
	checks["prototype_fork_preserves_map"] = main.project_path == fork_path and main.revision == parent_revision and main.content_hash == parent_hash
	checks["prototype_new_brief_visible"] = main.prototype_info.text.contains("test cavalry flanks") and main.prototype_info.text.contains(parent_project)
	checks["prototype_clears_old_context"] = main._ai_plan.is_empty() and main._questions.is_empty() and main.question_list.item_count == 0
	var fork_questions: Dictionary = main._run_backend(["list-questions"])
	checks["prototype_questions_isolated"] = fork_questions.get("ok", false) == true and int(fork_questions.get("result", {}).get("total", -1)) == 0
	if not checks["prototype_fork_preserves_map"] or not checks["prototype_new_brief_visible"] or not checks["prototype_questions_isolated"]:
		_fail("prototype fork lost map/brief or inherited old questions: " + main.import_status.text)
		return
	var parent_index: int = main.recent_list.add_item("Parent prototype")
	main.recent_list.set_item_metadata(parent_index, parent_project)
	main._on_recent_selected(parent_index)
	checks["prototype_continue_preserves_parent"] = main.project_path == parent_project and main.revision == parent_revision and main.content_hash == parent_hash
	if not checks["prototype_continue_preserves_parent"]:
		_fail("continuing the original prototype changed its map")
		return
	main.source_path = parent_source
	print("UI_SMOKE_PASS=" + JSON.stringify(checks))
	quit(0)