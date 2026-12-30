@tool
extends Control

# Derived map editor UI. It runs standalone for the prototype window and as an
# @tool Control embedded by the production EditorPlugin dock. MapCore (reached
# through MCP stdio) remains the only owner of canonical state.
# Native X,Y -> Godot X,Z (ground); Native Z / SCO elevation -> Godot Y (height).
# The SCO terrain heightfield and BRF models/textures are loaded through bounded MCP
# terrain/resources/mesh contracts; no SCO or BRF bytes are parsed here.

const CoordinateMapping = preload("res://coordinate_mapping.gd")
const NATIVE_SCALE := CoordinateMapping.NATIVE_SCALE
# Terrain cell-to-native mapping derived from scn_multi_scene_1:
# terrain-code step 3, active 79x78 bbox, and AI/object height correlation.
# Verified against the committed golden sample; see coordinate_golden_verify.py.
const TERRAIN_CELL_NATIVE_STEP := CoordinateMapping.TERRAIN_CELL_NATIVE_STEP
const TERRAIN_BASE_COLOR := Color("#5d6b55")
const TERRAIN_FALLBACK_COLOR := Color("#9a8f7a")
const TERRAIN_PALETTE := {
	"gray_stone": Color("#8d9499"),
	"brown_stone": Color("#8a6a4f"),
	"turf": Color("#4f8a4a"),
	"steppe": Color("#b2a46a"),
	"snow": Color("#e6edf5"),
	"earth": Color("#7a5c3e"),
	"desert": Color("#cbb37e"),
	"forest": Color("#2f6136"),
	"pebbles": Color("#9c9388"),
	"village": Color("#9a7b5a"),
	"path": Color("#c9b089"),
}
const PROP_BOX := Vector3(0.56, 1.05, 0.56)
const PLANT_BOX := Vector3(0.42, 0.36, 0.42)
const ENTRY_HEIGHT := 1.65
const PROP_COLOR := Color("#f2994a")
const PLANT_COLOR := Color("#55c97a")
const ENTRY_COLOR := Color("#37d7e6")
const PLACEHOLDER_COLOR := Color("#d95bff")
const C_BG := Color("#09111a")
const C_PANEL := Color("#101b29")
const C_PANEL_2 := Color("#0b1521")
const C_BORDER := Color("#22364b")
const C_TEXT := Color("#e8eef5")
const C_MUTED := Color("#8fa4bb")
const C_ACCENT := Color("#4da3ff")
const C_ORANGE := Color("#ffb366")
const C_GREEN := Color("#5fd68a")
const C_RED := Color("#ff7b72")
const C_CYAN := Color("#37d7e6")

var project_path := ""
var mcp_dll := ""
var sdk_path := ""
var backend_path := ""
var python_bin := "python3"
var snapshot_path := ""
var source_path := ""
var capture_path := ""
var auto_select_kind := ""
var auto_select_diagnostic := ""
var embedded_in_editor := false

var snapshot: Dictionary = {}
var objects: Array = []
var object_nodes: Dictionary = {}
var object_kinds: Dictionary = {}
var selected_id := ""
var selected_object: Dictionary = {}
var selected_objects: Array = []
var marquee_active := false
var marquee_start := Vector2.ZERO
var marquee_current := Vector2.ZERO
var marquee_rect: Control = null
var last_export: Dictionary = {}

var revision := 0
var content_hash := ""
var object_count := 0
var kind_counts: Dictionary = {}
var validation: Dictionary = {}
var source_name := ""
var source_sha := ""

var terrain_data: Dictionary = {}
var terrain_available := false
var terrain_status := "unknown"
var terrain_diagnostic := ""
var terrain_width := 0
var terrain_height := 0
var terrain_layers: Array = []
var terrain_elevation: Dictionary = {}
var terrain_cells: Array = []
var terrain_material_layers: Array = []
var terrain_painted_materials: Array = []
var terrain_palette: Dictionary = {}
var terrain_vertex_count := 0
var terrain_triangle_count := 0
var terrain_min_elevation := 0.0
var terrain_max_elevation := 0.0
var terrain_mesh_bounds_min := Vector3.ZERO
var terrain_mesh_bounds_max := Vector3.ZERO

var viewport_wrap: SubViewportContainer
var subviewport: SubViewport
var world_root: Node3D
var terrain_root: Node3D
var terrain_mesh_instance: MeshInstance3D
var terrain_mesh_present := false
var object_root: Node3D
var entry_points_root: Node3D
var passages_root: Node3D = null
var ai_mesh_root: Node3D = null
var ground_node: MeshInstance3D
var grid_node: MeshInstance3D
var axes_root: Node3D
var camera: Camera3D
var selection_ring: MeshInstance3D

var overview_min := Vector3(-5, -0.5, -5)
var overview_max := Vector3(5, 3, 5)
var overview_center := Vector3.ZERO
var ground_y := -1.0
var orbit_center := Vector3.ZERO
var orbit_yaw := 0.72
var orbit_pitch := 0.62
var orbit_distance := 24.0
var orbiting := false
var last_mouse := Vector2.ZERO

var kind_meshes: Dictionary = {}
var kind_materials: Dictionary = {}
var placeholder_material: StandardMaterial3D
var highlight_material: StandardMaterial3D

var models: Dictionary = {}
var model_group_meshes: Dictionary = {}
var model_submesh_count := 0
var model_triangle_count := 0
var model_texture_count := 0
var texture_applied_surface_count := 0
var texture_load_failures := 0
var texture_material_cache: Dictionary = {}
var resource_module_status := "unknown"
var resource_module_diagnostic_code := ""
var resource_module_diagnostic := ""
var resource_module_files_scanned := 0
var resource_module_files_skipped := 0
var resource_mesh_group_count := 0
var resource_material_count := 0
var resource_resolved_count := 0
var resource_unresolved_count := 0
var resource_placeholder_count := 0
var resource_real_node_count := 0
var resource_diagnostics: Dictionary = {}
var resource_resolved_kinds: Dictionary = {}
var resource_placeholder_kinds: Dictionary = {}
var resource_sample_unresolved: Array = []
var resource_sample_resolved: Array = []
var object_base_transforms: Dictionary = {}

var rev_chip: Label
var objects_chip: Label
var ai_chip: Label
var source_label: Label
var objects_label: Label
var terrain_label: Label
var terrain_legend_label: Label
var resource_label: Label
var revision_label: Label
var hash_label: Label
var validation_label: Label
var sel_title: Label
var sel_id_label: Label
var sel_resource_label: Label
var sel_x_value: Label
var search_input: LineEdit
var kind_filter: OptionButton
var status_filter: OptionButton
var region_filter_check: CheckBox
var region_min_spins: Array = []
var region_max_spins: Array = []
var search_list: ItemList
var search_summary_label: Label
var search_page_label: Label
var search_prev_button: Button
var search_next_button: Button
var search_page := 0
var search_filtered_ids: Array = []
var search_page_ids: Array = []
const SEARCH_PAGE_SIZE := 20
var sel_y_value: Label
var sel_z_value: Label
var sel_name_value: Label
var sel_entry_no_value: Label
var sel_menu_entry_no_value: Label
var sel_rotation_value: Label
var sel_scale_value: Label
var preflight_findings: ItemList
var preflight_summary: Label
var change_list: ItemList
var change_summary: Label
var history_list: ItemList
var history_summary: Label
var export_center_list: ItemList
var export_center_summary: Label
var savepoint_id_input: LineEdit
var savepoint_status: Label
var savepoint_browser_list: ItemList
var import_source_input: LineEdit
var import_status: Label
var prototype_target_input: LineEdit
var prototype_brief_input: TextEdit
var prototype_info: Label
var recent_list: ItemList
var command_palette: PanelContainer
var command_search: LineEdit
var command_list: ItemList
var bookmark_list_container: ItemList
var _bookmarks: Array = []
var _hud_visible_before_capture := true
var _staged_runs: Array = []
var status_label: Label
var export_label: Label

# Terrain brush panel
var terrain_brush_summary: Label
var terrain_brush_layer: OptionButton
var terrain_brush_value: SpinBox
var terrain_brush_apply: Button
var terrain_brush_commit: Button
var terrain_brush_status: Label
var terrain_brush_prev_hash := ""
var _terrain_brush_cells: Array = []
var spin_x: SpinBox
var spin_y: SpinBox
var spin_z: SpinBox

# Ground-plane Prop drag state (presentation-only until commit).
var snap_select: OptionButton
var pending_drag_label: Label
var drag_root: Node3D
var drag_ghost: MeshInstance3D
var drag_arrow: MeshInstance3D
var dragging := false
var drag_start_native := Vector2.ZERO
var drag_pending_native := Vector2.ZERO
var pending_preview_hash := ""
var pending_preview_valid := false
var pending_preview_checked := false
var batch_spin_y: SpinBox
var batch_status_label: Label
var batch_ghosts: Array = []
var question_list: ItemList
var question_detail: Label
var question_answer: TextEdit
var question_answer_button: Button
var question_cancel_button: Button
var question_next_button: Button
var _questions: Array = []
var _question_offset: int = 0
var _question_next_offset: int = -1
var _selected_question: Dictionary = {}
var ai_input: LineEdit
var ai_plan_text: Label
var ai_objects_list: ItemList
var ai_history_list: ItemList = null
var ai_ghosts: Array = []
var _ai_plan: Dictionary = {}
var _ai_history: Array = []
var evidence_gates_list: ItemList
var evidence_summary: Label
var test_launcher_status: Label
var duplicate_status: Label
var confirm_delete_check: CheckBox
var array_spin_y: SpinBox
var array_count_spin: SpinBox

# Layer toggles (presentation-only) and the top-down mini-map overlay.
var layer_checks: Dictionary = {}
var layer_state: Dictionary = {
	"terrain": true, "props": true, "plants": true, "entries": true,
	"ai_mesh": true, "entry_points": true,
}
var minimap: Control = null
var ai_mesh_summary: Dictionary = {}
var ai_mesh_available := false
var ai_mesh_diagnostic := ""
var overlay_info_label: Label
var _overlay_toggle_state: Dictionary = {}
var advisory_info: Label
var comparison_info: Label
var performance_info: Label
var compare_a_spin: SpinBox
var compare_b_spin: SpinBox
var layout_plan_info: Label
var layout_plan_list: ItemList
var _layout_plan_entries: Array = []
var minimap_dirty := true

# Language toggle (zh default, en fallback) for #52 Chinese UI.
var _lang := "zh"
var lang_toggle_button: Button = null

func _t(zh: String, en: String) -> String:
	return zh if _lang == "zh" else en

func _toggle_lang() -> void:
	_lang = "en" if _lang == "zh" else "zh"
	if lang_toggle_button != null:
		lang_toggle_button.text = _t("中文", "English")
	_set_status(_t("语言已切换为中文 / Language switched to Chinese", "Language switched to English"), C_ACCENT)


func _ready() -> void:
	if Engine.is_editor_hint() and not embedded_in_editor:
		return
	_parse_args()
	if not Engine.is_editor_hint():
		get_window().title = "Native Warband Map - Godot Projection Prototype"
	_build_ui()
	_build_world_scene()

	var loaded := _load_snapshot_file()
	if loaded:
		_apply_snapshot(snapshot, true)
	else:
		_set_status(_t("错误 [snapshot_unavailable]: 无法加载真实后端快照。", "ERROR [snapshot_unavailable]: Could not load a real backend snapshot."), C_RED)

	await get_tree().process_frame
	await get_tree().process_frame

	if loaded:
		_overview()
		if auto_select_kind != "":
			_auto_select_kind(auto_select_kind)
		if auto_select_diagnostic != "":
			_auto_select_diagnostic(auto_select_diagnostic)

	if capture_path != "":
		if not loaded:
			print("GODOT_CAPTURE_FAILED=snapshot_unavailable")
			get_tree().quit(1)
			return
		await _capture_and_quit(capture_path)
		return

	if loaded:
		viewport_wrap.grab_focus()


func _parse_args() -> void:
	var args := OS.get_cmdline_user_args()
	var i := 0
	while i < args.size():
		var key := str(args[i])
		if key.begins_with("--") and i + 1 < args.size():
			var value := str(args[i + 1])
			match key:
				"--project":
					project_path = value
				"--mcp-dll":
					mcp_dll = value
				"--sdk":
					sdk_path = value
				"--backend":
					backend_path = value
				"--python":
					python_bin = value
				"--snapshot":
					snapshot_path = value
				"--source":
					source_path = value
				"--capture":
					capture_path = value
				"--auto-select-kind":
					auto_select_kind = value
				"--auto-select-diagnostic":
					auto_select_diagnostic = value
			i += 2
		else:
			i += 1
	if backend_path == "":
		backend_path = ProjectSettings.globalize_path("res://").path_join("../backend.py").simplify_path()
	if python_bin == "":
		python_bin = "python3"


# ---------------------------------------------------------------------------
# UI styling helpers

func _style(bg: Color, border: Color, radius: int = 8, margin: int = 12) -> StyleBoxFlat:
	var box := StyleBoxFlat.new()
	box.bg_color = bg
	box.border_color = border
	box.border_width_left = 1
	box.border_width_right = 1
	box.border_width_top = 1
	box.border_width_bottom = 1
	box.corner_radius_top_left = radius
	box.corner_radius_top_right = radius
	box.corner_radius_bottom_left = radius
	box.corner_radius_bottom_right = radius
	box.content_margin_left = margin
	box.content_margin_right = margin
	box.content_margin_top = margin
	box.content_margin_bottom = margin
	return box


func _panel(bg: Color = C_PANEL, border: Color = C_BORDER, radius: int = 8, margin: int = 12) -> PanelContainer:
	var panel := PanelContainer.new()
	panel.add_theme_stylebox_override("panel", _style(bg, border, radius, margin))
	return panel


func _label(text: String, font_size: int = 13, color: Color = C_TEXT) -> Label:
	var label := Label.new()
	label.text = text
	label.add_theme_font_size_override("font_size", font_size)
	label.add_theme_color_override("font_color", color)
	return label


func _wrap_label(text: String, font_size: int = 12, color: Color = C_TEXT, arbitrary: bool = false) -> Label:
	var label := _label(text, font_size, color)
	label.autowrap_mode = TextServer.AUTOWRAP_ARBITRARY if arbitrary else TextServer.AUTOWRAP_WORD_SMART
	label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	return label


func _button(text: String, bg: Color, hover: Color, fg: Color = C_TEXT, border: Color = C_BORDER) -> Button:
	var button := Button.new()
	button.text = text
	button.focus_mode = Control.FOCUS_NONE
	button.custom_minimum_size = Vector2(0, 32)
	button.add_theme_font_size_override("font_size", 13)
	button.add_theme_stylebox_override("normal", _style(bg, border, 6, 8))
	button.add_theme_stylebox_override("hover", _style(hover, border.lightened(0.15), 6, 8))
	button.add_theme_stylebox_override("pressed", _style(bg.darkened(0.2), border, 6, 8))
	button.add_theme_stylebox_override("focus", StyleBoxEmpty.new())
	button.add_theme_color_override("font_color", fg)
	button.add_theme_color_override("font_hover_color", fg)
	button.add_theme_color_override("font_pressed_color", fg)
	button.add_theme_color_override("font_focus_color", fg)
	return button


func _add_chip(parent: Control, text: String, color: Color) -> Label:
	var chip := _panel(C_PANEL_2, color.darkened(0.45), 6, 8)
	chip.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	var label := _label(text, 11, color)
	chip.add_child(label)
	parent.add_child(chip)
	return label


func _section_header(text: String, accent: Color = C_ACCENT) -> HBoxContainer:
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 7)
	var bar := ColorRect.new()
	bar.color = accent
	bar.custom_minimum_size = Vector2(3, 13)
	bar.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	row.add_child(bar)
	row.add_child(_label(text, 11, C_MUTED))
	return row


func _ignore_mouse_recursive(node: Node) -> void:
	if node is Control:
		(node as Control).mouse_filter = Control.MOUSE_FILTER_IGNORE
	for child in node.get_children():
		_ignore_mouse_recursive(child)


func _bool_text(value: Variant) -> String:
	return "true" if bool(value) else "false"


func _kind_color(kind: String) -> Color:
	match kind:
		"Prop":
			return PROP_COLOR
		"Plant":
			return PLANT_COLOR
		"Entry":
			return ENTRY_COLOR
	return C_TEXT


func _short_hash() -> String:
	if content_hash.length() <= 16:
		return content_hash
	return content_hash.substr(0, 16) + "..."


# ---------------------------------------------------------------------------
# UI construction

func _build_ui() -> void:
	var background := ColorRect.new()
	background.color = C_BG
	background.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	background.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(background)

	var outer := MarginContainer.new()
	outer.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	outer.add_theme_constant_override("margin_left", 10)
	outer.add_theme_constant_override("margin_right", 10)
	outer.add_theme_constant_override("margin_top", 10)
	outer.add_theme_constant_override("margin_bottom", 10)
	add_child(outer)

	var root_col := VBoxContainer.new()
	root_col.add_theme_constant_override("separation", 10)
	outer.add_child(root_col)

	_build_top_bar(root_col)

	var body := HBoxContainer.new()
	body.size_flags_vertical = Control.SIZE_EXPAND_FILL
	body.add_theme_constant_override("separation", 12)
	root_col.add_child(body)

	_build_viewport(body)
	_build_side_panel(body)


func _build_top_bar(parent: VBoxContainer) -> void:
	var top := _panel(C_PANEL, C_BORDER, 10, 12)
	top.custom_minimum_size = Vector2(0, 80)
	parent.add_child(top)

	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 14)
	top.add_child(row)

	var titles := VBoxContainer.new()
	titles.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	titles.alignment = BoxContainer.ALIGNMENT_CENTER
	titles.add_theme_constant_override("separation", 3)
	row.add_child(titles)
	titles.add_child(_label("NATIVE WARBAND SCENE  |  GODOT MAP PROTOTYPE", 22, C_TEXT))
	titles.add_child(_label("Projection prototype  |  MapCore via MCP  |  G2 PASS (separate) / G3-G5 NOT VERIFIED", 12, C_ORANGE))

	var chips := HBoxContainer.new()
	chips.alignment = BoxContainer.ALIGNMENT_CENTER
	chips.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	chips.add_theme_constant_override("separation", 8)
	row.add_child(chips)
	rev_chip = _add_chip(chips, "REV 0", C_ACCENT)
	objects_chip = _add_chip(chips, "0 OBJECTS", C_TEXT)
	ai_chip = _add_chip(chips, "AI FRESH", C_GREEN)


func _build_viewport(body: HBoxContainer) -> void:
	var view_panel := _panel(Color("#09111a"), C_BORDER, 10, 2)
	view_panel.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	view_panel.size_flags_vertical = Control.SIZE_EXPAND_FILL
	body.add_child(view_panel)

	var stack := Control.new()
	stack.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	stack.size_flags_vertical = Control.SIZE_EXPAND_FILL
	stack.clip_contents = true
	view_panel.add_child(stack)

	viewport_wrap = SubViewportContainer.new()
	viewport_wrap.stretch = true
	viewport_wrap.focus_mode = Control.FOCUS_ALL
	viewport_wrap.mouse_filter = Control.MOUSE_FILTER_STOP
	stack.add_child(viewport_wrap)
	viewport_wrap.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	viewport_wrap.gui_input.connect(_on_viewport_gui_input)

	subviewport = SubViewport.new()
	subviewport.own_world_3d = true
	subviewport.transparent_bg = false
	subviewport.render_target_update_mode = SubViewport.UPDATE_ALWAYS
	viewport_wrap.add_child(subviewport)

	# Bottom-left legend/help is a mouse-transparent overlay; 2D UI never forwards its
	# clicks to the SubViewportContainer beneath it.
	var overlay := VBoxContainer.new()
	stack.add_child(overlay)
	overlay.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	overlay.offset_left = 12
	overlay.offset_right = -12
	overlay.offset_top = 12
	overlay.offset_bottom = -12
	overlay.alignment = BoxContainer.ALIGNMENT_END

	var legend := _panel(Color(0.035, 0.06, 0.09, 0.86), Color(0.30, 0.43, 0.57, 0.8), 8, 10)
	legend.size_flags_horizontal = Control.SIZE_SHRINK_BEGIN
	overlay.add_child(legend)

	var legend_col := VBoxContainer.new()
	legend_col.add_theme_constant_override("separation", 5)
	legend.add_child(legend_col)

	var kind_row := HBoxContainer.new()
	kind_row.add_theme_constant_override("separation", 16)
	legend_col.add_child(kind_row)
	_add_legend_item(kind_row, PROP_COLOR, "BRF models (real meshes/textures)")
	_add_legend_item(kind_row, PLACEHOLDER_COLOR, "Unresolved placeholder")
	_add_legend_item(kind_row, ENTRY_COLOR, "Entry beacon (no mesh)")

	legend_col.add_child(_label(
		"Native X,Y -> ground axes  |  Native Z -> height (0.1 world units per native unit)  |  SCO terrain + BRF model projection",
		11, C_MUTED))
	terrain_legend_label = _wrap_label("Terrain: waiting for bounded MCP terrain read...", 11, C_MUTED)
	legend_col.add_child(terrain_legend_label)
	legend_col.add_child(_label(
		"Left-click select  |  Right-drag orbit  |  Wheel zoom  |  F focus selected  |  Home overview",
		11, C_TEXT))
	_ignore_mouse_recursive(overlay)

	_build_minimap(stack)
	_build_command_palette(self)


func _build_command_palette(root: Control) -> void:
	command_palette = PanelContainer.new()
	command_palette.visible = false
	command_palette.anchor_left = 0.0
	command_palette.anchor_right = 1.0
	command_palette.anchor_top = 0.0
	command_palette.anchor_bottom = 0.55
	command_palette.offset_left = 80
	command_palette.offset_right = -80
	command_palette.offset_top = 40
	command_palette.offset_bottom = -40
	var style := StyleBoxFlat.new()
	style.bg_color = Color(0.02, 0.04, 0.07, 0.96)
	style.border_color = C_ACCENT
	style.set_border_width_all(1)
	style.set_corner_radius_all(6)
	command_palette.add_theme_stylebox_override("panel", style)
	root.add_child(command_palette)
	var vbox := VBoxContainer.new()
	vbox.add_theme_constant_override("separation", 6)
	command_palette.add_child(vbox)
	var title := _label("命令面板  Command Palette  (Ctrl+K to close)", 12, C_ACCENT)
	vbox.add_child(title)
	command_search = LineEdit.new()
	command_search.placeholder_text = "输入命令名称 / Type a command..."
	command_search.size_flags_vertical = Control.SIZE_EXPAND_FILL
	command_search.text_changed.connect(_on_command_search_changed)
	vbox.add_child(command_search)
	command_list = ItemList.new()
	command_list.custom_minimum_size = Vector2(0, 180)
	command_list.select_mode = ItemList.SELECT_SINGLE
	command_list.item_selected.connect(_on_command_selected)
	vbox.add_child(command_list)
	_populate_commands("")


func _command_entries() -> Array:
	return [
		{"label": "总览相机  Overview", "action": "overview"},
		{"label": "聚焦选中  Focus selected", "action": "focus"},
		{"label": "撤销  Undo", "action": "undo"},
		{"label": "重做  Redo", "action": "redo"},
		{"label": "刷新快照  Refresh snapshot", "action": "refresh"},
		{"label": "导出  Export", "action": "export"},
		{"label": "图层: 地形  Terrain", "action": "layer:terrain"},
		{"label": "图层: Prop  Props", "action": "layer:props"},
		{"label": "图层: Plant  Plants", "action": "layer:plants"},
		{"label": "图层: Entry  Entries", "action": "layer:entries"},
		{"label": "图层: AI mesh  AIMesh", "action": "layer:ai_mesh"},
		{"label": "图层: Entry points  EntryPoints", "action": "layer:entry_points"},
		{"label": "导入新项目  Import project", "action": "import"},
		{"label": "最近项目  Recent projects", "action": "recent"},
	]


func _populate_commands(filter_text: String) -> void:
	if command_list == null:
		return
	command_list.clear()
	var filter := filter_text.strip_edges().to_lower()
	for entry in _command_entries():
		var label := str(entry["label"])
		if filter != "" and not label.to_lower().contains(filter):
			continue
		var index := command_list.add_item(label)
		command_list.set_item_metadata(index, str(entry["action"]))


func _on_command_search_changed(_text: String) -> void:
	_populate_commands(_text if command_search != null else "")


func _on_command_selected(index: int) -> void:
	_hide_command_palette()
	var action := str(command_list.get_item_metadata(index))
	match action:
		"overview":
			_overview()
		"focus":
			_focus_selected()
		"undo":
			_on_undo_pressed()
		"redo":
			_on_redo_pressed()
		"refresh":
			_set_status(_t("刷新快照...", "Refreshing snapshot..."), C_MUTED)
			var response := _run_backend(["snapshot"])
			_after_backend_response(response, "snapshot")
		"export":
			_on_export_pressed()
		"layer:terrain":
			_toggle_layer("terrain")
		"layer:props":
			_toggle_layer("props")
		"layer:plants":
			_toggle_layer("plants")
		"layer:entries":
			_toggle_layer("entries")
		"layer:ai_mesh":
			_toggle_layer("ai_mesh")
		"layer:entry_points":
			_toggle_layer("entry_points")
		"import":
			if import_source_input != null:
				import_source_input.grab_focus()
		"recent":
			if recent_list != null:
				recent_list.grab_focus()


func _toggle_layer(key: String) -> void:
	if layer_checks.has(key):
		var checkbox: CheckBox = layer_checks[key]
		checkbox.button_pressed = not checkbox.button_pressed
		_on_layer_toggled(checkbox.button_pressed, key)


func _show_command_palette() -> void:
	if command_palette != null:
		command_palette.visible = true
		if command_search != null:
			command_search.text = ""
			command_search.grab_focus()
		_populate_commands("")


func _hide_command_palette() -> void:
	if command_palette != null:
		command_palette.visible = false


func _build_minimap(stack: Control) -> void:
	var panel := _panel(Color(0.035, 0.06, 0.09, 0.92), C_BORDER, 8, 2)
	panel.anchor_left = 1.0
	panel.anchor_right = 1.0
	panel.anchor_top = 1.0
	panel.anchor_bottom = 1.0
	panel.offset_left = -202
	panel.offset_right = -8
	panel.offset_top = -202
	panel.offset_bottom = -8
	stack.add_child(panel)
	var host := MarginContainer.new()
	host.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	host.add_theme_constant_override("margin_left", 4)
	host.add_theme_constant_override("margin_right", 4)
	host.add_theme_constant_override("margin_top", 4)
	host.add_theme_constant_override("margin_bottom", 4)
	panel.add_child(host)
	minimap = Control.new()
	var script := load("res://minimap.gd")
	minimap.set_script(script)
	host.add_child(minimap)
	minimap.jump_requested.connect(_on_minimap_jump)


func _add_legend_item(parent: HBoxContainer, color: Color, text: String) -> void:
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 6)
	row.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	var swatch := ColorRect.new()
	swatch.color = color
	swatch.custom_minimum_size = Vector2(11, 11)
	swatch.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	row.add_child(swatch)
	row.add_child(_label(text, 11, C_TEXT))
	parent.add_child(row)


func _build_side_panel(body: HBoxContainer) -> void:
	var side := _panel(C_PANEL, C_BORDER, 10, 0)
	side.custom_minimum_size = Vector2(380, 0)
	side.size_flags_vertical = Control.SIZE_EXPAND_FILL
	body.add_child(side)

	var scroll := ScrollContainer.new()
	scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	scroll.vertical_scroll_mode = ScrollContainer.SCROLL_MODE_AUTO
	side.add_child(scroll)

	var margin := MarginContainer.new()
	margin.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	margin.size_flags_vertical = Control.SIZE_EXPAND_FILL
	margin.add_theme_constant_override("margin_left", 14)
	margin.add_theme_constant_override("margin_right", 14)
	margin.add_theme_constant_override("margin_top", 12)
	margin.add_theme_constant_override("margin_bottom", 12)
	scroll.add_child(margin)

	var col := VBoxContainer.new()
	col.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	col.add_theme_constant_override("separation", 9)
	margin.add_child(col)

	_build_banner(col)
	_build_layer_toggles(col)
	_build_scene_section(col)
	_build_overlay_section(col)
	_build_camera_section(col)
	_build_preflight_section(col)
	_build_change_list_section(col)
	_build_history_section(col)
	_build_search_section(col)
	_build_selection_section(col)
	_build_edit_section(col)
	_build_terrain_brush_section(col)
	_build_status_section(col)
	_build_export_center_section(col)
	_build_savepoint_section(col)
	_build_import_section(col)
	_build_help_section(col)
	_build_ai_section(col)
	_build_duplicate_section(col)
	_build_evidence_section(col)
	_build_test_launcher_section(col)
	_build_advisory_section(col)
	_build_comparison_section(col)
	_build_layout_plan_section(col)
	_build_performance_section(col)


func _build_banner(parent: VBoxContainer) -> void:
	var banner := _panel(Color("#22180f"), Color("#8a5a2b"), 7, 9)
	banner.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	parent.add_child(banner)
	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation", 3)
	banner.add_child(col)

	var head := HBoxContainer.new()
	head.add_theme_constant_override("separation", 8)
	col.add_child(head)
	head.add_child(_label(_t("投影原型", "PROJECTION PROTOTYPE"), 11, C_ORANGE))
	head.add_child(_label(_t("|  非生产适配器", "|  not a production adapter"), 11, Color("#c9a27d")))
	var lang_btn := _button(_t("中文", "English"), Color("#15456d"), Color("#1d5c92"), C_TEXT, Color("#2e6d9f"))
	lang_btn.flat = true
	lang_btn.pressed.connect(_toggle_lang)
	head.add_child(lang_btn)
	lang_toggle_button = lang_btn
	col.add_child(_wrap_label(
		"Native X,Y = ground axes; Z = height. SCO terrain heightfield and real BRF meshes/textures are projected from bounded MCP reads; unresolved resources use explicit diagnostic placeholders.",
		11, Color("#ddcfc0")))


func _build_layer_toggles(parent: VBoxContainer) -> void:
	parent.add_child(_section_header(_t("图层  (仅展示开关)", "LAYERS  (presentation-only toggles)"), C_CYAN))
	var card := _panel(C_PANEL_2, Color("#2a425a"), 7, 9)
	card.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	parent.add_child(card)
	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation", 4)
	card.add_child(col)
	var toggles: Array = [
		["terrain", _t("地形高度场", "Terrain heightfield")],
		["props", _t("物体 (BRF/占位符)", "Props (BRF/placeholder)")],
		["plants", _t("植物", "Plants")],
		["entries", _t("入口", "Entries")],
		["ai_mesh", _t("AI 网格", "AI mesh")],
		["entry_points", _t("入口点", "Entry points")],
	]
	for entry in toggles:
		var key: String = str(entry[0])
		var label: String = str(entry[1])
		var checkbox := CheckBox.new()
		checkbox.text = label
		checkbox.button_pressed = bool(layer_state.get(key, true))
		checkbox.toggled.connect(_on_layer_toggled.bind(key))
		col.add_child(checkbox)
		layer_checks[key] = checkbox
	_apply_layer_visibility()


func _on_layer_toggled(pressed: bool, key: String) -> void:
	layer_state[key] = pressed
	_apply_layer_visibility()


func _build_scene_section(parent: VBoxContainer) -> void:
	parent.add_child(_section_header(_t("场景状态  (MapCore via MCP)", "SCENE STATE  (MapCore via MCP)"), C_ACCENT))
	var grid := VBoxContainer.new()
	grid.add_theme_constant_override("separation", 2)
	parent.add_child(grid)

	source_label = _info_row(grid, _t("来源", "SOURCE"), "--")
	objects_label = _info_row(grid, _t("物体数", "OBJECTS"), "--")
	terrain_label = _info_row(grid, _t("地形", "TERRAIN"), "--")
	resource_label = _info_row(grid, _t("资源", "RESOURCES"), "--")
	revision_label = _info_row(grid, _t("版本", "REVISION"), "--")
	hash_label = _info_row(grid, _t("内容哈希", "CONTENT HASH"), "--")
	validation_label = _info_row(grid, _t("验证", "VALIDATION"), "--")


func _build_camera_section(parent: VBoxContainer) -> void:
	parent.add_child(_section_header(_t("摄像机预设 / 书签 / 截图", "CAMERA PRESETS  /  BOOKMARKS  /  SCREENSHOT"), C_CYAN))
	var card := _panel(Color("#0b1622"), Color("#2a425a"), 7, 9)
	card.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	parent.add_child(card)
	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation", 6)
	card.add_child(col)
	var presets := HBoxContainer.new()
	presets.add_theme_constant_override("separation", 6)
	col.add_child(presets)
	var preset_labels := [
		["总览", "overview"], ["顶视", "topdown"], ["队伍A", "team_a"],
		["队伍B", "team_b"], ["入口点", "entry_points"],
	]
	for entry in preset_labels:
		var btn := _button(entry[0], Color("#172536"), Color("#223850"), C_TEXT, Color("#2f4862"))
		btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		btn.pressed.connect(_on_camera_preset_pressed.bind(entry[1]))
		presets.add_child(btn)
	var bookmark_row := HBoxContainer.new()
	bookmark_row.add_theme_constant_override("separation", 6)
	col.add_child(bookmark_row)
	var add_bookmark := _button("添加书签  Add bookmark", Color("#15456d"), Color("#1d5c92"), C_TEXT, Color("#2e6d9f"))
	add_bookmark.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	add_bookmark.pressed.connect(_on_bookmark_add_pressed)
	bookmark_row.add_child(add_bookmark)
	var jump_bookmark := _button("跳转书签  Jump bookmark", Color("#3a2a12"), Color("#5a4322"), C_TEXT, Color("#6d5326"))
	jump_bookmark.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	jump_bookmark.pressed.connect(_on_bookmark_jump_pressed)
	bookmark_row.add_child(jump_bookmark)
	var bookmark_list := ItemList.new()
	bookmark_list.custom_minimum_size = Vector2(0, 60)
	bookmark_list.select_mode = ItemList.SELECT_SINGLE
	bookmark_list.item_selected.connect(_on_bookmark_selected)
	bookmark_row.add_child(bookmark_list)
	bookmark_list_container = bookmark_list
	var shot_row := HBoxContainer.new()
	shot_row.add_theme_constant_override("separation", 6)
	col.add_child(shot_row)
	var shot_with_hud := _button("截图含HUD  Shot+", Color("#172536"), Color("#223850"), C_TEXT, Color("#2f4862"))
	shot_with_hud.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	shot_with_hud.pressed.connect(_on_screenshot_pressed.bind(true))
	shot_row.add_child(shot_with_hud)
	var shot_no_hud := _button("截图无HUD  Shot-", Color("#3a2a12"), Color("#5a4322"), C_TEXT, Color("#6d5326"))
	shot_no_hud.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	shot_no_hud.pressed.connect(_on_screenshot_pressed.bind(false))
	shot_row.add_child(shot_no_hud)


func _build_overlay_section(parent: VBoxContainer) -> void:
	parent.add_child(_section_header(_t("入口/通道/AI 网格叠加层  (canonical vs advisory)", "ENTRY / PASSAGE / AI MESH OVERLAYS  (canonical vs advisory)"), C_CYAN))
	var card := _panel(Color("#0b1622"), Color("#2a425a"), 7, 9)
	card.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	parent.add_child(card)
	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation", 6)
	card.add_child(col)
	overlay_info_label = _wrap_label(_t("加载叠加层状态...", "Loading overlay status..."), 11, C_MUTED, true)
	col.add_child(overlay_info_label)
	var toggle_row := HBoxContainer.new()
	toggle_row.add_theme_constant_override("separation", 8)
	col.add_child(toggle_row)
	var entry_btn := _button("Entry (canonical)  显示/隐藏", Color("#15456d"), Color("#1d5c92"), C_TEXT, Color("#2e6d9f"))
	entry_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	entry_btn.pressed.connect(_on_overlay_toggle_pressed.bind("entries"))
	toggle_row.add_child(entry_btn)
	var passage_btn := _button("Passage (canonical)  显示/隐藏", Color("#15456d"), Color("#1d5c92"), C_TEXT, Color("#2e6d9f"))
	passage_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	passage_btn.pressed.connect(_on_overlay_toggle_pressed.bind("passages"))
	toggle_row.add_child(passage_btn)
	var aimesh_btn := _button("AI mesh (advisory)  显示/隐藏", Color("#3a2a12"), Color("#5a4322"), C_TEXT, Color("#6d5326"))
	aimesh_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	aimesh_btn.pressed.connect(_on_overlay_toggle_pressed.bind("ai_mesh"))
	toggle_row.add_child(aimesh_btn)
	_overlay_toggle_state = {"entries": true, "passages": true, "ai_mesh": true}
	_refresh_overlay_info()


func _on_overlay_toggle_pressed(which: String) -> void:
	if not _overlay_toggle_state.has(which):
		return
	_overlay_toggle_state[which] = not _overlay_toggle_state[which]
	_apply_overlay_visibility(which)
	_refresh_overlay_info()


func _apply_overlay_visibility(which: String) -> void:
	match which:
		"entries":
			if entry_points_root != null:
				entry_points_root.visible = bool(_overlay_toggle_state.get("entries", true))
		"passages":
			# Passage objects have their own root, independent of Entry beacons.
			if passages_root != null:
				passages_root.visible = bool(_overlay_toggle_state.get("passages", true))
		"ai_mesh":
			# AI mesh is advisory geometry overlay; toggle the wireframe root.
			if ai_mesh_root != null:
				ai_mesh_root.visible = bool(_overlay_toggle_state.get("ai_mesh", true))


func _refresh_overlay_info() -> void:
	if overlay_info_label == null:
		return
	var entry_count := int(kind_counts.get("Entry", 0))
	var passage_count := int(kind_counts.get("Passage", 0))
	var ai_mesh := ai_mesh_summary if typeof(ai_mesh_summary) == TYPE_DICTIONARY else {}
	var ai_verts := int(ai_mesh.get("vertices", 0))
	var ai_edges := int(ai_mesh.get("edges", 0))
	var ai_faces := int(ai_mesh.get("faces", 0))
	var entry_visible := bool(_overlay_toggle_state.get("entries", true))
	var passage_visible := bool(_overlay_toggle_state.get("passages", true))
	var aimesh_visible := bool(_overlay_toggle_state.get("ai_mesh", true))
	overlay_info_label.text = _t(
		"[canonical] 入口 (Entry): %d 物体 | 可见=%s\n[canonical] 通道 (Passage): %d 物体 | 可见=%s\n[advisory] AI 网格: %d 顶点, %d 边, %d 面 | 可见=%s\ncanonical = MapCore 状态 | advisory = 派生估算",
		"[canonical] Entry (canonical): %d objects | visible=%s\n[canonical] Passage (canonical): %d objects | visible=%s\n[advisory] AI mesh (advisory): %d verts, %d edges, %d faces | visible=%s\ncanonical = MapCore state | advisory = derived estimate"
	) % [
		entry_count, _bool_text(entry_visible), passage_count, _bool_text(passage_visible),
		ai_verts, ai_edges, ai_faces, _bool_text(aimesh_visible)]
	overlay_info_label.add_theme_color_override("font_color", C_ACCENT)


func _build_preflight_section(parent: VBoxContainer) -> void:
	parent.add_child(_section_header(_t("预检  (只读导出资格)", "PREFLIGHT  (read-only export eligibility)"), C_ORANGE))
	var card := _panel(Color("#0b1622"), Color("#5a3a1a"), 7, 9)
	card.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	parent.add_child(card)
	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation", 6)
	card.add_child(col)
	preflight_summary = _wrap_label(_t("预检: 评估中...", "Preflight: evaluating..."), 11, C_MUTED, true)
	col.add_child(preflight_summary)
	preflight_findings = ItemList.new()
	preflight_findings.custom_minimum_size = Vector2(0, 120)
	preflight_findings.select_mode = ItemList.SELECT_SINGLE
	preflight_findings.item_selected.connect(_on_preflight_finding_selected)
	col.add_child(preflight_findings)


func _on_preflight_finding_selected(index: int) -> void:
	if preflight_findings == null:
		return
	var code := str(preflight_findings.get_item_metadata(index))
	if code == "":
		return
	if code.begins_with("terrain:"):
		_set_status(_t("预检发现: %s | 地形叠加层已选中审查;无 canonical 变更。", "Preflight finding: %s | terrain overlay selected for review; no canonical mutation.") % code, C_ORANGE)
		return
	_auto_select_diagnostic(code)


func _build_change_list_section(parent: VBoxContainer) -> void:
	parent.add_child(_section_header("CHANGE LIST  (revision diff, read-only)", C_GREEN))
	var card := _panel(Color("#0b1622"), Color("#28443a"), 7, 9)
	card.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	parent.add_child(card)
	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation", 6)
	card.add_child(col)
	change_summary = _wrap_label("Change list: loading...", 11, C_MUTED, true)
	col.add_child(change_summary)
	change_list = ItemList.new()
	change_list.custom_minimum_size = Vector2(0, 110)
	change_list.select_mode = ItemList.SELECT_SINGLE
	change_list.item_selected.connect(_on_change_list_selected)
	col.add_child(change_list)


func _build_history_section(parent: VBoxContainer) -> void:
	parent.add_child(_section_header("HISTORY  (revisions, view/jump)", C_ACCENT))
	var card := _panel(Color("#0b1622"), Color("#22364b"), 7, 9)
	card.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	parent.add_child(card)
	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation", 6)
	card.add_child(col)
	history_summary = _wrap_label("History: loading...", 11, C_MUTED, true)
	col.add_child(history_summary)
	history_list = ItemList.new()
	history_list.custom_minimum_size = Vector2(0, 96)
	history_list.select_mode = ItemList.SELECT_SINGLE
	history_list.item_selected.connect(_on_history_selected)
	col.add_child(history_list)


func _on_history_selected(index: int) -> void:
	if history_list == null:
		return
	var revision := int(history_list.get_item_metadata(index))
	var entry := _history_entry_for(revision)
	if entry.is_empty():
		return
	var moves_value: Variant = entry.get("moves", [])
	var moves: Array = moves_value if typeof(moves_value) == TYPE_ARRAY else []
	if moves.is_empty():
		_set_status(_t("历史跳转: 版本 %d | 无位置变更 (仅检查,无 canonical 变更)。", "History jump: revision %d | no position changes (inspection only, no canonical mutation).") % revision, C_MUTED)
		return
	var first_move: Dictionary = moves[0]
	var object_id := str(first_move.get("object_id", ""))
	if object_id != "":
		_select_object(object_id)
	_focus_selected()
	_set_status(_t("历史跳转: 版本 %d | 仅检查视图,无 canonical 变更 (版本 %d, 哈希 %s)。", "History jump: revision %d | inspection view only, no canonical mutation (revision %d, hash %s).") % [
		revision, revision, _short_hash()], C_MUTED)


func _history_entry_for(revision: int) -> Dictionary:
	var history_value: Variant = snapshot.get("history", {})
	if typeof(history_value) != TYPE_DICTIONARY:
		return {}
	var entries_value: Variant = (history_value as Dictionary).get("entries", [])
	if typeof(entries_value) != TYPE_ARRAY:
		return {}
	for entry_value in entries_value:
		if typeof(entry_value) == TYPE_DICTIONARY and int((entry_value as Dictionary).get("revision", -1)) == revision:
			return entry_value
	return {}


func _on_change_list_selected(index: int) -> void:
	if change_list == null:
		return
	var entry := _current_history_entry()
	if entry.is_empty():
		return
	var moves_value: Variant = entry.get("moves", [])
	if typeof(moves_value) != TYPE_ARRAY:
		return
	var moves: Array = moves_value
	if index < 0 or index >= moves.size():
		return
	var move: Dictionary = moves[index]
	var object_id := str(move.get("object_id", ""))
	if object_id != "":
		_select_object(object_id)
	_focus_selected()


func _current_history_entry() -> Dictionary:
	var history_value: Variant = snapshot.get("history", {})
	if typeof(history_value) != TYPE_DICTIONARY:
		return {}
	var history: Dictionary = history_value
	var entries_value: Variant = history.get("entries", [])
	if typeof(entries_value) != TYPE_ARRAY or entries_value.is_empty():
		return {}
	var entries: Array = entries_value
	for entry_value in entries:
		if typeof(entry_value) == TYPE_DICTIONARY and int((entry_value as Dictionary).get("revision", -1)) == revision:
			return entry_value
	return {}


func _refresh_change_list() -> void:
	if change_list == null or change_summary == null:
		return
	change_list.clear()
	var entry := _current_history_entry()
	if entry.is_empty():
		change_summary.text = "Change list: revision %d has no recorded moves yet (clean or initial state)." % revision
		change_summary.add_theme_color_override("font_color", C_MUTED)
		return
	var moves_value: Variant = entry.get("moves", [])
	var moves: Array = moves_value if typeof(moves_value) == TYPE_ARRAY else []
	if moves.is_empty():
		change_summary.text = "Change list: revision %d records no position changes (e.g. an undo)." % revision
		change_summary.add_theme_color_override("font_color", C_MUTED)
		return
	for move_value in moves:
		if typeof(move_value) != TYPE_DICTIONARY:
			continue
		var move: Dictionary = move_value
		var object_id := str(move.get("object_id", ""))
		var kind := str(move.get("kind", ""))
		var before: Dictionary = move.get("before", {}) if typeof(move.get("before", {})) == TYPE_DICTIONARY else {}
		var after: Dictionary = move.get("after", {}) if typeof(move.get("after", {})) == TYPE_DICTIONARY else {}
		var text := "%s  |  %s\n  before (%.2f, %.2f, %.2f) -> after (%.2f, %.2f, %.2f)" % [
			object_id.substr(0, 8), kind,
			float(before.get("x", 0.0)), float(before.get("y", 0.0)), float(before.get("z", 0.0)),
			float(after.get("x", 0.0)), float(after.get("y", 0.0)), float(after.get("z", 0.0)),
		]
		var index := change_list.add_item(text)
		change_list.set_item_metadata(index, object_id)
	change_summary.text = "Change list: revision %d | %d moved stable ID(s) | click a row to focus the object" % [
		revision, moves.size()]
	change_summary.add_theme_color_override("font_color", C_GREEN)


func _refresh_history() -> void:
	if history_list == null or history_summary == null:
		return
	history_list.clear()
	var history_value: Variant = snapshot.get("history", {})
	var entries: Array = []
	if typeof(history_value) == TYPE_DICTIONARY:
		entries = (history_value as Dictionary).get("entries", [])
	if entries.is_empty():
		history_summary.text = "History: no journal entries yet (revision %d, clean state)." % revision
		history_summary.add_theme_color_override("font_color", C_MUTED)
		return
	for entry_value in entries:
		if typeof(entry_value) != TYPE_DICTIONARY:
			continue
		var entry: Dictionary = entry_value
		var rev := int(entry.get("revision", 0))
		var undo_of: Variant = entry.get("undo_of", null)
		var moves_value: Variant = entry.get("moves", [])
		var move_count := 0
		if typeof(moves_value) == TYPE_ARRAY:
			move_count = (moves_value as Array).size()
		var label := "rev %d" % rev
		if undo_of != null:
			label += "  (undo of rev %d)" % int(undo_of)
		elif move_count > 0:
			label += "  | %d move(s)" % move_count
		else:
			label += "  | no moves"
		if rev == revision:
			label += "  <- current"
		var index := history_list.add_item(label)
		history_list.set_item_metadata(index, rev)
	history_summary.text = "History: %d revision(s) | click to inspect/jump (view-only)" % entries.size()
	history_summary.add_theme_color_override("font_color", C_ACCENT)


func _info_row(parent: VBoxContainer, caption: String, value: String) -> Label:
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 8)
	parent.add_child(row)
	var key := _label(caption, 11, C_MUTED)
	key.custom_minimum_size = Vector2(86, 0)
	row.add_child(key)
	var val := _wrap_label(value, 12, C_TEXT)
	val.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(val)
	return val


func _build_search_section(parent: VBoxContainer) -> void:
	parent.add_child(_section_header(_t("查找物体  (有界快照)", "FIND OBJECTS  (bounded snapshot)"), C_ACCENT))
	var card := _panel(C_PANEL_2, Color("#2a425a"), 7, 9)
	card.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	parent.add_child(card)
	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation", 6)
	card.add_child(col)

	search_input = LineEdit.new()
	search_input.placeholder_text = _t("名称、稳定 ID 或类型", "Name, stable ID or kind")
	search_input.clear_button_enabled = true
	search_input.custom_minimum_size = Vector2(0, 30)
	search_input.text_changed.connect(_on_search_text_changed)
	col.add_child(search_input)

	var filter_row := HBoxContainer.new()
	filter_row.add_theme_constant_override("separation", 6)
	col.add_child(filter_row)
	kind_filter = OptionButton.new()
	kind_filter.add_item(_t("全部类型", "All kinds"))
	for kind_name in ["Prop", "Entry", "Item", "Unused", "Plant", "Passage"]:
		kind_filter.add_item(kind_name)
	kind_filter.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	kind_filter.item_selected.connect(_on_search_filter_changed)
	filter_row.add_child(kind_filter)
	status_filter = OptionButton.new()
	for status_name in [_t("任意入口/通道", "Any entry/passage"), _t("入口物体", "Entry objects"), _t("通道物体", "Passage objects"), _t("有 EntryNo", "Has EntryNo"), _t("无 EntryNo", "No EntryNo"), _t("有 MenuEntryNo", "Has MenuEntryNo")]:
		status_filter.add_item(status_name)
	status_filter.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	status_filter.item_selected.connect(_on_search_filter_changed)
	filter_row.add_child(status_filter)

	region_filter_check = CheckBox.new()
	region_filter_check.text = _t("原生区域过滤", "Native region filter")
	region_filter_check.toggled.connect(_on_region_filter_toggled)
	col.add_child(region_filter_check)
	region_min_spins = _build_region_row(col, _t("最小 X/Y/Z", "Min X/Y/Z"))
	region_max_spins = _build_region_row(col, _t("最大 X/Y/Z", "Max X/Y/Z"))

	search_summary_label = _wrap_label("0 matching stable IDs", 11, C_MUTED)
	col.add_child(search_summary_label)
	search_list = ItemList.new()
	search_list.custom_minimum_size = Vector2(0, 130)
	search_list.select_mode = ItemList.SELECT_SINGLE
	search_list.item_selected.connect(_on_search_result_selected)
	col.add_child(search_list)
	var paging := HBoxContainer.new()
	paging.add_theme_constant_override("separation", 6)
	col.add_child(paging)
	search_prev_button = _button(_t("上一页", "Prev"), Color("#172536"), Color("#223850"), C_TEXT, Color("#2f4862"))
	search_prev_button.pressed.connect(_on_search_prev_pressed)
	paging.add_child(search_prev_button)
	search_page_label = _label("Page 1/1 | 0 matches", 11, C_MUTED)
	search_page_label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	search_page_label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	paging.add_child(search_page_label)
	search_next_button = _button(_t("下一页", "Next"), Color("#172536"), Color("#223850"), C_TEXT, Color("#2f4862"))
	search_next_button.pressed.connect(_on_search_next_pressed)
	paging.add_child(search_next_button)


func _build_region_row(parent: VBoxContainer, caption: String) -> Array:
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 4)
	parent.add_child(row)
	var caption_label := _label(caption, 10, C_MUTED)
	caption_label.custom_minimum_size = Vector2(68, 0)
	row.add_child(caption_label)
	var spins: Array = []
	var defaults := [-10000.0, 10000.0]
	for axis in ["X", "Y", "Z"]:
		var spin := SpinBox.new()
		spin.min_value = -1000000.0
		spin.max_value = 1000000.0
		spin.step = 0.01
		spin.value = defaults[0] if caption.begins_with("Min") else defaults[1]
		if caption.begins_with("Max"):
			spin.value = 10000.0
		spin.allow_greater = true
		spin.allow_lesser = true
		spin.custom_minimum_size = Vector2(60, 30)
		spin.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		var line := spin.get_line_edit()
		line.add_theme_font_size_override("font_size", 11)
		spin.value_changed.connect(_on_search_region_changed)
		row.add_child(spin)
		spins.append(spin)
	return spins


func _build_selection_section(parent: VBoxContainer) -> void:
	parent.add_child(_section_header(_t("选择", "SELECTION"), C_CYAN))
	var card := _panel(C_PANEL_2, Color("#2a425a"), 7, 9)
	card.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	parent.add_child(card)

	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation", 5)
	card.add_child(col)

	sel_title = _label(_t("未选择物体", "No object selected"), 13, C_MUTED)
	col.add_child(sel_title)
	sel_id_label = _wrap_label(_t("在 3D 视图中左键点击标记。", "Left-click a marker in the 3D view."), 11, C_MUTED, true)
	col.add_child(sel_id_label)
	sel_resource_label = _wrap_label(_t("资源: --", "Resource: --"), 11, C_MUTED, true)
	col.add_child(sel_resource_label)

	var xyz := HBoxContainer.new()
	xyz.add_theme_constant_override("separation", 8)
	col.add_child(xyz)
	sel_x_value = _coord_cell(xyz, _t("原生 X", "Native X"))
	sel_y_value = _coord_cell(xyz, _t("原生 Y", "Native Y"))
	sel_z_value = _coord_cell(xyz, _t("原生 Z", "Native Z"))

	var detail := VBoxContainer.new()
	detail.add_theme_constant_override("separation", 2)
	col.add_child(detail)
	sel_name_value = _detail_row(detail, _t("名称", "Name"))
	sel_entry_no_value = _detail_row(detail, _t("EntryNo", "EntryNo"))
	sel_menu_entry_no_value = _detail_row(detail, _t("MenuEntryNo", "MenuEntryNo"))
	sel_rotation_value = _detail_row(detail, _t("旋转 (3x3)", "Rotation (3x3)"))
	sel_scale_value = _detail_row(detail, _t("缩放 (x,y,z)", "Scale (x,y,z)"))

	var hint := HBoxContainer.new()
	hint.add_theme_constant_override("separation", 8)
	parent.add_child(hint)
	var help := _wrap_label(_t("左键选择 | 右键旋转 | 滚轮缩放 | F 聚焦 | Home 总览", "LMB pick | RMB orbit | wheel zoom | F focus | Home overview"), 11, C_MUTED)
	help.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	hint.add_child(help)

	var buttons := HBoxContainer.new()
	buttons.add_theme_constant_override("separation", 8)
	parent.add_child(buttons)
	var focus_button := _button(_t("聚焦选中 (F)", "Focus Selected (F)"), Color("#15456d"), Color("#1d5c92"), C_TEXT, Color("#2e6d9f"))
	focus_button.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	focus_button.pressed.connect(_on_focus_pressed)
	buttons.add_child(focus_button)
	var overview_button := _button(_t("总览 (Home)", "Overview (Home)"), Color("#172536"), Color("#223850"), C_TEXT, Color("#2f4862"))
	overview_button.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	overview_button.pressed.connect(_on_overview_pressed)
	buttons.add_child(overview_button)


func _coord_cell(parent: HBoxContainer, caption: String) -> Label:
	var cell := VBoxContainer.new()
	cell.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	cell.add_theme_constant_override("separation", 1)
	parent.add_child(cell)
	cell.add_child(_label(caption, 10, C_MUTED))
	var value := _label("--", 13, C_TEXT)
	cell.add_child(value)
	return value


func _detail_row(parent: VBoxContainer, caption: String) -> Label:
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 8)
	parent.add_child(row)
	var key := _label(caption, 10, C_MUTED)
	key.custom_minimum_size = Vector2(92, 0)
	row.add_child(key)
	var val := _wrap_label("--", 11, C_TEXT, true)
	val.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(val)
	return val


func _build_edit_section(parent: VBoxContainer) -> void:
	parent.add_child(_section_header(_t("编辑  (真实预览 -> 通过 MCP 提交)", "EDIT  (real preview -> commit via MCP)"), C_ORANGE))

	var offsets := HBoxContainer.new()
	offsets.add_theme_constant_override("separation", 8)
	parent.add_child(offsets)
	spin_x = _offset_cell(offsets, _t("dX (原生 X)", "dX (native X)"))
	spin_y = _offset_cell(offsets, _t("dY (原生 Y)", "dY (native Y)"))
	spin_z = _offset_cell(offsets, _t("dZ (原生 Z 高度)", "dZ (native Z height)"))

	var drag_row := HBoxContainer.new()
	drag_row.add_theme_constant_override("separation", 8)
	parent.add_child(drag_row)
	var drag_caption := _label(_t("拖拽吸附:", "Drag snap:"), 11, C_MUTED)
	drag_caption.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	drag_row.add_child(drag_caption)
	snap_select = OptionButton.new()
	for snap_value in [0.5, 1.0, 5.0, 0.0]:
		snap_select.add_item("%.1f" % snap_value if snap_value > 0.0 else "off")
	snap_select.selected = 2
	snap_select.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	drag_row.add_child(snap_select)
	var pending_label := _label(_t("无待提交拖拽", "no pending drag"), 11, C_MUTED)
	pending_label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	drag_row.add_child(pending_label)
	pending_drag_label = pending_label

	var actions := HBoxContainer.new()
	actions.add_theme_constant_override("separation", 8)
	parent.add_child(actions)
	var commit_button := _button(_t("提交移动", "Commit Move"), Color("#1769aa"), Color("#227fd0"), Color.WHITE, Color("#3b91d8"))
	commit_button.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	commit_button.pressed.connect(_on_commit_pressed)
	actions.add_child(commit_button)
	var undo_button := _button(_t("撤销", "Undo"), Color("#172536"), Color("#223850"), C_TEXT, Color("#2f4862"))
	undo_button.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	undo_button.pressed.connect(_on_undo_pressed)
	actions.add_child(undo_button)
	var redo_button := _button(_t("重做", "Redo"), Color("#3a2a12"), Color("#5a4322"), C_TEXT, Color("#6d5326"))
	redo_button.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	redo_button.pressed.connect(_on_redo_pressed)
	actions.add_child(redo_button)
	var export_button := _button(_t("导出", "Export"), Color("#1f6b45"), Color("#288c59"), Color.WHITE, Color("#3aa870"))
	export_button.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	export_button.pressed.connect(_on_export_pressed)
	actions.add_child(export_button)

	var quick := HBoxContainer.new()
	quick.add_theme_constant_override("separation", 8)
	parent.add_child(quick)
	var quick_caption := _label(_t("快速 Y 移动:", "Quick Y move:"), 11, C_MUTED)
	quick_caption.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	quick.add_child(quick_caption)
	var plus_y := _button(_t("Y +5", "Y +5"), Color("#172536"), Color("#223850"), C_TEXT, Color("#2f4862"))
	plus_y.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	plus_y.pressed.connect(_on_plus_y_pressed)
	quick.add_child(plus_y)
	var minus_y := _button(_t("Y -5", "Y -5"), Color("#172536"), Color("#223850"), C_TEXT, Color("#2f4862"))
	minus_y.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	minus_y.pressed.connect(_on_minus_y_pressed)
	quick.add_child(minus_y)

	var batch := HBoxContainer.new()
	batch.add_theme_constant_override("separation", 8)
	parent.add_child(batch)
	var batch_caption := _label(_t("批量 dY:", "Batch dY:"), 11, C_MUTED)
	batch_caption.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	batch.add_child(batch_caption)
	batch_spin_y = SpinBox.new()
	batch_spin_y.min_value = -10000.0
	batch_spin_y.max_value = 10000.0
	batch_spin_y.step = 0.5
	batch_spin_y.value = 5.0
	batch_spin_y.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	batch.add_child(batch_spin_y)
	var batch_preview := _button("预览批量  Preview", Color("#3a2a12"), Color("#5a4322"), C_TEXT, Color("#6d5326"))
	batch_preview.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	batch_preview.pressed.connect(_on_batch_preview_pressed)
	batch.add_child(batch_preview)
	var batch_commit := _button("提交批量  Commit", Color("#1769aa"), Color("#227fd0"), Color.WHITE, Color("#3b91d8"))
	batch_commit.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	batch_commit.pressed.connect(_on_batch_commit_pressed)
	batch.add_child(batch_commit)
	batch_status_label = _wrap_label(_t("多选: Shift+点击或 Shift+拖拽框选物体。已选: 0。", "Multi-select: Shift+click or Shift+drag marquee on Props. Selected: 0."), 11, C_MUTED, true)
	parent.add_child(batch_status_label)


func _offset_cell(parent: HBoxContainer, caption: String) -> SpinBox:
	var cell := VBoxContainer.new()
	cell.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	cell.add_theme_constant_override("separation", 2)
	parent.add_child(cell)
	cell.add_child(_label(caption, 10, C_MUTED))
	var spin := SpinBox.new()
	spin.min_value = -10000.0
	spin.max_value = 10000.0
	spin.step = 0.5
	spin.value = 0.0
	spin.allow_greater = true
	spin.allow_lesser = true
	spin.custom_minimum_size = Vector2(0, 32)
	spin.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	var line := spin.get_line_edit()
	line.alignment = HORIZONTAL_ALIGNMENT_RIGHT
	line.add_theme_font_size_override("font_size", 13)
	line.add_theme_stylebox_override("normal", _style(Color("#0a131e"), Color("#2b425a"), 6, 8))
	line.add_theme_stylebox_override("focus", _style(Color("#0a131e"), C_ACCENT, 6, 8))
	line.add_theme_color_override("font_color", C_TEXT)
	line.add_theme_color_override("font_selected_color", Color.WHITE)
	cell.add_child(spin)
	return spin


func _build_terrain_brush_section(parent: VBoxContainer) -> void:
	parent.add_child(_section_header(_t("地形画笔  (高程/材质)", "TERRAIN BRUSH  (elevation/material)"), C_GREEN))
	var card := _panel(Color("#0b1622"), Color("#28443a"), 7, 9)
	card.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	parent.add_child(card)
	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation", 6)
	card.add_child(col)

	terrain_brush_summary = _wrap_label(
		_t("地形画笔: 选择图层与值,点击地形网格添加单元格编辑,预览后提交。",
		   "Terrain brush: pick layer and value, click terrain mesh to add cell edits, preview then commit."),
		11, C_MUTED, true)
	col.add_child(terrain_brush_summary)

	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 6)
	col.add_child(row)
	row.add_child(_label(_t("图层:", "Layer:"), 11, C_TEXT))
	terrain_brush_layer = OptionButton.new()
	terrain_brush_layer.custom_minimum_size = Vector2(0, 28)
	row.add_child(terrain_brush_layer)
	row.add_child(_label(_t("值:", "Value:"), 11, C_TEXT))
	terrain_brush_value = SpinBox.new()
	terrain_brush_value.custom_minimum_size = Vector2(100, 28)
	terrain_brush_value.min_value = -100.0
	terrain_brush_value.max_value = 100.0
	terrain_brush_value.step = 0.5
	terrain_brush_value.value = 1.0
	row.add_child(terrain_brush_value)

	terrain_brush_apply = _button(_t("添加单元格", "Add Cell"), Color("#15456d"), Color("#1d5c92"), C_TEXT, Color("#2e6d9f"))
	terrain_brush_apply.flat = true
	terrain_brush_apply.pressed.connect(_on_terrain_brush_apply)
	col.add_child(terrain_brush_apply)

	terrain_brush_commit = _button(_t("提交地形画笔", "Commit Brush"), Color("#15456d"), Color("#1d5c92"), C_TEXT, Color("#2e6d9f"))
	terrain_brush_commit.flat = true
	terrain_brush_commit.pressed.connect(_on_terrain_brush_commit)
	terrain_brush_commit.disabled = true
	col.add_child(terrain_brush_commit)

	terrain_brush_status = _wrap_label(_t("就绪: 等待选择图层与添加单元格。", "Ready: pick a layer and add cells."), 11, C_MUTED, true)
	col.add_child(terrain_brush_status)


func _build_status_section(parent: VBoxContainer) -> void:
	parent.add_child(_section_header(_t("后端状态 / 暂存导出", "BACKEND STATUS  /  STAGED EXPORT"), C_GREEN))
	var card := _panel(Color("#0b1622"), Color("#28443a"), 7, 9)
	card.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	parent.add_child(card)
	status_label = _wrap_label(_t("连接后端中...", "Connecting to backend..."), 12, C_MUTED, true)
	card.add_child(status_label)

	export_label = _wrap_label(
		_t("尚无暂存导出。导出仅在私有项目目录内验证和暂存。", "No staged export yet. Export validates and stages only inside the private project directory."),
		11, C_MUTED, true)
	parent.add_child(export_label)


func _build_export_center_section(parent: VBoxContainer) -> void:
	parent.add_child(_section_header(_t("导出中心  (暂存运行,只读)", "EXPORT CENTER  (staged runs, read-only)"), C_GREEN))
	var card := _panel(Color("#0b1622"), Color("#28443a"), 7, 9)
	card.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	parent.add_child(card)
	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation", 6)
	card.add_child(col)
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 8)
	col.add_child(row)
	var refresh_button := _button(_t("刷新运行", "Refresh runs"), Color("#172536"), Color("#223850"), C_TEXT, Color("#2f4862"))
	refresh_button.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	refresh_button.pressed.connect(_on_export_center_refresh_pressed)
	row.add_child(refresh_button)
	var revalidate_button := _button(_t("重新验证选中", "Revalidate selected"), Color("#3a2a12"), Color("#5a4322"), C_TEXT, Color("#6d5326"))
	revalidate_button.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	revalidate_button.pressed.connect(_on_export_center_revalidate_pressed)
	row.add_child(revalidate_button)
	export_center_summary = _wrap_label(_t("导出中心: 暂无暂存运行。", "Export center: no staged runs listed yet."), 11, C_MUTED, true)
	col.add_child(export_center_summary)
	export_center_list = ItemList.new()
	export_center_list.custom_minimum_size = Vector2(0, 96)
	export_center_list.select_mode = ItemList.SELECT_SINGLE
	export_center_list.item_selected.connect(_on_export_center_selected)
	col.add_child(export_center_list)
	_staged_runs = []


func _build_savepoint_section(parent: VBoxContainer) -> void:
	parent.add_child(_section_header(_t("保存点  (创建 / 恢复 / 浏览器)", "SAVEPOINTS  (create / resume / browser)"), C_CYAN))
	var card := _panel(Color("#0b1622"), Color("#2a425a"), 7, 9)
	card.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	parent.add_child(card)
	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation", 6)
	card.add_child(col)
	var create_row := HBoxContainer.new()
	create_row.add_theme_constant_override("separation", 8)
	col.add_child(create_row)
	var create_button := _button(_t("创建保存点 (选中物体)", "Create savepoint (selected Prop)"), Color("#15456d"), Color("#1d5c92"), C_TEXT, Color("#2e6d9f"))
	create_button.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	create_button.pressed.connect(_on_savepoint_create_pressed)
	create_row.add_child(create_button)
	savepoint_status = _wrap_label(_t("暂无保存点。", "No savepoints yet."), 11, C_MUTED, true)
	col.add_child(savepoint_status)
	var resume_row := HBoxContainer.new()
	resume_row.add_theme_constant_override("separation", 8)
	col.add_child(resume_row)
	var resume_caption := _label("Resume savepoint ID:", 11, C_MUTED)
	resume_caption.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	resume_row.add_child(resume_caption)
	savepoint_id_input = LineEdit.new()
	savepoint_id_input.placeholder_text = "paste savepoint UUID"
	savepoint_id_input.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	resume_row.add_child(savepoint_id_input)
	var resume_button := _button(_t("恢复", "Resume"), Color("#3a2a12"), Color("#5a4322"), C_TEXT, Color("#6d5326"))
	resume_button.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	resume_button.pressed.connect(_on_savepoint_resume_pressed)
	resume_row.add_child(resume_button)
	var browser_row := HBoxContainer.new()
	browser_row.add_theme_constant_override("separation", 8)
	col.add_child(browser_row)
	var refresh_sp := _button("刷新  Refresh", Color("#172536"), Color("#223850"), C_TEXT, Color("#2f4862"))
	refresh_sp.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	refresh_sp.pressed.connect(_on_savepoint_refresh_pressed)
	browser_row.add_child(refresh_sp)
	savepoint_browser_list = ItemList.new()
	savepoint_browser_list.custom_minimum_size = Vector2(0, 70)
	savepoint_browser_list.select_mode = ItemList.SELECT_SINGLE
	savepoint_browser_list.item_selected.connect(_on_savepoint_browser_selected)
	col.add_child(savepoint_browser_list)
	_refresh_savepoint_browser()


func _on_savepoint_create_pressed() -> void:
	if selected_object.is_empty() or str(selected_object.get("kind", "")) != "Prop":
		_set_status(_t("创建保存点: 先选择一个物体。", "Create savepoint: select a Prop first."), C_ORANGE)
		return
	var pos: Dictionary = selected_object.get("position", {})
	_set_status(_t("正在为 %s 在 (%s, %s, %s) 创建保存点...", "Creating savepoint for %s at (%s, %s, %s)...") % [
		selected_id.substr(0, 8), pos.get("x", ""), pos.get("y", ""), pos.get("z", "")], C_MUTED)
	var response := _run_backend([
		"savepoint", "--object-id", selected_id,
		"--x", "%.6f" % float(pos.get("x", 0.0)),
		"--y", "%.6f" % float(pos.get("y", 0.0)),
		"--z", "%.6f" % float(pos.get("z", 0.0)),
	])
	if response.get("ok", false) != true:
		savepoint_status.text = _friendly_error(response)
		savepoint_status.add_theme_color_override("font_color", C_RED)
		return
	var result: Dictionary = response.get("result", {}) if typeof(response.get("result", {})) == TYPE_DICTIONARY else {}
	var id := str(result.get("savepoint_id", ""))
	if savepoint_id_input != null:
		savepoint_id_input.text = id
	savepoint_status.text = _t("保存点 %s 已在版本 %s (哈希 %s) 创建。粘贴其 ID 以恢复。", "Savepoint %s created at revision %s (hash %s). Paste its ID to resume.") % [
		id.substr(0, 8), result.get("revision", "?"), str(result.get("candidate_hash", "")).substr(0, 12)]
	savepoint_status.add_theme_color_override("font_color", C_GREEN)
	_set_status(_t("保存点已创建: %s | 版本 %s | 尚无 canonical 变更。", "Savepoint created: %s | revision %s | no canonical mutation yet.") % [id.substr(0, 8), result.get("revision", "?")], C_GREEN)
	_refresh_savepoint_browser()


func _on_savepoint_resume_pressed() -> void:
	if savepoint_id_input == null or savepoint_id_input.text.strip_edges() == "":
		_set_status(_t("恢复: 先粘贴保存点 ID。", "Resume: paste a savepoint ID first."), C_ORANGE)
		return
	_set_status(_t("正在恢复保存点 %s...", "Resuming savepoint %s...") % savepoint_id_input.text.strip_edges(), C_MUTED)
	var response := _run_backend(["resume", "--savepoint-id", savepoint_id_input.text.strip_edges()])
	if response.get("ok", false) != true:
		savepoint_status.text = _friendly_error(response)
		savepoint_status.add_theme_color_override("font_color", C_RED)
		return
	var result: Dictionary = response.get("result", {}) if typeof(response.get("result", {})) == TYPE_DICTIONARY else {}
	savepoint_status.text = "Resumed savepoint %s | candidate rev %s | hash %s | objects %s | inspection only, no canonical mutation." % [
		str(result.get("savepoint_id", "")).substr(0, 8), result.get("candidate_revision", "?"),
		str(result.get("candidate_hash", "")).substr(0, 12), result.get("object_count", "?")]
	savepoint_status.add_theme_color_override("font_color", C_ACCENT)
	_set_status(_t("恢复已检查保存点候选;canonical 状态未变 (版本 %d)。", "Resume inspected the savepoint candidate; canonical state unchanged (revision %d).") % revision, C_MUTED)


func _on_savepoint_refresh_pressed() -> void:
	_refresh_savepoint_browser()


func _refresh_savepoint_browser() -> void:
	if savepoint_browser_list == null:
		return
	savepoint_browser_list.clear()
	var response := _run_backend(["list-savepoints"])
	if response.get("ok", false) != true:
		return
	var result: Dictionary = response.get("result", {}) if typeof(response.get("result", {})) == TYPE_DICTIONARY else {}
	var points_value: Variant = result.get("savepoints", [])
	if typeof(points_value) != TYPE_ARRAY:
		return
	for point_value in points_value:
		if typeof(point_value) != TYPE_DICTIONARY:
			continue
		var point: Dictionary = point_value
		var label := "savepoint %s | rev %s | %d move(s)" % [
			str(point.get("savepoint_id", "")).substr(0, 8), point.get("revision", "?"),
			int(point.get("move_count", 0))]
		var index := savepoint_browser_list.add_item(label)
		savepoint_browser_list.set_item_metadata(index, str(point.get("savepoint_id", "")))


func _on_savepoint_browser_selected(index: int) -> void:
	if savepoint_browser_list == null:
		return
	var id := str(savepoint_browser_list.get_item_metadata(index))
	if id == "":
		return
	if savepoint_id_input != null:
		savepoint_id_input.text = id
	_set_status(_t("已选保存点 %s。点击恢复以检查其候选 (无 canonical 变更)。", "Selected savepoint %s. Click Resume to inspect its candidate (no canonical mutation).") % id.substr(0, 8), C_MUTED)


func _build_import_section(parent: VBoxContainer) -> void:
	parent.add_child(_section_header(_t("原型工作区", "PROTOTYPE WORKSPACE"), C_ORANGE))
	var card := _panel(Color("#0b1622"), Color("#5a3a1a"), 7, 9)
	card.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	parent.add_child(card)
	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation", 6)
	card.add_child(col)
	col.add_child(_wrap_label(_t("为 Warband 地图快速试方向。继续最近项目、保留当前地图另开方案，或从源场景重新开始。旧原型不会被覆盖。", "Try directions for a Warband map. Continue a recent project, branch the current map, or start fresh from a source scene. Existing prototypes are preserved."), 11, C_MUTED, true))
	prototype_info = _wrap_label("", 11, C_TEXT, true)
	col.add_child(prototype_info)
	col.add_child(_label(_t("新原型保存位置", "Save new prototype to"), 11, C_MUTED))
	prototype_target_input = LineEdit.new()
	prototype_target_input.text = _next_prototype_path()
	prototype_target_input.placeholder_text = _t("选择新的项目目录，不能覆盖已有项目", "A new project directory; existing projects stay intact")
	col.add_child(prototype_target_input)
	col.add_child(_label(_t("这次想验证什么？", "What should this prototype test?"), 11, C_MUTED))
	prototype_brief_input = TextEdit.new()
	prototype_brief_input.custom_minimum_size = Vector2(0, 64)
	prototype_brief_input.placeholder_text = _t("例如：放弃中央要塞，保留地形，验证两条骑兵侧路。", "For example: abandon the central fort, keep terrain, test two cavalry flanks.")
	col.add_child(prototype_brief_input)
	var fork_button := _button(_t("保留当前地图，另开方案", "Branch current map"), Color("#15456d"), Color("#1d5c92"), C_TEXT, Color("#2e6d9f"))
	fork_button.pressed.connect(_on_prototype_fork_pressed)
	col.add_child(fork_button)
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 8)
	col.add_child(row)
	var caption := _label(_t("重新开始用的源 SCO:", "Source SCO for a fresh start:"), 11, C_MUTED)
	caption.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	row.add_child(caption)
	import_source_input = LineEdit.new()
	import_source_input.placeholder_text = _t("/路径/到/scene.sco", "/path/to/scene.sco")
	import_source_input.text = source_path
	import_source_input.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	row.add_child(import_source_input)
	var import_button := _button(_t("从源场景另起原型", "Start fresh from source"), Color("#15456d"), Color("#1d5c92"), C_TEXT, Color("#2e6d9f"))
	import_button.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	import_button.pressed.connect(_on_import_pressed)
	col.add_child(import_button)
	import_status = _wrap_label(_t("新方案需要新目标。分支保留已提交的地图；重新开始使用只读源场景。", "Give the new direction a brief. Branch keeps committed map edits; a fresh start uses the read-only source scene."), 11, C_MUTED, true)
	col.add_child(import_status)
	var recent_row := HBoxContainer.new()
	recent_row.add_theme_constant_override("separation", 8)
	col.add_child(recent_row)
	var recent_caption := _label(_t("最近私有项目:", "Recent private projects:"), 11, C_MUTED)
	recent_caption.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	recent_row.add_child(recent_caption)
	recent_list = ItemList.new()
	recent_list.custom_minimum_size = Vector2(0, 70)
	recent_list.select_mode = ItemList.SELECT_SINGLE
	recent_list.item_selected.connect(_on_recent_selected)
	recent_row.add_child(recent_list)
	_refresh_recent()


func _next_prototype_path() -> String:
	return project_path.get_base_dir().path_join("prototype-%d-%d" % [int(Time.get_unix_time_from_system()), Time.get_ticks_usec()])


func _on_import_pressed() -> void:
	_create_prototype(false)


func _on_prototype_fork_pressed() -> void:
	_create_prototype(true)


func _create_prototype(branch_current: bool) -> void:
	var destination := prototype_target_input.text.strip_edges()
	var brief := prototype_brief_input.text.strip_edges()
	var source_text := import_source_input.text.strip_edges()
	if destination == "" or not destination.is_absolute_path():
		import_status.text = _t("填写新原型的完整保存路径。", "Enter an absolute path for the new prototype.")
		return
	if brief == "":
		import_status.text = _t("先说明这个新原型要验证什么。", "Describe what this new prototype should test first.")
		return
	if not branch_current and source_text == "":
		import_status.text = _t("重新开始需要源 SCO 路径。", "A fresh start requires a source SCO path.")
		return
	if FileAccess.file_exists(destination) or DirAccess.dir_exists_absolute(destination):
		import_status.text = _t("目标已存在。选择新目录，或从最近项目继续。", "The destination exists. Choose a new directory, or continue a recent project.")
		return
	var saved_project := project_path
	var saved_source := source_path
	var args: Array = ["prepare", "--brief", brief]
	if branch_current:
		args += ["--fork-from", saved_project]
	project_path = destination
	source_path = "" if branch_current else source_text
	var response := _run_backend(args)
	project_path = saved_project
	source_path = saved_source
	if response.get("ok", false) != true:
		import_status.text = _friendly_error(response)
		import_status.add_theme_color_override("font_color", C_RED)
		return
	var new_snapshot: Dictionary = response.get("snapshot", {}) if typeof(response.get("snapshot", {})) == TYPE_DICTIONARY else {}
	if new_snapshot.is_empty():
		import_status.text = _t("新原型未返回快照。", "The new prototype returned no snapshot.")
		return
	_switch_prototype(new_snapshot, destination)
	prototype_target_input.text = _next_prototype_path()
	prototype_brief_input.text = ""
	_refresh_recent()
	import_status.text = _t("已打开新原型。旧原型保留；旧问题和计划未带入。", "Opened the new prototype. The previous prototype is preserved; its questions and plans were not carried over.")
	import_status.add_theme_color_override("font_color", C_GREEN)


func _switch_prototype(new_snapshot: Dictionary, path: String) -> void:
	project_path = path
	source_path = ""
	selected_id = ""
	selected_object = {}
	_ai_plan = {}
	_ai_history.clear()
	last_export = {}
	_staged_runs = []
	_layout_plan_entries = []
	if layout_plan_list != null:
		layout_plan_list.clear()
	if ai_objects_list != null:
		ai_objects_list.clear()
	if ai_history_list != null:
		ai_history_list.clear()
	if ai_plan_text != null:
		ai_plan_text.text = _t("新上下文：描述当前原型的下一步。", "New context: describe the next step for this prototype.")
	_questions = []
	_selected_question = {}
	_question_offset = 0
	_question_next_offset = -1
	if question_list != null:
		question_list.clear()
		question_answer.text = ""
		question_answer_button.disabled = true
		question_cancel_button.disabled = true
		question_next_button.disabled = true
		question_detail.text = _t("已切换原型。手动刷新读取此原型的问题。", "Prototype changed. Refresh manually to read this prototype's questions.")
	_apply_snapshot(new_snapshot, true)
	var prototype: Dictionary = new_snapshot.get("prototype", {})
	import_source_input.text = str(prototype.get("source_path", path.path_join("source.sco")))


func _build_help_section(parent: VBoxContainer) -> void:
	parent.add_child(_section_header("HELP  /  SHORTCUTS  (快捷键)", C_ACCENT))
	var card := _panel(Color("#0b1622"), Color("#22364b"), 7, 9)
	card.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	parent.add_child(card)
	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation", 4)
	card.add_child(col)
	var shortcuts := [
		["F", "聚焦选中对象 / Focus selected"],
		["Home", "总览相机 / Overview camera"],
		["Ctrl+Z", "撤销 / Undo"],
		["Ctrl+Y", "重做 / Redo"],
		["Ctrl+K", "命令面板 / Command palette"],
		["Ctrl+S", "刷新快照 / Refresh snapshot"],
		["Ctrl+E", "导出 / Export"],
		["1-6", "图层开关 / Layer toggles"],
		["Esc", "取消拖拽 / Cancel drag"],
		["右键拖拽", "旋转相机 / Orbit camera"],
		["滚轮", "缩放 / Zoom"],
	]
	for entry in shortcuts:
		var row := HBoxContainer.new()
		row.add_theme_constant_override("separation", 8)
		col.add_child(row)
		var key_label := _label(entry[0], 11, C_ACCENT)
		key_label.custom_minimum_size = Vector2(80, 0)
		key_label.add_theme_color_override("font_color", C_ACCENT)
		row.add_child(key_label)
		var desc_label := _label(entry[1], 11, C_MUTED)
		desc_label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		row.add_child(desc_label)


func _build_question_inbox(parent: VBoxContainer) -> void:
	parent.add_child(_section_header(_t("Agent 澄清问题", "AGENT CLARIFICATIONS"), C_ACCENT))
	var col := VBoxContainer.new()
	parent.add_child(col)
	col.add_child(_wrap_label(_t("手动刷新读取 agent 的问题。回答仅补充需求，不会批准或执行编辑。", "Refresh manually to read agent questions. Answers clarify requirements and never approve or run edits."), 11, C_MUTED, true))
	var actions := HBoxContainer.new()
	col.add_child(actions)
	var refresh := Button.new()
	refresh.text = _t("刷新问题", "Refresh questions")
	refresh.pressed.connect(_on_questions_refresh_pressed)
	actions.add_child(refresh)
	question_next_button = Button.new()
	question_next_button.text = _t("下一页", "Next page")
	question_next_button.disabled = true
	question_next_button.pressed.connect(_on_questions_next_pressed)
	actions.add_child(question_next_button)
	question_list = ItemList.new()
	question_list.custom_minimum_size = Vector2(0, 90)
	question_list.item_selected.connect(_on_question_selected)
	col.add_child(question_list)
	question_detail = _wrap_label(_t("尚未读取问题。", "Questions have not been loaded."), 11, C_MUTED, true)
	col.add_child(question_detail)
	question_answer = TextEdit.new()
	question_answer.custom_minimum_size = Vector2(0, 75)
	question_answer.placeholder_text = _t("输入回答，可选择建议或自由说明。", "Enter an answer, using a suggestion or your own words.")
	col.add_child(question_answer)
	question_answer_button = Button.new()
	question_answer_button.text = _t("提交回答", "Submit answer")
	question_answer_button.disabled = true
	question_answer_button.pressed.connect(_on_question_answer_pressed)
	col.add_child(question_answer_button)
	question_cancel_button = Button.new()
	question_cancel_button.text = _t("取消问题", "Cancel question")
	question_cancel_button.disabled = true
	question_cancel_button.pressed.connect(_on_question_cancel_pressed)
	col.add_child(question_cancel_button)


func _on_questions_refresh_pressed() -> void:
	_question_offset = 0
	_load_questions()


func _on_questions_next_pressed() -> void:
	if _question_next_offset >= 0:
		_question_offset = _question_next_offset
		_load_questions()


func _load_questions() -> void:
	var response := _run_backend(["list-questions", "--limit", "20", "--offset", str(_question_offset)])
	if response.get("ok", false) != true:
		question_detail.text = _friendly_error(response)
		return
	var result: Dictionary = response.get("result", {})
	_questions = result.get("questions", [])
	_selected_question = {}
	question_list.clear()
	question_answer.text = ""
	question_answer_button.disabled = true
	question_cancel_button.disabled = true
	for value in _questions:
		var item: Dictionary = value
		var state := str(item.get("status", ""))
		var state_text := _t("待回答", "Pending")
		if state == "answered":
			state_text = _t("已回答", "Answered")
		elif state == "cancelled":
			state_text = _t("已取消", "Cancelled")
		question_list.add_item("[%s] %s" % [state_text, str(item.get("question", "")).replace("\n", " ").left(90)])
	var next_value: Variant = result.get("next_offset")
	_question_next_offset = -1 if next_value == null else int(next_value)
	question_next_button.disabled = _question_next_offset < 0
	question_detail.text = _t("共 %d 个问题。选择问题查看并回答。", "%d questions. Select one to view and answer.") % int(result.get("total", 0))


func _on_question_selected(index: int) -> void:
	if index < 0 or index >= _questions.size():
		return
	_selected_question = _questions[index]
	var item: Dictionary = _selected_question
	var options: Array = item.get("options", [])
	var option_text := ""
	for option in options:
		option_text += "\n• " + str(option)
	question_detail.text = _t("问题: %s\n背景: %s\n建议（也可自由回答）: %s\n依据版本 %d，当前版本 %d", "Question: %s\nContext: %s\nSuggestions (free text also accepted): %s\nBasis revision %d, current revision %d") % [str(item.get("question", "")), str(item.get("context", "")), option_text, int(item.get("basis_revision", 0)), int(item.get("current_revision", 0))]
	if bool(item.get("stale", false)):
		question_detail.text += _t("\n场景已变化，agent 继续前必须重新检查。", "\nThe scene changed. The agent must inspect it again before continuing.")
	var answer_value: Variant = item.get("answer")
	question_answer.text = "" if answer_value == null else str(answer_value)
	var pending := str(item.get("status", "")) == "pending"
	question_answer.editable = pending
	question_answer_button.disabled = not pending
	question_cancel_button.disabled = not pending


func _on_question_answer_pressed() -> void:
	_submit_question("answer-question")


func _on_question_cancel_pressed() -> void:
	_submit_question("cancel-question")


func _submit_question(command: String) -> void:
	if _selected_question.is_empty() or str(_selected_question.get("status", "")) != "pending":
		return
	var args: Array = [command, "--question-id", str(_selected_question.get("question_id", ""))]
	if command == "answer-question":
		if question_answer.text.strip_edges() == "":
			question_detail.text = _t("先输入回答。", "Enter an answer first.")
			return
		args += ["--answer", question_answer.text.strip_edges()]
	var response := _run_backend(args)
	if response.get("ok", false) != true:
		question_detail.text = _friendly_error(response)
		return
	_load_questions()
	_set_status(_t("问题已更新。没有批准或执行场景编辑。", "Question updated. No scene edit was approved or executed."), C_GREEN)


func _build_ai_section(parent: VBoxContainer) -> void:
	_build_question_inbox(parent)
	parent.add_child(_section_header(_t("规则计划助手  (预览 -> 批准)", "RULE-BASED PLAN HELPER  (preview -> approve)"), C_ACCENT))
	var card := _panel(Color("#0b1622"), Color("#22364b"), 7, 9)
	card.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	parent.add_child(card)
	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation", 6)
	card.add_child(col)
	ai_input = LineEdit.new()
	ai_input.placeholder_text = _t("指定物体名称或 ID 和偏移，例如 dY=5", "Specify an object name or ID and offsets, e.g. dY=5")
	ai_input.size_flags_vertical = Control.SIZE_EXPAND_FILL
	ai_input.custom_minimum_size = Vector2(0, 60)
	col.add_child(ai_input)
	var generate_btn := _button("生成计划  Generate Plan", Color("#15456d"), Color("#1d5c92"), C_TEXT, Color("#2e6d9f"))
	generate_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	generate_btn.pressed.connect(_on_ai_generate_pressed)
	col.add_child(generate_btn)
	ai_plan_text = _wrap_label(_t("AI 计划: 描述变更并点击生成计划。", "AI plan: describe a change and click Generate Plan."), 11, C_MUTED, true)
	col.add_child(ai_plan_text)
	ai_objects_list = ItemList.new()
	ai_objects_list.custom_minimum_size = Vector2(0, 80)
	ai_objects_list.select_mode = ItemList.SELECT_SINGLE
	col.add_child(ai_objects_list)
	var ai_actions := HBoxContainer.new()
	ai_actions.add_theme_constant_override("separation", 8)
	col.add_child(ai_actions)
	var ai_edit := _button(_t("编辑计划  Edit Plan", "编辑计划  Edit Plan"), Color("#3a2a12"), Color("#5a4322"), C_TEXT, Color("#6d5326"))
	ai_edit.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	ai_edit.pressed.connect(_on_ai_edit_pressed)
	ai_actions.add_child(ai_edit)
	var ai_approve := _button("批准  Approve", Color("#1f6b45"), Color("#288c59"), Color.WHITE, Color("#3aa870"))
	ai_approve.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	ai_approve.pressed.connect(_on_ai_approve_pressed)
	ai_actions.add_child(ai_approve)
	var ai_reject := _button("拒绝  Reject", Color("#3a2a12"), Color("#5a4322"), C_TEXT, Color("#6d5326"))
	ai_reject.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	ai_reject.pressed.connect(_on_ai_reject_pressed)
	ai_actions.add_child(ai_reject)
	ai_history_list = ItemList.new()
	ai_history_list.custom_minimum_size = Vector2(0, 60)
	ai_history_list.select_mode = ItemList.SELECT_SINGLE
	col.add_child(ai_history_list)


func _on_ai_generate_pressed() -> void:
	if ai_input == null:
		return
	_ai_plan = {}
	ai_objects_list.clear()
	for node in ai_ghosts:
		if node != null:
			node.visible = false
	var text := ai_input.text.strip_edges()
	if text == "":
		ai_plan_text.text = _t("AI 计划: 先输入描述。", "AI plan: enter a description first.")
		ai_plan_text.add_theme_color_override("font_color", C_ORANGE)
		return
	var plan := _parse_ai_request(text)
	if plan.is_empty():
		ai_plan_text.text = _t("请明确唯一物体 ID 或名称与偏移，例如 move <ID> dY=5；批量移动用 all Props。", "Specify a unique object ID or name and offsets, e.g. move <ID> dY=5; use all Props for a batch.")
		ai_plan_text.add_theme_color_override("font_color", C_RED)
		return
	_ai_plan = plan
	ai_objects_list.clear()
	var objects_value: Variant = plan.get("objects", [])
	if typeof(objects_value) == TYPE_ARRAY:
		for obj_value in objects_value:
			if typeof(obj_value) == TYPE_DICTIONARY:
				var obj: Dictionary = obj_value
				ai_objects_list.add_item("%s  |  %s  ->  (%s, %s, %s)" % [
					str(obj.get("name", "")).substr(0, 20), str(obj.get("kind", "")),
					float(obj.get("after_x", 0.0)), float(obj.get("after_y", 0.0)), float(obj.get("after_z", 0.0))])
	var action_label := str(plan.get("action", ""))
	var param_text := str(plan.get("params", {}))
	ai_plan_text.text = _t("AI 计划: 操作=%s | %d 物体 | 参数=%s\n批准通过 MCP 提交,或拒绝丢弃。", "AI plan: action=%s | %d object(s) | params=%s\nApprove to commit through MCP, or Reject to discard.") % [
		action_label, objects_value.size() if typeof(objects_value) == TYPE_ARRAY else 0, param_text]
	ai_plan_text.add_theme_color_override("font_color", C_ACCENT)
	_show_ai_diff_ghosts(plan)


func _show_ai_diff_ghosts(plan: Dictionary) -> void:
	for node in ai_ghosts:
		if node != null:
			node.visible = false
	var objects_value: Variant = plan.get("objects", [])
	if typeof(objects_value) != TYPE_ARRAY:
		return
	for index in range(ai_ghosts.size()):
		if index < objects_value.size():
			var obj: Dictionary = objects_value[index]
			var base := _obj_base(obj)
			ai_ghosts[index].visible = true
			# Use full after-position from the plan (dx/dy/dz all applied).
			ai_ghosts[index].position = Vector3(
				float(obj.get("after_x", base.x / NATIVE_SCALE)) * NATIVE_SCALE,
				float(obj.get("after_z", base.z / NATIVE_SCALE)) * NATIVE_SCALE,
				float(obj.get("after_y", base.y / NATIVE_SCALE)) * NATIVE_SCALE)
		else:
			ai_ghosts[index].visible = false


func _on_ai_approve_pressed() -> void:
	if _ai_plan.is_empty():
		_set_status(_t("AI: 无可批准的计划。", "AI: no plan to approve."), C_ORANGE)
		return
	var plan: Dictionary = _ai_plan
	# Stale revision check: if the plan's basis revision no longer matches
	# the current revision, the plan is stale and must be regenerated.
	var basis_rev := int(plan.get("basis_revision", -1))
	if basis_rev >= 0 and basis_rev != revision:
		ai_plan_text.text = _t("AI 计划已过期 (计划基于版本 %d,当前版本 %d)。\n请重新生成计划。", "AI plan is stale (plan based on revision %d, current revision %d).\nPlease regenerate the plan.") % [basis_rev, revision]
		ai_plan_text.add_theme_color_override("font_color", C_RED)
		_set_status(_t("AI 计划已过期,请重新生成。", "AI plan is stale; please regenerate."), C_RED)
		return
	var action := str(plan.get("action", ""))
	var params: Dictionary = plan.get("params", {}) if typeof(plan.get("params", {})) == TYPE_DICTIONARY else {}
	var objects_value: Variant = plan.get("objects", [])
	if typeof(objects_value) != TYPE_ARRAY:
		_set_status(_t("AI: 计划无物体。", "AI: plan has no objects."), C_RED)
		return
	var count := 0
	for obj_value in objects_value:
		if typeof(obj_value) != TYPE_DICTIONARY:
			continue
		var obj: Dictionary = obj_value
		var object_id := str(obj.get("id", ""))
		var response := _run_backend([
			"commit-move", "--object-id", object_id,
			"--dx", "%.6f" % float(params.get("dx", 0.0)),
			"--dy", "%.6f" % float(params.get("dy", 0.0)),
			"--dz", "%.6f" % float(params.get("dz", 0.0)),
		])
		if response.get("ok", false) != true:
			_set_status(_t("AI 提交停止: %s", "AI commit stopped: %s") % _friendly_error(response), C_RED)
			return
		_after_backend_response(response, "commit")
		count += 1
	for node in ai_ghosts:
		if node != null:
			node.visible = false
	ai_plan_text.text = _t("AI: 已通过 MCP 提交 %d 次操作 | 版本 %d。", "AI: committed %d operation(s) through MCP | revision %d.") % [count, revision]
	ai_plan_text.add_theme_color_override("font_color", C_GREEN)
	_set_status(_t("AI 助手已提交 %d 次操作 | 版本 %d。", "AI assistant committed %d operation(s) | revision %d.") % [count, revision], C_GREEN)
	# Record AI operation in history.
	_ai_history.append({
		"action": action, "count": count, "revision": revision,
		"text": ai_input.text.strip_edges() if ai_input != null else "",
		"outcome": "approved",
	})
	if ai_history_list != null:
		ai_history_list.add_item(_t("AI 批准: %s | %d 物体 | 版本 %d", "AI approve: %s | %d objects | revision %d") % [
			action, count, revision])


func _on_ai_reject_pressed() -> void:
	for node in ai_ghosts:
		if node != null:
			node.visible = false
	ai_plan_text.text = _t("AI 计划已拒绝。无 canonical 变更 (版本 %d)。", "AI plan rejected. No canonical mutation (revision %d).") % revision
	ai_plan_text.add_theme_color_override("font_color", C_ORANGE)
	_set_status(_t("AI 计划已拒绝; 无 canonical 变更 (版本 %d, 哈希 %s)。", "AI plan rejected; no canonical mutation (revision %d, hash %s).") % [revision, _short_hash()], C_MUTED)
	# Record rejected plan in history.
	if not _ai_plan.is_empty():
		_ai_history.append({
			"action": str(_ai_plan.get("action", "")),
			"count": int(_ai_plan.get("objects", []).size()) if typeof(_ai_plan.get("objects", [])) == TYPE_ARRAY else 0,
			"revision": revision, "text": ai_input.text.strip_edges() if ai_input != null else "",
			"outcome": "rejected",
		})
		if ai_history_list != null:
			ai_history_list.add_item(_t("AI 拒绝: 版本 %d", "AI reject: revision %d") % revision)
	_ai_plan = {}
	ai_objects_list.clear()


func _on_ai_edit_pressed() -> void:
	if _ai_plan.is_empty():
		_set_status(_t("AI: 无可编辑的计划。", "AI: no plan to edit."), C_ORANGE)
		return
	# Show editable offset fields for the current plan params.
	var params: Dictionary = _ai_plan.get("params", {}) if typeof(_ai_plan.get("params", {})) == TYPE_DICTIONARY else {}
	var dx := float(params.get("dx", 0.0))
	var dy := float(params.get("dy", 0.0))
	var dz := float(params.get("dz", 0.0))
	var count := int(_ai_plan.get("objects", []).size()) if typeof(_ai_plan.get("objects", [])) == TYPE_ARRAY else 0
	ai_plan_text.text = _t(
		"AI 计划编辑: dX=%.2f dY=%.2f dZ=%.2f | %d 物体\n输入新偏移 (格式: dX=1 dY=5 dZ=0) 后点击生成计划重新生成。",
		"AI plan edit: dX=%.2f dY=%.2f dZ=%.2f | %d objects\nEnter new offsets (format: dX=1 dY=5 dZ=0) then click Generate Plan to regenerate."
	) % [dx, dy, dz, count]
	ai_plan_text.add_theme_color_override("font_color", C_ACCENT)
	# Preserve the target so regeneration changes only the requested offsets.
	var target := "all Props"
	if str(_ai_plan.get("action", "")) != "batch_move":
		if count != 1:
			return
		target = str(_ai_plan["objects"][0].get("id", ""))
	if ai_input != null:
		ai_input.text = "move %s dX=%s dY=%s dZ=%s" % [target, str(dx), str(dy), str(dz)]
		ai_input.grab_focus()
	_set_status(_t("AI 计划已载入偏移量到输入框,修改后点击生成计划。", "AI plan offsets loaded into input; edit then click Generate Plan."), C_MUTED)


func _parse_ai_request(text: String) -> Dictionary:
	var lower := text.to_lower()
	var dy := 0.0
	var dx := 0.0
	var dz := 0.0
	# Parse "dY=5" or "dy=5" or "by 5"
	var dy_match := RegEx.create_from_string(r"[dD][yY]\s*=\s*([-+]?\d*\.?\d+)").search(text)
	if dy_match != null:
		dy = float(dy_match.get_string(1))
	elif RegEx.create_from_string(r"by\s+([-+]?\d*\.?\d+)").search(text) != null:
		var by_match := RegEx.create_from_string(r"by\s+([-+]?\d*\.?\d+)").search(text)
		dy = float(by_match.get_string(1))
	var dx_match := RegEx.create_from_string(r"[dD][xX]\s*=\s*([-+]?\d*\.?\d+)").search(text)
	if dx_match != null:
		dx = float(dx_match.get_string(1))
	var dz_match := RegEx.create_from_string(r"[dD][zZ]\s*=\s*([-+]?\d*\.?\d+)").search(text)
	if dz_match != null:
		dz = float(dz_match.get_string(1))
	if dy_match == null and dx_match == null and dz_match == null and RegEx.create_from_string(r"by\s+([-+]?\d*\.?\d+)").search(text) == null:
		return {}
	var params := {"dx": dx, "dy": dy, "dz": dz}
	# Determine action and affected objects.
	if lower.contains("all props") or lower.contains("all prop") or lower.contains("every prop"):
		var props := []
		for item in objects:
			if str(item.get("kind", "")) == "Prop":
				var base := _obj_base(item)
				props.append({
					"id": str(item.get("id", "")), "name": str(item.get("name", "")),
					"kind": "Prop",
					"after_x": float(item.get("position", {}).get("x", 0.0)) + dx,
					"after_y": float(item.get("position", {}).get("y", 0.0)) + dy,
					"after_z": float(item.get("position", {}).get("z", 0.0)) + dz,
				})
		return {"action": "batch_move", "params": params, "objects": props, "basis_revision": revision}
	var id_matches: Array = []
	var name_matches: Array = []
	for item in objects:
		if str(item.get("kind", "")) != "Prop":
			continue
		var object_id := str(item.get("id", "")).to_lower()
		var name := str(item.get("name", "")).to_lower()
		if object_id != "" and lower.contains(object_id.substr(0, 8)):
			id_matches.append(item)
		if name != "" and lower.contains(name):
			name_matches.append(item)
	var matches: Array = id_matches if not id_matches.is_empty() else name_matches
	if matches.size() != 1:
		return {}
	var item: Dictionary = matches[0]
	return {"action": "move", "params": params, "objects": [{
		"id": str(item.get("id", "")), "name": str(item.get("name", "")),
		"kind": str(item.get("kind", "")),
		"after_x": float(item.get("position", {}).get("x", 0.0)) + dx,
		"after_y": float(item.get("position", {}).get("y", 0.0)) + dy,
		"after_z": float(item.get("position", {}).get("z", 0.0)) + dz,
	}], "basis_revision": revision}


func _build_duplicate_section(parent: VBoxContainer) -> void:
	parent.add_child(_section_header(_t("复制 / 删除 / 阵列", "DUPLICATE / DELETE  /  ARRAY"), C_ORANGE))
	var card := _panel(Color("#0b1622"), Color("#5a3a1a"), 7, 9)
	card.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	parent.add_child(card)
	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation", 6)
	card.add_child(col)
	var actions := HBoxContainer.new()
	actions.add_theme_constant_override("separation", 8)
	col.add_child(actions)
	var dup_btn := _button("复制选中  Duplicate", Color("#15456d"), Color("#1d5c92"), C_TEXT, Color("#2e6d9f"))
	dup_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	dup_btn.pressed.connect(_on_duplicate_pressed)
	actions.add_child(dup_btn)
	var del_btn := _button("删除选中  Delete", Color("#3a1515"), Color("#5a2230"), C_TEXT, Color("#6d3040"))
	del_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	del_btn.pressed.connect(_on_delete_pressed)
	actions.add_child(del_btn)
	var confirm_del := CheckBox.new()
	confirm_del.text = "确认删除 / Confirm delete"
	col.add_child(confirm_del)
	confirm_delete_check = confirm_del
	var array_row := HBoxContainer.new()
	array_row.add_theme_constant_override("separation", 8)
	col.add_child(array_row)
	var array_caption := _label("阵列 dY / Array dY:", 11, C_MUTED)
	array_caption.size_flags_vertical = Control.SIZE_SHRINK_CENTER
	array_row.add_child(array_caption)
	array_spin_y = SpinBox.new()
	array_spin_y.min_value = -1000.0
	array_spin_y.max_value = 1000.0
	array_spin_y.step = 1.0
	array_spin_y.value = 5.0
	array_spin_y.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	array_row.add_child(array_spin_y)
	var count_spin := SpinBox.new()
	count_spin.min_value = 1.0
	count_spin.max_value = 100.0
	count_spin.step = 1.0
	count_spin.value = 3.0
	count_spin.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	array_row.add_child(count_spin)
	array_count_spin = count_spin
	var array_btn := _button("阵列放置  Array Place", Color("#15456d"), Color("#1d5c92"), C_TEXT, Color("#2e6d9f"))
	array_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	array_btn.pressed.connect(_on_array_pressed)
	col.add_child(array_btn)
	duplicate_status = _wrap_label(_t("复制: 选择物体,点击复制。阵列: 选择物体,设置 dY + 数量,点击阵列放置。", "Duplicate: select a Prop, click Duplicate. Array: select a Prop, set dY + count, click Array Place."), 11, C_MUTED, true)
	col.add_child(duplicate_status)


func _on_duplicate_pressed() -> void:
	if selected_object.is_empty() or str(selected_object.get("kind", "")) != "Prop":
		_set_status(_t("复制: 先选择一个物体。", "Duplicate: select a Prop first."), C_ORANGE)
		return
	var pos: Dictionary = selected_object.get("position", {})
	_set_status(_t("正在通过 MCP 复制 %s...", "Duplicating %s via MCP...") % selected_id.substr(0, 8), C_MUTED)
	var response := _run_backend(["duplicate", "--object-id", selected_id])
	if response.get("ok", false) != true:
		duplicate_status.text = "Duplicate failed: " + _friendly_error(response)
		duplicate_status.add_theme_color_override("font_color", C_RED)
		return
	_after_backend_response(response, "duplicate")
	var result: Dictionary = response.get("result", {}) if typeof(response.get("result", {})) == TYPE_DICTIONARY else {}
	var new_id := str(result.get("new_object_id", ""))
	_refresh_selection_panel()
	_set_status(_t("已复制 %s -> %s | 版本 %d。", "Duplicated %s -> %s | revision %d.") % [selected_id.substr(0, 8), new_id.substr(0, 8), revision], C_GREEN)


func _on_delete_pressed() -> void:
	if selected_object.is_empty() or str(selected_object.get("kind", "")) != "Prop":
		_set_status(_t("删除: 先选择一个物体。", "Delete: select a Prop first."), C_ORANGE)
		return
	if confirm_delete_check == null or not confirm_delete_check.button_pressed:
		_set_status(_t("删除: 先勾选确认框。", "Delete: tick the confirm checkbox first."), C_ORANGE)
		return
	var object_id := selected_id
	_set_status(_t("正在通过 MCP 删除 %s...", "Deleting %s via MCP...") % object_id.substr(0, 8), C_MUTED)
	var response := _run_backend(["delete", "--object-id", object_id])
	if response.get("ok", false) != true:
		duplicate_status.text = "Delete failed: " + _friendly_error(response)
		duplicate_status.add_theme_color_override("font_color", C_RED)
		return
	_after_backend_response(response, "delete")
	selected_id = ""
	selected_object = {}
	selected_objects.clear()
	_refresh_selection_panel()
	_set_status(_t("已删除 %s | 版本 %d。", "Deleted %s | revision %d.") % [object_id.substr(0, 8), revision], C_GREEN)


func _on_array_pressed() -> void:
	if selected_object.is_empty() or str(selected_object.get("kind", "")) != "Prop":
		_set_status(_t("阵列: 先选择一个物体。", "Array: select a Prop first."), C_ORANGE)
		return
	var base_pos: Dictionary = selected_object.get("position", {})
	var dy := array_spin_y.value if array_spin_y != null else 0.0
	var count := int(array_count_spin.value) if array_count_spin != null else 3
	var base_x := float(base_pos.get("x", 0.0))
	var base_y := float(base_pos.get("y", 0.0))
	_set_status(_t("正在通过 MCP 在 dY=%+.1f 阵列放置 %d 个副本...", "Array placing %d copies at dY=%+.1f via MCP...") % [count, dy], C_MUTED)
	var committed := 0
	for index in range(count):
		var new_x := base_x + float(index)
		var response := _run_backend([
			"duplicate", "--object-id", selected_id,
			"--dx", "%.6f" % (new_x - base_x), "--dy", "%.6f" % dy, "--dz", "0.000000",
		])
		if response.get("ok", false) != true:
			_set_status(_t("阵列在副本 %d/%d 停止: %s", "Array stopped at copy %d/%d: %s") % [index + 1, count, _friendly_error(response)], C_RED)
			return
		_after_backend_response(response, "duplicate")
		committed += 1
	_refresh_selection_panel()
	_set_status(_t("阵列已放置 %d 个副本 | 版本 %d。", "Array placed %d copies | revision %d.") % [committed, revision], C_GREEN)


func _build_evidence_section(parent: VBoxContainer) -> void:
	parent.add_child(_section_header(_t("证据面板  (G1-G5)", "EVIDENCE DASHBOARD  (G1-G5)"), C_GREEN))
	var card := _panel(Color("#0b1622"), Color("#28443a"), 7, 9)
	card.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	parent.add_child(card)
	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation", 6)
	card.add_child(col)
	evidence_summary = _wrap_label(_t("加载 G1-G5 证据...", "Loading G1-G5 evidence..."), 11, C_MUTED, true)
	col.add_child(evidence_summary)
	evidence_gates_list = ItemList.new()
	evidence_gates_list.custom_minimum_size = Vector2(0, 120)
	evidence_gates_list.select_mode = ItemList.SELECT_SINGLE
	col.add_child(evidence_gates_list)
	var refresh_btn := _button("刷新  Refresh", Color("#172536"), Color("#223850"), C_TEXT, Color("#2f4862"))
	refresh_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	refresh_btn.pressed.connect(_on_evidence_refresh_pressed)
	col.add_child(refresh_btn)
	_on_evidence_refresh_pressed()


func _on_evidence_refresh_pressed() -> void:
	if evidence_gates_list == null:
		return
	evidence_gates_list.clear()
	var response := _run_backend(["evidence-dashboard"])
	if response.get("ok", false) != true:
		evidence_summary.text = "Evidence dashboard: backend unavailable."
		return
	var gates_value: Variant = response.get("gates", {})
	if typeof(gates_value) != TYPE_DICTIONARY:
		evidence_summary.text = "Evidence dashboard: no gate data."
		return
	var gates: Dictionary = gates_value
	var pass_count := 0
	var not_verified_count := 0
	for key in gates.keys():
		var status := str(gates[key])
		var label := "%s: %s" % [key, status]
		if status.contains("PASS"):
			pass_count += 1
			label = "%s  PASS" % key
		elif status.contains("NOT VERIFIED"):
			not_verified_count += 1
		var idx := evidence_gates_list.add_item(label)
		evidence_gates_list.set_item_metadata(idx, key)
	evidence_summary.text = "G1-G5: %d PASS, %d NOT VERIFIED | click a row for details | G3-G5 need human playtesting" % [
		pass_count, not_verified_count]



func _build_advisory_section(parent: VBoxContainer) -> void:
	parent.add_child(_section_header(_t("建议  (连通性 / 风险 / 自然)", "ADVISORIES  (connectivity / risk / nature)"), C_ORANGE))
	var card := _panel(Color("#0b1622"), Color("#5a3a1a"), 7, 9)
	card.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	parent.add_child(card)
	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation", 6)
	card.add_child(col)
	advisory_info = _wrap_label(_t("建议: 评估中...", "Advisories: evaluating..."), 11, C_MUTED, true)
	col.add_child(advisory_info)
	var refresh_btn := _button("刷新  Refresh", Color("#172536"), Color("#223850"), C_TEXT, Color("#2f4862"))
	refresh_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	refresh_btn.pressed.connect(_on_advisory_refresh_pressed)
	col.add_child(refresh_btn)


func _on_advisory_refresh_pressed() -> void:
	if advisory_info == null:
		return
	var findings := []
	var validation: Dictionary = validation if typeof(validation) == TYPE_DICTIONARY else {}
	if bool(validation.get("unknown_bytes_at_risk", false)):
		findings.append({"text": "Unknown bytes at risk - export advisory", "level": "risk"})
	if bool(validation.get("ai_mesh_stale", false)):
		findings.append({"text": "AI mesh is stale - re-export advisory", "level": "stale"})
	var entry_count := int(kind_counts.get("Entry", 0))
	if entry_count == 0:
		findings.append({"text": "No Entry objects - spawn connectivity advisory", "level": "info"})
	var prop_count := int(kind_counts.get("Prop", 0))
	if prop_count > 150:
		findings.append({"text": "High Prop density - spatial risk advisory (%d Props)" % prop_count, "level": "info"})
	var terrain: Dictionary = {}
	if typeof(terrain_data) == TYPE_DICTIONARY:
		terrain = terrain_data
	if terrain.get("status", "") == "available":
		var elev: Dictionary = {}
		if typeof(terrain.get("elevation", {})) == TYPE_DICTIONARY:
			elev = terrain.get("elevation", {})
		var max_h: float = float(elev.get("max", 0.0))
		var min_h: float = float(elev.get("min", 0.0))
		if max_h - min_h > 30.0:
			findings.append({"text": "High elevation range (%.1f to %.1f) - terrain advisory" % [min_h, max_h], "level": "info"})
	# Manual read-only MCP advisory refresh: route findings, risk summary and estimated height baseline.
	var advisory_response := _run_backend(["advisories"])
	if bool(advisory_response.get("ok", false)):
		var advisory_result: Dictionary = {}
		if typeof(advisory_response.get("result", {})) == TYPE_DICTIONARY:
			advisory_result = advisory_response.get("result", {})
		var route_value: Variant = advisory_result.get("route_check", {})
		if typeof(route_value) == TYPE_DICTIONARY:
			var route: Dictionary = route_value
			var route_summary: Dictionary = {}
			if typeof(route.get("summary", {})) == TYPE_DICTIONARY:
				route_summary = route.get("summary", {})
			findings.append({"text": "[estimated/advisory] Route check: %d finding(s), blocked_entry=%d outside_bounds=%d unreachable_spawn=%d" % [
				int(route_summary.get("total", 0)), int(route_summary.get("blocked_entry", 0)),
				int(route_summary.get("outside_bounds", 0)), int(route_summary.get("unreachable_spawn", 0))], "level": "info"})
			var route_findings_value: Variant = route.get("findings", [])
			if typeof(route_findings_value) == TYPE_ARRAY:
				var shown := 0
				for route_finding_value in route_findings_value:
					if shown >= 6:
						break
					if typeof(route_finding_value) == TYPE_DICTIONARY:
						var route_finding: Dictionary = route_finding_value
						findings.append({"text": "[estimated] %s: %s — %s" % [
							str(route_finding.get("code", "")), str(route_finding.get("object_id", "")),
							str(route_finding.get("reason", ""))], "level": "info"})
						shown += 1
		var risk_summary_value: Variant = advisory_result.get("risk_summary", {})
		if typeof(risk_summary_value) == TYPE_DICTIONARY:
			var risk_summary: Dictionary = risk_summary_value
			findings.append({"text": "[advisory/estimated] Risk report: %d finding(s), blocked_entry=%d" % [
				int(risk_summary.get("total", 0)), int(risk_summary.get("blocked_entry", 0))], "level": "info"})
		var height_value: Variant = advisory_result.get("height_baseline", {})
		if typeof(height_value) == TYPE_DICTIONARY:
			var height_info: Dictionary = height_value
			if str(height_info.get("status", "")) == "available":
				var baseline_summary: Dictionary = {}
				if typeof(height_info.get("summary", {})) == TYPE_DICTIONARY:
					baseline_summary = height_info.get("summary", {})
				var fingerprint := str(baseline_summary.get("fingerprint", ""))
				if fingerprint.length() > 12:
					fingerprint = fingerprint.substr(0, 12)
				findings.append({"text": "[estimated/advisory] Terrain-code height baseline: %.2f..%.2f m (fingerprint %s), not canonical" % [
					float(baseline_summary.get("min", 0.0)), float(baseline_summary.get("max", 0.0)), fingerprint], "level": "info"})
			else:
				findings.append({"text": "[estimated/advisory] Height baseline: %s" % str(height_info.get("reason", height_info.get("status", "unavailable"))), "level": "info"})
	else:
		var error_value: Variant = advisory_response.get("error", {})
		var error_code := "backend_error"
		if typeof(error_value) == TYPE_DICTIONARY:
			error_code = str((error_value as Dictionary).get("code", "backend_error"))
		findings.append({"text": "[advisory] MCP advisory read unavailable: %s" % error_code, "level": "info"})
	if findings.is_empty():
		advisory_info.text = "Advisories: no findings. Scene looks clean."
		advisory_info.add_theme_color_override("font_color", C_GREEN)
		return
	var text := "Advisories: %d finding(s)\n" % findings.size()
	for finding_value in findings:
		if typeof(finding_value) != TYPE_DICTIONARY:
			continue
		var finding: Dictionary = finding_value
		var icon: String = "[RISK]" if str(finding.get("level", "")) == "risk" else ("[STALE]" if str(finding.get("level", "")) == "stale" else "[INFO]")
		text += "%s %s\n" % [icon, str(finding.get("text", ""))]
	advisory_info.text = text
	var has_risk: bool = false
	for f in findings:
		if typeof(f) == TYPE_DICTIONARY and str((f as Dictionary).get("level", "")) == "risk":
			has_risk = true
			break
	advisory_info.add_theme_color_override("font_color", C_ORANGE if has_risk else C_ACCENT)


func _build_comparison_section(parent: VBoxContainer) -> void:
	parent.add_child(_section_header(_t("对比  (版本差异)", "COMPARISON  (revision diff)"), C_CYAN))
	var card := _panel(Color("#0b1622"), Color("#2a425a"), 7, 9)
	card.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	parent.add_child(card)
	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation", 6)
	card.add_child(col)
	comparison_info = _wrap_label(_t("对比: 加载两个快照进行对比。", "Comparison: load two snapshots to compare."), 11, C_MUTED, true)
	col.add_child(comparison_info)
	var compare_row := HBoxContainer.new()
	compare_row.add_theme_constant_override("separation", 8)
	col.add_child(compare_row)
	var rev_a_spin := SpinBox.new()
	rev_a_spin.min_value = 0.0
	rev_a_spin.max_value = 100.0
	rev_a_spin.step = 1.0
	rev_a_spin.value = 0.0
	rev_a_spin.custom_minimum_size = Vector2(0, 32)
	compare_row.add_child(rev_a_spin)
	rev_a_spin.custom_minimum_size = Vector2(80, 32)
	var rev_b_spin := SpinBox.new()
	rev_b_spin.min_value = 0.0
	rev_b_spin.max_value = 100.0
	rev_b_spin.step = 1.0
	rev_b_spin.value = 1.0
	rev_b_spin.custom_minimum_size = Vector2(80, 32)
	compare_row.add_child(rev_b_spin)
	var compare_btn := _button("对比  Compare", Color("#15456d"), Color("#1d5c92"), C_TEXT, Color("#2e6d9f"))
	compare_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	compare_btn.pressed.connect(_on_compare_pressed)
	compare_row.add_child(compare_btn)
	compare_a_spin = rev_a_spin
	compare_b_spin = rev_b_spin


func _on_compare_pressed() -> void:
	if compare_a_spin == null or compare_b_spin == null:
		return
	var rev_a := int(compare_a_spin.value)
	var rev_b := int(compare_b_spin.value)
	if rev_a == rev_b:
		comparison_info.text = "Comparison: revisions are equal."
		return
	# Read history entries between the two revisions.
	var history_value: Variant = snapshot.get("history", {})
	var entries: Array = []
	if typeof(history_value) == TYPE_DICTIONARY:
		entries = (history_value as Dictionary).get("entries", [])
	var moved_ids := {}
	var added_ids := {}
	var removed_ids := {}
	var entry_count := 0
	for entry_value in entries:
		if typeof(entry_value) != TYPE_DICTIONARY:
			continue
		var entry: Dictionary = entry_value
		var rev := int(entry.get("revision", 0))
		if rev <= rev_a or rev > rev_b:
			continue
		entry_count += 1
		var moves_value: Variant = entry.get("moves", [])
		if typeof(moves_value) == TYPE_ARRAY:
			for move_value in moves_value:
				if typeof(move_value) == TYPE_DICTIONARY:
					moved_ids[str((move_value as Dictionary).get("object_id", ""))] = true
		var adds_value: Variant = entry.get("additions", [])
		if typeof(adds_value) == TYPE_ARRAY:
			for add_value in adds_value:
				if typeof(add_value) == TYPE_DICTIONARY:
					added_ids[str((add_value as Dictionary).get("id", ""))] = true
		var rems_value: Variant = entry.get("removals", [])
		if typeof(rems_value) == TYPE_ARRAY:
			for rem_value in rems_value:
				if typeof(rem_value) == TYPE_DICTIONARY:
					removed_ids[str((rem_value as Dictionary).get("object_id", ""))] = true
	var text := "Comparison: rev %d -> rev %d | %d journal entries\n" % [rev_a, rev_b, entry_count]
	text += "Moved: %d | Added: %d | Removed: %d\n" % [
		moved_ids.size(), added_ids.size(), removed_ids.size()]
	if moved_ids.is_empty() and added_ids.is_empty() and removed_ids.is_empty():
		text += "No structural changes between these revisions."
	comparison_info.text = text
	comparison_info.add_theme_color_override("font_color", C_ACCENT)


func _build_layout_plan_section(parent: VBoxContainer) -> void:
	parent.add_child(_section_header(_t("布局计划  (出生点 / 路线 / 掩体)", "LAYOUT PLAN  (spawns / routes / cover)"), C_ACCENT))
	var card := _panel(Color("#0b1622"), Color("#22364b"), 7, 9)
	card.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	parent.add_child(card)
	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation", 6)
	card.add_child(col)
	layout_plan_info = _wrap_label(_t("布局计划: 从入口物体生成出生点/路线/掩体计划。", "Layout plan: generate spawn/routes/cover plan from Entry objects."), 11, C_MUTED, true)
	col.add_child(layout_plan_info)
	var plan_row := HBoxContainer.new()
	plan_row.add_theme_constant_override("separation", 8)
	col.add_child(plan_row)
	var gen_btn := _button("生成计划  Generate", Color("#15456d"), Color("#1d5c92"), C_TEXT, Color("#2e6d9f"))
	gen_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	gen_btn.pressed.connect(_on_layout_plan_generate_pressed)
	plan_row.add_child(gen_btn)
	var apply_btn := _button("应用计划  Apply", Color("#1f6b45"), Color("#288c59"), Color.WHITE, Color("#3aa870"))
	apply_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	apply_btn.pressed.connect(_on_layout_plan_apply_pressed)
	plan_row.add_child(apply_btn)
	layout_plan_list = ItemList.new()
	layout_plan_list.custom_minimum_size = Vector2(0, 100)
	layout_plan_list.select_mode = ItemList.SELECT_SINGLE
	col.add_child(layout_plan_list)


func _on_layout_plan_generate_pressed() -> void:
	layout_plan_list.clear()
	var entries := []
	for item in objects:
		if str(item.get("kind", "")) == "Entry":
			entries.append(item)
	if entries.is_empty():
		layout_plan_info.text = "Layout plan: no Entry objects to plan spawns/routes."
		return
	# Plan spawn points at each Entry; cover = duplicate nearest Prop near each Entry.
	var count := 0
	for entry_value in entries:
		if typeof(entry_value) != TYPE_DICTIONARY:
			continue
		var entry: Dictionary = entry_value
		var pos: Dictionary = entry.get("position", {})
		var x := float(pos.get("x", 0.0))
		var y := float(pos.get("y", 0.0))
		var z := float(pos.get("z", 0.0))
		layout_plan_list.add_item("spawn at Entry (%.1f, %.1f, %.1f) | cover: duplicate nearest Prop" % [x, y, z])
		count += 1
	_layout_plan_entries = entries
	layout_plan_info.text = "Layout plan: %d spawn point(s) generated from Entry objects. Click Apply to duplicate Props as cover." % count
	layout_plan_info.add_theme_color_override("font_color", C_ACCENT)


func _on_layout_plan_apply_pressed() -> void:
	if _layout_plan_entries.is_empty():
		_set_status(_t("应用计划: 先生成计划。", "Apply plan: generate a plan first."), C_ORANGE)
		return
	var committed := 0
	for entry_value in _layout_plan_entries:
		if typeof(entry_value) != TYPE_DICTIONARY:
			continue
		var entry: Dictionary = entry_value
		var pos: Dictionary = entry.get("position", {})
		var ex := float(pos.get("x", 0.0))
		var ey := float(pos.get("y", 0.0))
		var ez := float(pos.get("z", 0.0))
		# Find nearest Prop to duplicate as cover.
		var nearest_id := ""
		var nearest_dist := 1e9
		for item in objects:
			if str(item.get("kind", "")) != "Prop":
				continue
			var base := _obj_base(item)
			var dx := float(base.x) - ex
			var dy := float(base.y) - ey
			var dz := float(base.z) - ez
			var dist := dx * dx + dy * dy + dz * dz
			if dist < nearest_dist:
				nearest_dist = dist
				nearest_id = str(item.get("id", ""))
		if nearest_id == "":
			continue
		var response := _run_backend([
			"duplicate", "--object-id", nearest_id,
			"--dx", "%.6f" % (ex - float(_obj_base(_find_object(nearest_id)).x)),
			"--dy", "%.6f" % (ey - float(_obj_base(_find_object(nearest_id)).y)),
			"--dz", "%.6f" % (ez - float(_obj_base(_find_object(nearest_id)).z)),
		])
		if response.get("ok", false) != true:
			_set_status(_t("计划应用停止: %s", "Plan apply stopped: %s") % _friendly_error(response), C_RED)
			return
		_after_backend_response(response, "duplicate")
		committed += 1
	_refresh_selection_panel()
	_set_status(_t("布局计划已应用: %d 个掩体物体放置在入口出生点附近 | 版本 %d。", "Layout plan applied: %d cover Prop(s) placed near Entry spawn points | revision %d.") % [committed, revision], C_GREEN)


func _build_performance_section(parent: VBoxContainer) -> void:
	parent.add_child(_section_header(_t("性能  (测试 / 指标)", "PERFORMANCE  (test / metrics)"), C_GREEN))
	var card := _panel(Color("#0b1622"), Color("#28443a"), 7, 9)
	card.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	parent.add_child(card)
	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation", 6)
	card.add_child(col)
	performance_info = _wrap_label(_t("性能: 加载指标...", "Performance: loading metrics..."), 11, C_MUTED, true)
	col.add_child(performance_info)
	var refresh_perf := _button("刷新  Refresh", Color("#172536"), Color("#223850"), C_TEXT, Color("#2f4862"))
	refresh_perf.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	refresh_perf.pressed.connect(_on_performance_refresh_pressed)
	col.add_child(refresh_perf)


func _on_performance_refresh_pressed() -> void:
	if performance_info == null:
		return
	var frame_time := 0.016
	var engine_frame := Engine.get_frames_per_second()
	if engine_frame > 0:
		frame_time = 1.0 / float(engine_frame)
	var mcp_time := 0.0
	# Measure a real MCP round-trip.
	var start_time := Time.get_ticks_msec()
	var response := _run_backend(["snapshot"])
	var end_time := Time.get_ticks_msec()
	if response.get("ok", false) == true:
		mcp_time = float(end_time - start_time)
	performance_info.text = "Performance:\nObjects: %d\nEngine FPS: %d | frame time: %.1f ms\nMCP round-trip: %d ms\nRevision: %d | content hash: %s" % [
		object_count, engine_frame, frame_time * 1000.0, mcp_time, revision, _short_hash()]
	performance_info.add_theme_color_override("font_color", C_GREEN if frame_time < 0.033 else C_ORANGE)

func _build_test_launcher_section(parent: VBoxContainer) -> void:
	parent.add_child(_section_header(_t("测试启动器  (隔离 Warband 流程)", "TEST LAUNCHER  (isolated Warband flow)"), C_ORANGE))
	var card := _panel(Color("#0b1622"), Color("#5a3a1a"), 7, 9)
	card.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	parent.add_child(card)
	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation", 6)
	card.add_child(col)
	test_launcher_status = _wrap_label(_t("从导出入口启动隔离的 Warband 测试流程。", "Launch the isolated Warband test flow from an export entry."), 11, C_MUTED, true)
	col.add_child(test_launcher_status)
	var launch_btn := _button("启动测试  Launch Test Flow", Color("#15456d"), Color("#1d5c92"), C_TEXT, Color("#2e6d9f"))
	launch_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	launch_btn.pressed.connect(_on_test_launch_pressed)
	col.add_child(launch_btn)
	var log_btn := _button("查看日志  View Log", Color("#3a2a12"), Color("#5a4322"), C_TEXT, Color("#6d5326"))
	log_btn.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	log_btn.pressed.connect(_on_test_log_pressed)
	col.add_child(log_btn)


func _on_test_launch_pressed() -> void:
	_set_status(_t("正在启动隔离的 Warband 测试流程...", "Launching isolated Warband test flow..."), C_MUTED)
	var repo: String = get_script().resource_path.get_base_dir().get_base_dir().get_base_dir()
	var script: String = repo + "/tools/compatibility/test_staged_battle.py"
	if not FileAccess.file_exists(script):
		script = repo + "/tests/Mcp/run.sh"
	test_launcher_status.text = "Test flow script: %s\nRun it in a terminal to launch the isolated Warband test.\nG2 verification only; G3-G5 NOT VERIFIED." % script
	test_launcher_status.add_theme_color_override("font_color", C_MUTED)
	_set_status(_t("测试流程脚本就绪 | 仅 G2 验证;G3-G5 未验证。", "Test flow script ready | G2 verification only; G3-G5 NOT VERIFIED."), C_MUTED)


func _on_test_log_pressed() -> void:
	var repo: String = get_script().resource_path.get_base_dir().get_base_dir().get_base_dir()
	var log_files := [
		repo + "/docs/evidence/g2-staged-battle-load.json",
		repo + "/docs/evidence/g3-battle-and-both-teams.json",
	]
	var content := ""
	for path in log_files:
		if FileAccess.file_exists(path):
			content += FileAccess.get_file_as_string(path).substr(0, 300) + "\n---\n"
	if content == "":
		test_launcher_status.text = "No test logs found yet. Run the test flow first."
		return
	test_launcher_status.text = "Test logs:\n" + content
	test_launcher_status.add_theme_color_override("font_color", C_ACCENT)


func _refresh_recent() -> void:
	if recent_list == null:
		return
	recent_list.clear()
	var response := _run_backend(["recent"])
	if response.get("ok", false) != true:
		return
	var recent_value: Variant = response.get("recent", [])
	if typeof(recent_value) != TYPE_ARRAY:
		return
	for entry_value in recent_value:
		if typeof(entry_value) != TYPE_DICTIONARY:
			continue
		var entry: Dictionary = entry_value
		var path := str(entry.get("path", ""))
		var name := str(entry.get("name", ""))
		if path == "":
			continue
		var label := "%s  |  %s" % [name, path.get_file()]
		var index := recent_list.add_item(label)
		recent_list.set_item_metadata(index, path)


func _on_recent_selected(index: int) -> void:
	if recent_list == null:
		return
	var path := str(recent_list.get_item_metadata(index))
	if path == "" or path == project_path:
		return
	_set_status(_t("正在加载最近项目 %s...", "Loading recent project %s...") % path.get_file(), C_MUTED)
	var saved_project := project_path
	var saved_source := source_path
	project_path = path
	source_path = ""
	var response := _run_backend(["snapshot"])
	project_path = saved_project
	source_path = saved_source
	if response.get("ok", false) != true:
		var snap_value: Dictionary = response.get("snapshot", {}) if typeof(response.get("snapshot", {})) == TYPE_DICTIONARY else {}
		if not snap_value.is_empty():
			_switch_prototype(snap_value, path)
			_set_status(_t("已加载最近项目 %s | 版本 %d。", "Loaded recent project %s | revision %d.") % [path.get_file(), snap_value.get("revision", -1)], C_GREEN)
			return
		_set_status(_friendly_error(response), C_RED)
		return
	var snapshot: Dictionary = response.get("snapshot", {}) if typeof(response.get("snapshot", {})) == TYPE_DICTIONARY else {}
	if snapshot.is_empty():
		_set_status(_t("最近项目未返回快照。", "Recent project returned no snapshot."), C_RED)
		return
	_switch_prototype(snapshot, path)
	_set_status(_t("继续原型 %s | 版本 %d。", "Continuing prototype %s | revision %d.") % [
		path.get_file(), snapshot.get("revision", -1)], C_GREEN)


# ---------------------------------------------------------------------------
# Snapshot ingestion

func _load_snapshot_file() -> bool:
	if snapshot_path == "":
		return false
	var text := FileAccess.get_file_as_string(snapshot_path)
	if text.strip_edges() == "":
		return false
	var parsed: Variant = JSON.parse_string(text)
	if typeof(parsed) != TYPE_DICTIONARY:
		return false
	var data: Dictionary = parsed
	if data.get("ok", true) == false:
		return false
	if data.has("snapshot") and typeof(data["snapshot"]) == TYPE_DICTIONARY:
		data = data["snapshot"]
	if not data.has("objects") or not data.has("revision"):
		return false
	snapshot = data
	if project_path == "":
		project_path = str(data.get("project", ""))
	return true


func _find_object(object_id: String) -> Dictionary:
	for item in objects:
		if str(item.get("id", "")) == object_id:
			return item
	return {}


func _apply_snapshot(snap: Dictionary, reset_view: bool) -> void:
	snapshot = snap
	selected_objects.clear()
	objects = snap.get("objects", [])
	revision = int(snap.get("revision", 0))
	content_hash = str(snap.get("content_hash", ""))
	object_count = int(snap.get("object_count", objects.size()))
	kind_counts = snap.get("kind_counts", {})
	validation = snap.get("validation", {})
	ai_mesh_summary = snap.get("ai_mesh", {}) if typeof(snap.get("ai_mesh", {})) == TYPE_DICTIONARY else {}
	var source: Variant = snap.get("source", {})
	if typeof(source) == TYPE_DICTIONARY:
		var source_dict: Dictionary = source
		source_name = str(source_dict.get("name", ""))
		source_sha = str(source_dict.get("sha256", ""))

	if selected_id != "":
		selected_object = _find_object(selected_id)
		if selected_object.is_empty():
			selected_id = ""
	else:
		selected_object = {}

	_apply_terrain(snap)
	_refresh_terrain()
	_apply_resources(snap)
	_refresh_static_geometry()
	_rebuild_objects()
	_apply_layer_visibility()
	_refresh_overlay_info()
	_update_highlight()
	if drag_ghost != null and not dragging:
		drag_ghost.visible = false
	if drag_arrow != null and not dragging:
		drag_arrow.visible = false
	for node in batch_ghosts:
		if node != null:
			node.visible = false
	for node in ai_ghosts:
		if node != null:
			node.visible = false
	if marquee_rect != null:
		marquee_rect.visible = false
	if pending_drag_label != null and not dragging:
		pending_drag_label.text = "no pending drag"
	_refresh_project_info()
	_refresh_selection_panel()
	if search_input != null:
		_apply_search_filters(false)
	_refresh_export_label()

	if reset_view:
		orbit_yaw = 0.72
		orbit_pitch = 0.62
		orbit_center = overview_center
		orbit_distance = _fit_distance(orbit_center, orbit_yaw, orbit_pitch)
		_update_camera()

	var terrain_note := terrain_status
	if terrain_available:
		terrain_note = "terrain %dx%d (%d vertices, %d pages)" % [
			terrain_width, terrain_height, terrain_vertex_count, _terrain_page_count()]
	else:
		terrain_note = _t("地形 %s: %s", "terrain %s: %s") % [terrain_status, terrain_diagnostic]
	var resource_note := _t("BRF 未解析 (module_status=%s)", "BRF unresolved (module_status=%s)") % resource_module_status
	if resource_module_status == "available":
		resource_note = _t("BRF %d 已解析 / %d 占位符 (%d 纹理加载失败)", "BRF %d resolved / %d placeholders (%d texture load failures)") % [
			resource_resolved_count, resource_placeholder_count, texture_load_failures]
	_set_status(
		_t("就绪 | 通过 MCP 在 %d 个有界页面中加载 %d 个物体 | %s | %s。", "Ready | loaded %d objects via MCP in %d bounded pages | %s | %s.") % [
			object_count, _page_count(), terrain_note, resource_note],
		C_GREEN if terrain_available and resource_module_status == "available" and texture_load_failures == 0 and resource_unresolved_count == 0 else C_ORANGE)


func _page_count() -> int:
	var paging: Variant = snapshot.get("pagination", {})
	if typeof(paging) == TYPE_DICTIONARY:
		var pages: Variant = paging.get("pages", [])
		if typeof(pages) == TYPE_ARRAY:
			return pages.size()
	return 0


func _refresh_project_info() -> void:
	if prototype_info != null:
		var prototype: Dictionary = snapshot.get("prototype", {})
		var brief := str(prototype.get("brief", ""))
		prototype_info.text = _t("当前原型：%s\n目标：%s", "Current prototype: %s\nBrief: %s") % [project_path, brief if brief != "" else _t("尚未记录目标", "No brief recorded")]
		prototype_info.text += _t("\n交给 agent：%s\n连接配置：%s", "\nAgent brief: %s\nConnection config: %s") % [project_path.path_join("AGENT_BRIEF.md"), project_path.path_join("agent.mcp.json")]
		var parent := str(prototype.get("parent_project", ""))
		if parent != "":
			prototype_info.text += _t("\n分支来源：%s", "\nBranched from: %s") % parent
	var props := int(kind_counts.get("Prop", 0))
	var plants := int(kind_counts.get("Plant", 0))
	var entries := int(kind_counts.get("Entry", 0))
	source_label.text = source_name if source_name != "" else "unknown"
	objects_label.text = "%d  (Prop %d / Plant %d / Entry %d)" % [object_count, props, plants, entries]
	revision_label.text = "%d  |  stable IDs: %d" % [revision, objects.size()]
	hash_label.text = _short_hash()
	hash_label.tooltip_text = content_hash
	var can_export := bool(validation.get("can_export", false))
	var stale := bool(validation.get("ai_mesh_stale", false))
	var unknown := bool(validation.get("unknown_bytes_at_risk", false))
	validation_label.text = "can_export=%s | ai_mesh_stale=%s" % [_bool_text(can_export), _bool_text(stale)]
	validation_label.tooltip_text = "unknown_bytes_at_risk=%s" % _bool_text(unknown)
	var color := C_GREEN
	if not can_export:
		color = C_RED
	elif stale:
		color = C_ORANGE
	validation_label.add_theme_color_override("font_color", color)

	_refresh_resource_label()
	_refresh_preflight()
	_refresh_change_list()
	_refresh_history()
	rev_chip.text = "REV %d" % revision
	objects_chip.text = "%d OBJECTS" % object_count
	ai_chip.text = "AI STALE" if stale else "AI FRESH"
	ai_chip.add_theme_color_override("font_color", C_ORANGE if stale else C_GREEN)


func _on_search_text_changed(_text: String) -> void:
	_apply_search_filters(true)


func _on_search_filter_changed(_index: int) -> void:
	_apply_search_filters(true)


func _on_region_filter_toggled(_pressed: bool) -> void:
	_apply_search_filters(true)


func _on_search_region_changed(_value: float) -> void:
	if search_input != null:
		_apply_search_filters(true)


func _on_search_prev_pressed() -> void:
	if search_page > 0:
		search_page -= 1
		_refresh_search_page()


func _on_search_next_pressed() -> void:
	var total_pages := maxi(1, int(ceil(search_filtered_ids.size() / float(SEARCH_PAGE_SIZE))))
	if search_page + 1 < total_pages:
		search_page += 1
		_refresh_search_page()


func _on_search_result_selected(index: int) -> void:
	if index < 0 or index >= search_page_ids.size():
		return
	var object_id := str(search_page_ids[index])
	if Input.is_key_pressed(KEY_SHIFT):
		_toggle_multi_select(object_id)
		_sync_search_selection()
		return
	_select_object(object_id)
	_focus_selected()


func _search_item_matches(item: Dictionary) -> bool:
	var query := search_input.text.strip_edges().to_lower()
	if query != "":
		var object_name := str(item.get("name", "")).to_lower()
		var object_id := str(item.get("id", "")).to_lower()
		var kind_text := str(item.get("kind", "")).to_lower()
		if not (object_name.contains(query) or object_id.contains(query) or kind_text.contains(query)):
			return false
	var selected_kind := kind_filter.get_item_text(kind_filter.selected)
	# "All kinds" is bilingual; treat any "all" variant as no kind filter.
	var is_all := selected_kind == _t("全部类型", "All kinds")
	if not is_all and str(item.get("kind", "")) != selected_kind:
		return false
	var status_index := status_filter.selected
	if status_index == 1 and str(item.get("kind", "")) != "Entry":
		return false
	if status_index == 2 and str(item.get("kind", "")) != "Passage":
		return false
	if status_index == 3 and int(item.get("entry_no", 0)) <= 0:
		return false
	if status_index == 4 and int(item.get("entry_no", 0)) != 0:
		return false
	if status_index == 5 and int(item.get("menu_entry_no", 0)) <= 0:
		return false
	if region_filter_check.button_pressed:
		var position: Dictionary = item.get("position", {})
		var axes := ["x", "y", "z"]
		for axis_index in range(3):
			var value := float(position.get(axes[axis_index], 0.0))
			var lower: float = region_min_spins[axis_index].value
			var upper: float = region_max_spins[axis_index].value
			if lower > upper or value < lower or value > upper:
				return false
	return true


func _apply_search_filters(reset_page: bool = true) -> void:
	if search_input == null:
		return
	search_filtered_ids = []
	for item in objects:
		if typeof(item) == TYPE_DICTIONARY and _search_item_matches(item):
			search_filtered_ids.append(str(item.get("id", "")))
	if reset_page:
		search_page = 0
	var total_pages := maxi(1, int(ceil(search_filtered_ids.size() / float(SEARCH_PAGE_SIZE))))
	search_page = clampi(search_page, 0, total_pages - 1)
	_refresh_search_page()
	_sync_search_selection()


func _refresh_search_page() -> void:
	if search_list == null:
		return
	search_list.clear()
	search_page_ids = []
	var start := search_page * SEARCH_PAGE_SIZE
	var finish := mini(start + SEARCH_PAGE_SIZE, search_filtered_ids.size())
	for index in range(start, finish):
		var object_id := str(search_filtered_ids[index])
		var item := _find_object(object_id)
		var object_name := str(item.get("name", "")) if not item.is_empty() else ""
		if object_name == "":
			object_name = "(unnamed)"
		search_list.add_item("%s  |  %s  |  %s" % [
			object_name, str(item.get("kind", "?")), object_id.substr(0, 8)])
		search_page_ids.append(object_id)
	search_summary_label.text = "%d matching stable IDs | showing %d | paging %d per page" % [
		search_filtered_ids.size(), search_page_ids.size(), SEARCH_PAGE_SIZE]
	if search_filtered_ids.is_empty():
		search_summary_label.text = "0 matching stable IDs | empty result"
	var total_pages := maxi(1, int(ceil(search_filtered_ids.size() / float(SEARCH_PAGE_SIZE))))
	search_page_label.text = "Page %d/%d | %d matches" % [
		search_page + 1, total_pages, search_filtered_ids.size()]
	search_prev_button.disabled = search_page <= 0
	search_next_button.disabled = search_page + 1 >= total_pages


func _sync_search_selection() -> void:
	if search_list == null or search_input == null:
		return
	if selected_id == "" or not search_filtered_ids.has(selected_id):
		search_list.deselect_all()
		return
	var all_index := search_filtered_ids.find(selected_id)
	var target_page := int(all_index / SEARCH_PAGE_SIZE)
	if target_page != search_page:
		search_page = target_page
		_refresh_search_page()
	var page_index := search_page_ids.find(selected_id)
	if page_index >= 0:
		search_list.select(page_index)
	else:
		search_list.deselect_all()


func _refresh_selection_panel() -> void:
	if batch_status_label != null:
		batch_status_label.text = "Multi-select: Shift+click or Shift+drag marquee on Props. Selected: %d." % selected_objects.size()
	if selected_object.is_empty():
		sel_title.text = "No object selected"
		sel_title.add_theme_color_override("font_color", C_MUTED)
		sel_id_label.text = "Left-click a marker in the 3D view."
		sel_id_label.add_theme_color_override("font_color", C_MUTED)
		sel_resource_label.text = "Resource: --"
		sel_resource_label.add_theme_color_override("font_color", C_MUTED)
		sel_x_value.text = "--"
		sel_y_value.text = "--"
		sel_z_value.text = "--"
		sel_name_value.text = "--"
		sel_entry_no_value.text = "--"
		sel_menu_entry_no_value.text = "--"
		sel_rotation_value.text = "--"
		sel_scale_value.text = "--"
		return
	var object_id := str(selected_object.get("id", ""))
	var kind := str(selected_object.get("kind", ""))
	var position: Dictionary = selected_object.get("position", {})
	sel_title.text = "Kind: %s  |  Short ID: %s" % [kind, object_id.substr(0, 8)]
	sel_title.add_theme_color_override("font_color", _kind_color(kind))
	sel_id_label.text = "Full ID: %s" % object_id
	sel_id_label.add_theme_color_override("font_color", C_MUTED)
	var res: Variant = selected_object.get("resource", {})
	if typeof(res) == TYPE_DICTIONARY and str((res as Dictionary).get("status", "")) == "resolved":
		sel_resource_label.text = "BRF group: %s (%d submeshes)" % [
			str((res as Dictionary).get("mesh_group", "")),
			int((res as Dictionary).get("submesh_count", 0))]
		sel_resource_label.add_theme_color_override("font_color", C_GREEN)
	else:
		var code := "unresolved"
		var message := "No BRF mesh resolved."
		if typeof(res) == TYPE_DICTIONARY:
			code = str((res as Dictionary).get("diagnostic_code", "unresolved"))
			message = str((res as Dictionary).get("diagnostic", "No BRF mesh resolved."))
		sel_resource_label.text = "PLACEHOLDER [%s]: %s" % [code, message]
		sel_resource_label.add_theme_color_override("font_color", C_ORANGE)
	sel_x_value.text = "%.4f" % float(position.get("x", 0.0))
	sel_y_value.text = "%.4f" % float(position.get("y", 0.0))
	sel_z_value.text = "%.4f" % float(position.get("z", 0.0))
	sel_name_value.text = str(selected_object.get("name", "")) if str(selected_object.get("name", "")) != "" else "(unnamed)"
	sel_entry_no_value.text = "%d" % int(selected_object.get("entry_no", 0))
	sel_menu_entry_no_value.text = "%d" % int(selected_object.get("menu_entry_no", 0))
	var rotation_value: Variant = selected_object.get("rotation", [])
	if typeof(rotation_value) == TYPE_ARRAY and (rotation_value as Array).size() == 9:
		var rot: Array = rotation_value
		sel_rotation_value.text = "%.3f %.3f %.3f | %.3f %.3f %.3f | %.3f %.3f %.3f" % [
			float(rot[0]), float(rot[1]), float(rot[2]), float(rot[3]), float(rot[4]), float(rot[5]),
			float(rot[6]), float(rot[7]), float(rot[8])]
	else:
		sel_rotation_value.text = "identity"
	var scale_value: Variant = selected_object.get("scale", [])
	if typeof(scale_value) == TYPE_ARRAY and (scale_value as Array).size() == 3:
		var sc: Array = scale_value
		sel_scale_value.text = "%.3f, %.3f, %.3f" % [float(sc[0]), float(sc[1]), float(sc[2])]
	else:
		sel_scale_value.text = "1.0, 1.0, 1.0"


func _refresh_export_label() -> void:
	if last_export.is_empty():
		export_label.text = "No staged export yet. Export validates and stages only inside the private project directory."
		export_label.add_theme_color_override("font_color", C_MUTED)
		return
	var export_rev := int(last_export.get("revision", -1))
	var staged_path := str(last_export.get("staged_path", ""))
	var validated := bool(last_export.get("validated", false))
	if export_rev == revision:
		export_label.text = "STAGED SCO (revision %d, validated=%s):\n%s\nG1 PASS (fixed Native sample) | G2-G5 NOT VERIFIED" % [
			export_rev, _bool_text(validated), staged_path]
		export_label.add_theme_color_override("font_color", C_GREEN)
	else:
		export_label.text = "STAGED SCO (revision %d) is STALE for current revision %d:\n%s\nValidated=%s for revision %d | G1 PASS (fixed Native sample) | G2-G5 NOT VERIFIED" % [
			export_rev, revision, staged_path, _bool_text(validated), export_rev]
		export_label.add_theme_color_override("font_color", C_ORANGE)


func _on_export_center_refresh_pressed() -> void:
	_set_status(_t("导出中心: 列出暂存运行...", "Export center: listing staged runs..."), C_MUTED)
	var response := _run_backend(["list-runs"])
	if response.get("ok", false) != true:
		_set_status(_friendly_error(response), C_RED)
		return
	_staged_runs = response.get("runs", []) if typeof(response.get("runs", [])) == TYPE_ARRAY else []
	_refresh_export_center()


func _refresh_export_center() -> void:
	if export_center_list == null or export_center_summary == null:
		return
	export_center_list.clear()
	if _staged_runs.is_empty():
		export_center_summary.text = "Export center: no staged runs yet. Export creates a private staged run."
		export_center_summary.add_theme_color_override("font_color", C_MUTED)
		return
	for run_value in _staged_runs:
		if typeof(run_value) != TYPE_DICTIONARY:
			continue
		var run: Dictionary = run_value
		var run_id := str(run.get("run_id", ""))
		var rev := int(run.get("revision", -1))
		var validated := bool((run.get("validation", {}) as Dictionary).get("can_export", false))
		var label := "rev %d  |  %s  |  %s" % [
			rev, run.get("artifact", ""), run_id.substr(0, 8)]
		var index := export_center_list.add_item(label)
		export_center_list.set_item_metadata(index, run_id)
	export_center_summary.text = "Export center: %d staged run(s) | click to focus | Revalidate checks on-disk bytes" % _staged_runs.size()
	export_center_summary.add_theme_color_override("font_color", C_GREEN)


func _on_export_center_selected(index: int) -> void:
	if export_center_list == null:
		return
	var run_id := str(export_center_list.get_item_metadata(index))
	for run_value in _staged_runs:
		if typeof(run_value) == TYPE_DICTIONARY and str((run_value as Dictionary).get("run_id", "")) == run_id:
			var staged_path := str((run_value as Dictionary).get("staged_path", ""))
			_set_status(_t("暂存运行 %s | 版本 %s | 暂存路径:\n%s\nG1 通过 (固定 Native 样本) | G2-G5 未验证", "Staged run %s | revision %s | staged path:\n%s\nG1 PASS (fixed Native sample) | G2-G5 NOT VERIFIED") % [
				run_id, (run_value as Dictionary).get("revision", "?"), staged_path], C_MUTED)
			return


func _on_export_center_revalidate_pressed() -> void:
	if export_center_list == null:
		return
	var selected := export_center_list.get_selected_items()
	if selected.is_empty():
		_set_status(_t("选择一个暂存运行来重新验证。", "Select a staged run to revalidate."), C_ORANGE)
		return
	var run_id := str(export_center_list.get_item_metadata(selected[0]))
	_set_status(_t("正在通过 MCP 重新验证暂存运行 %s...", "Revalidating staged run %s via MCP...") % run_id, C_MUTED)
	var response := _run_backend(["revalidate-run", "--run-id", run_id])
	if response.get("ok", false) != true:
		_set_status(_friendly_error(response), C_RED)
		return
	var matches := bool(response.get("matches", false))
	_set_status(
		"Revalidate run %s: matches=%s | on-disk sha %s..." % [
			run_id, _bool_text(matches), str(response.get("on_disk_sha256", "")).substr(0, 12)],
		C_GREEN if matches else C_RED)


func _set_status(text: String, color: Color) -> void:
	status_label.text = text
	status_label.add_theme_color_override("font_color", color)


# ---------------------------------------------------------------------------
# 3D projection

func _build_world_scene() -> void:
	world_root = Node3D.new()
	subviewport.add_child(world_root)

	var environment := Environment.new()
	environment.background_mode = Environment.BG_COLOR
	environment.background_color = Color("#081019")
	environment.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	environment.ambient_light_color = Color("#9db4cc")
	environment.ambient_light_energy = 0.72
	environment.tonemap_mode = Environment.TONE_MAPPER_FILMIC
	environment.tonemap_exposure = 1.05
	var world_environment := WorldEnvironment.new()
	world_environment.environment = environment
	world_root.add_child(world_environment)

	var key_light := DirectionalLight3D.new()
	key_light.rotation_degrees = Vector3(-50, -35, 0)
	key_light.light_color = Color("#fff2df")
	key_light.light_energy = 1.15
	key_light.shadow_enabled = false
	world_root.add_child(key_light)

	var fill_light := DirectionalLight3D.new()
	fill_light.rotation_degrees = Vector3(-25, 140, 0)
	fill_light.light_color = Color("#7fb5ff")
	fill_light.light_energy = 0.35
	fill_light.shadow_enabled = false
	world_root.add_child(fill_light)

	camera = Camera3D.new()
	camera.fov = 42.0
	camera.near = 0.1
	camera.far = 500.0
	camera.current = true
	world_root.add_child(camera)

	_setup_object_resources()
	_build_ground_and_grid()
	_build_selection_ring()

	terrain_root = Node3D.new()
	world_root.add_child(terrain_root)

	object_root = Node3D.new()
	world_root.add_child(object_root)

	entry_points_root = Node3D.new()
	world_root.add_child(entry_points_root)

	passages_root = Node3D.new()
	world_root.add_child(passages_root)

	ai_mesh_root = Node3D.new()
	ai_mesh_root.visible = false
	world_root.add_child(ai_mesh_root)

	axes_root = Node3D.new()
	world_root.add_child(axes_root)

	drag_root = Node3D.new()
	world_root.add_child(drag_root)
	# Batch transform preview ghosts (one per selected Prop, shown during batch preview).
	for _i in range(32):
		var ghost := MeshInstance3D.new()
		var ghost_mesh := BoxMesh.new()
		ghost_mesh.size = Vector3(0.7, 1.1, 0.7)
		ghost.mesh = ghost_mesh
		ghost.material_override = _unshaded_material(Color(0.95, 0.55, 0.25, 0.30))
		ghost.visible = false
		drag_root.add_child(ghost)
		batch_ghosts.append(ghost)
	# AI diff ghosts (shown during AI plan preview, before approve).
	for _j in range(32):
		var ai_ghost := MeshInstance3D.new()
		var ai_ghost_mesh := BoxMesh.new()
		ai_ghost_mesh.size = Vector3(0.7, 1.1, 0.7)
		ai_ghost.mesh = ai_ghost_mesh
		ai_ghost.material_override = _unshaded_material(Color(0.4, 0.8, 0.4, 0.30))
		ai_ghost.visible = false
		drag_root.add_child(ai_ghost)
		ai_ghosts.append(ai_ghost)
	drag_ghost = MeshInstance3D.new()
	var ghost_box := BoxMesh.new()
	ghost_box.size = Vector3(0.7, 1.1, 0.7)
	drag_ghost.mesh = ghost_box
	drag_ghost.material_override = _unshaded_material(Color(0.95, 0.85, 0.3, 0.28))
	drag_ghost.visible = false
	drag_root.add_child(drag_ghost)
	drag_arrow = MeshInstance3D.new()
	var arrow_mesh := CylinderMesh.new()
	arrow_mesh.top_radius = 0.07
	arrow_mesh.bottom_radius = 0.07
	arrow_mesh.height = 1.0
	drag_arrow.mesh = arrow_mesh
	drag_arrow.material_override = _unshaded_material(Color("#ffd24d"))
	drag_arrow.visible = false
	drag_root.add_child(drag_arrow)

	camera.position = overview_center + Vector3(12, 14, 12)
	camera.look_at(overview_center, Vector3.UP)

	# Marquee selection rectangle (2D overlay inside the subviewport).
	marquee_rect = Control.new()
	marquee_rect.mouse_filter = Control.MOUSE_FILTER_IGNORE
	var marquee_style := StyleBoxFlat.new()
	marquee_style.bg_color = Color(0.30, 0.64, 1.0, 0.12)
	marquee_style.border_color = Color(0.55, 0.82, 1.0, 0.9)
	marquee_style.set_border_width_all(1)
	marquee_rect.add_theme_stylebox_override("panel", marquee_style)
	marquee_rect.visible = false
	subviewport.add_child(marquee_rect)


func _setup_object_resources() -> void:
	var prop_mesh := BoxMesh.new()
	prop_mesh.size = PROP_BOX
	var plant_mesh := BoxMesh.new()
	plant_mesh.size = PLANT_BOX
	var entry_mesh := CylinderMesh.new()
	entry_mesh.top_radius = 0.13
	entry_mesh.bottom_radius = 0.23
	entry_mesh.height = ENTRY_HEIGHT
	entry_mesh.radial_segments = 8
	entry_mesh.rings = 1
	var passage_mesh := CylinderMesh.new()
	passage_mesh.top_radius = 0.08
	passage_mesh.bottom_radius = 0.20
	passage_mesh.height = 1.2
	passage_mesh.radial_segments = 6
	passage_mesh.rings = 1
	kind_meshes = {"Prop": prop_mesh, "Plant": plant_mesh, "Entry": entry_mesh, "Passage": passage_mesh}
	kind_materials = {
		"Prop": _kind_material(PROP_COLOR, 0.24),
		"Plant": _kind_material(PLANT_COLOR, 0.18),
		"Entry": _kind_material(ENTRY_COLOR, 0.95),
		"Passage": _kind_material(Color("#e8c44a"), 0.80),
	}

	placeholder_material = _kind_material(PLACEHOLDER_COLOR, 0.6)

	highlight_material = StandardMaterial3D.new()
	highlight_material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	highlight_material.albedo_color = Color("#ffe66d")
	highlight_material.emission_enabled = true
	highlight_material.emission = Color("#ffcc33")
	highlight_material.emission_energy_multiplier = 1.5


func _kind_material(color: Color, glow: float) -> StandardMaterial3D:
	var mat := StandardMaterial3D.new()
	mat.albedo_color = color
	mat.roughness = 0.55
	mat.metallic = 0.0
	mat.emission_enabled = true
	mat.emission = color.lightened(0.1)
	mat.emission_energy_multiplier = glow
	return mat


func _unshaded_material(color: Color) -> StandardMaterial3D:
	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.albedo_color = color
	return mat


func _build_ground_and_grid() -> void:
	ground_node = MeshInstance3D.new()
	var plane := PlaneMesh.new()
	plane.size = Vector2(100, 100)
	ground_node.mesh = plane
	ground_node.material_override = _unshaded_material(Color("#111e2b"))
	world_root.add_child(ground_node)

	grid_node = MeshInstance3D.new()
	var grid_mat := StandardMaterial3D.new()
	grid_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	grid_mat.vertex_color_use_as_albedo = true
	grid_mat.albedo_color = Color.WHITE
	grid_node.material_override = grid_mat
	world_root.add_child(grid_node)


func _build_selection_ring() -> void:
	selection_ring = MeshInstance3D.new()
	var torus := TorusMesh.new()
	torus.inner_radius = 0.55
	torus.outer_radius = 0.69
	torus.rings = 40
	torus.ring_segments = 8
	selection_ring.mesh = torus
	selection_ring.material_override = _unshaded_material(Color("#ffe66d"))
	selection_ring.visible = false
	world_root.add_child(selection_ring)


func _obj_base(data: Dictionary) -> Vector3:
	var pos: Dictionary = data.get("position", {})
	return CoordinateMapping.object_position_to_godot(pos)


func _marker_height(kind: String) -> float:
	match kind:
		"Prop":
			return PROP_BOX.y
		"Plant":
			return PLANT_BOX.y
		"Entry":
			return ENTRY_HEIGHT
	return 0.5


func _marker_center(data: Dictionary) -> Vector3:
	var kind := str(data.get("kind", ""))
	return _obj_base(data) + Vector3(0.0, _marker_height(kind) * 0.5, 0.0)



func _apply_resources(snap: Dictionary) -> void:
	var models_value: Variant = snap.get("models", {})
	models = models_value if typeof(models_value) == TYPE_DICTIONARY else {}
	var info_value: Variant = snap.get("resources", {})
	if typeof(info_value) == TYPE_DICTIONARY:
		var info: Dictionary = info_value
		resource_module_status = str(info.get("module_status", "unknown"))
		var code_value: Variant = info.get("module_diagnostic_code", null)
		resource_module_diagnostic_code = str(code_value) if code_value != null else ""
		var diag_value: Variant = info.get("module_diagnostic", null)
		resource_module_diagnostic = str(diag_value) if diag_value != null else ""
		resource_module_files_scanned = int(info.get("module_files_scanned", 0))
		resource_module_files_skipped = int(info.get("module_files_skipped", 0))
		resource_mesh_group_count = int(info.get("mesh_group_count", 0))
		resource_material_count = int(info.get("material_count", 0))
	else:
		resource_module_status = "unavailable"
		resource_module_diagnostic_code = "module_unavailable"
		resource_module_diagnostic = "Snapshot has no bounded resource metadata."
		resource_module_files_scanned = 0
		resource_module_files_skipped = 0
		resource_mesh_group_count = 0
		resource_material_count = 0
	_rebuild_model_cache()


func _refresh_resource_label() -> void:
	if resource_label == null:
		return
	if resource_module_status == "available":
		resource_label.text = "%d resolved / %d placeholders | %d group meshes | %d triangles | %d textures" % [
			resource_resolved_count, resource_placeholder_count,
			model_group_meshes.size(), model_triangle_count, model_texture_count]
		resource_label.add_theme_color_override("font_color",
			C_GREEN if resource_unresolved_count == 0 and texture_load_failures == 0 else C_ORANGE)
	else:
		var diag := resource_module_diagnostic if resource_module_diagnostic != "" else "resource lookup unavailable"
		resource_label.text = "%s: %s" % [resource_module_status, diag]
		resource_label.add_theme_color_override("font_color", C_RED)


func _refresh_preflight() -> void:
	if preflight_findings == null or preflight_summary == null:
		return
	preflight_findings.clear()
	var can_export := bool(validation.get("can_export", false))
	var stale := bool(validation.get("ai_mesh_stale", false))
	var unknown := bool(validation.get("unknown_bytes_at_risk", false))
	var findings: Array = []
	if not can_export:
		findings.append({"text": "Export blocked: unknown bytes at risk (can_export=false)", "code": "export_blocked"})
	if stale:
		findings.append({"text": "AI mesh is stale; re-export will refresh it", "code": "ai_mesh_stale"})
	if unknown:
		findings.append({"text": "Unknown bytes at risk; export validation is advisory", "code": "unknown_bytes"})
	if not terrain_available:
		findings.append({"text": "Terrain %s: %s (no heightfield rendered)" % [terrain_status, terrain_diagnostic], "code": "terrain:%s" % terrain_status})
	for code_value in resource_diagnostics.keys():
		var count := int(resource_diagnostics[code_value])
		if count > 0:
			findings.append({"text": "%d unresolved BRF resource(s) [%s]" % [count, str(code_value)], "code": str(code_value)})
	for item in findings:
		var index := preflight_findings.add_item(str(item["text"]))
		preflight_findings.set_item_metadata(index, str(item["code"]))
	if findings.is_empty():
		preflight_summary.text = "Preflight clean: can_export=true, AI mesh fresh, no unknown-byte risk, terrain available."
		preflight_summary.add_theme_color_override("font_color", C_GREEN)
	else:
		preflight_summary.text = "Preflight: %d finding(s) | export eligible=%s | click a finding to focus the responsible object/overlay." % [
			findings.size(), _bool_text(can_export)]
		preflight_summary.add_theme_color_override("font_color", C_ORANGE if can_export else C_RED)


func _rebuild_model_cache() -> void:
	model_group_meshes.clear()
	model_submesh_count = 0
	model_triangle_count = 0
	model_texture_count = 0
	texture_applied_surface_count = 0
	texture_load_failures = 0
	var seen_textures := {}
	for group_key in models.keys():
		var group_value: Variant = models[group_key]
		if typeof(group_value) != TYPE_DICTIONARY:
			continue
		var group_data: Dictionary = group_value
		var submeshes_value: Variant = group_data.get("submeshes", [])
		if typeof(submeshes_value) != TYPE_ARRAY:
			continue
		var array_mesh := ArrayMesh.new()
		var surface_index := 0
		for sub_value in submeshes_value:
			if typeof(sub_value) != TYPE_DICTIONARY:
				continue
			var sub: Dictionary = sub_value
			var arrays := _submesh_arrays(sub)
			if arrays.is_empty():
				continue
			var texture_value: Variant = sub.get("texture", null)
			if typeof(texture_value) == TYPE_DICTIONARY and str((texture_value as Dictionary).get("status", "")) == "resolved":
				seen_textures[str((texture_value as Dictionary).get("png_path", ""))] = true
			array_mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
			var material := _material_for_submesh(sub)
			if material != null:
				array_mesh.surface_set_material(surface_index, material)
				if material.albedo_texture != null:
					texture_applied_surface_count += 1
			surface_index += 1
			model_submesh_count += 1
			model_triangle_count += int(sub.get("triangle_count", 0))
		if surface_index > 0:
			model_group_meshes[str(group_key)] = array_mesh
	model_texture_count = seen_textures.size()


func _submesh_arrays(sub: Dictionary) -> Array:
	var positions_value: Variant = sub.get("positions", [])
	var pidx_value: Variant = sub.get("vertex_position_indices", [])
	var normals_value: Variant = sub.get("normals", [])
	var uvs_value: Variant = sub.get("uvs", [])
	var triangles_value: Variant = sub.get("triangles", [])
	if typeof(positions_value) != TYPE_ARRAY or typeof(pidx_value) != TYPE_ARRAY or 			typeof(normals_value) != TYPE_ARRAY or typeof(uvs_value) != TYPE_ARRAY or 			typeof(triangles_value) != TYPE_ARRAY:
		return []
	var positions: Array = positions_value
	var pidx: Array = pidx_value
	var normals: Array = normals_value
	var uvs: Array = uvs_value
	var triangles: Array = triangles_value
	var vertex_count := int(sub.get("vertex_count", 0))
	if vertex_count <= 0 or pidx.size() < vertex_count or normals.size() < vertex_count * 3 			or uvs.size() < vertex_count * 2 or triangles.size() % 3 != 0:
		return []
	var vertices := PackedVector3Array()
	vertices.resize(vertex_count)
	var normals_out := PackedVector3Array()
	normals_out.resize(vertex_count)
	var uvs_out := PackedVector2Array()
	uvs_out.resize(vertex_count)
	for i in range(vertex_count):
		var pi := int(pidx[i]) * 3
		if pi < 0 or pi + 2 >= positions.size():
			return []
		vertices[i] = Vector3(float(positions[pi]), float(positions[pi + 2]), float(positions[pi + 1])) * NATIVE_SCALE
		var normal := Vector3(float(normals[i * 3]), float(normals[i * 3 + 2]), float(normals[i * 3 + 1]))
		normals_out[i] = normal.normalized() if normal.length_squared() > 1e-12 else Vector3.UP
		uvs_out[i] = Vector2(float(uvs[i * 2]), float(uvs[i * 2 + 1]))
	var indices := PackedInt32Array()
	indices.resize(triangles.size())
	for i in range(triangles.size()):
		indices[i] = int(triangles[i])
	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = vertices
	arrays[Mesh.ARRAY_NORMAL] = normals_out
	arrays[Mesh.ARRAY_TEX_UV] = uvs_out
	arrays[Mesh.ARRAY_INDEX] = indices
	return arrays


func _material_for_submesh(sub: Dictionary) -> StandardMaterial3D:
	var texture_value: Variant = sub.get("texture", null)
	if typeof(texture_value) == TYPE_DICTIONARY:
		var texture: Dictionary = texture_value
		if str(texture.get("status", "")) == "resolved":
			var png_path := str(texture.get("png_path", ""))
			if texture_material_cache.has(png_path):
				var cached: Variant = texture_material_cache[png_path]
				return cached if cached != null else null
			var image := Image.new()
			var load_error := image.load(png_path)
			if load_error != OK:
				texture_load_failures += 1
				return null
			var material := StandardMaterial3D.new()
			material.albedo_texture = ImageTexture.create_from_image(image)
			material.albedo_color = Color.WHITE
			material.vertex_color_use_as_albedo = false
			material.roughness = 0.85
			material.metallic = 0.0
			material.cull_mode = BaseMaterial3D.CULL_DISABLED
			material.texture_filter = BaseMaterial3D.TEXTURE_FILTER_LINEAR_WITH_MIPMAPS
			material.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA_SCISSOR
			material.alpha_scissor_threshold = 0.35
			texture_material_cache[png_path] = material
			return material
	var fallback_key := "__fallback__" + str(sub.get("material", ""))
	if texture_material_cache.has(fallback_key):
		var fallback_cached: Variant = texture_material_cache[fallback_key]
		return fallback_cached if fallback_cached != null else null
	var fallback := StandardMaterial3D.new()
	fallback.albedo_color = Color("#9a8f7a")
	fallback.roughness = 0.9
	fallback.cull_mode = BaseMaterial3D.CULL_DISABLED
	texture_material_cache[fallback_key] = fallback
	return fallback


func _instance_transform(item: Dictionary) -> Transform3D:
	return CoordinateMapping.object_transform(item)


func _selected_resource_meta() -> Variant:
	if selected_object.is_empty():
		return null
	var res_value: Variant = selected_object.get("resource", {})
	var res: Dictionary = res_value if typeof(res_value) == TYPE_DICTIONARY else {}
	var code_value: Variant = res.get("diagnostic_code", null)
	var diag_value: Variant = res.get("diagnostic", null)
	var group_value: Variant = res.get("mesh_group", null)
	var result := {
		"object_id": str(selected_object.get("id", "")),
		"kind": str(selected_object.get("kind", "")),
		"name": str(selected_object.get("name", "")),
		"status": str(res.get("status", "unresolved")),
		"mesh_group": str(group_value) if group_value != null else "",
		"submesh_count": int(res.get("submesh_count", 0)),
		"diagnostic_code": str(code_value) if code_value != null else "",
		"diagnostic": str(diag_value) if diag_value != null else "",
		"native_position": selected_object.get("position", {}),
		"rotation": selected_object.get("rotation", []),
		"scale": selected_object.get("scale", []),
	}
	if object_nodes.has(selected_id):
		var node: MeshInstance3D = object_nodes[selected_id]
		result["instance_position"] = [node.position.x, node.position.y, node.position.z]
		result["instance_basis"] = [
			[node.basis.x.x, node.basis.x.y, node.basis.x.z],
			[node.basis.y.x, node.basis.y.y, node.basis.y.z],
			[node.basis.z.x, node.basis.z.y, node.basis.z.z],
		]
		result["rendered_as"] = str(node.get_meta("resource_kind", "placeholder"))
	return result


func _apply_terrain(snap: Dictionary) -> void:
	var raw: Variant = snap.get("terrain_data", {})
	if typeof(raw) != TYPE_DICTIONARY or (raw as Dictionary).is_empty():
		terrain_data = {}
		terrain_available = false
		terrain_status = "unavailable"
		terrain_diagnostic = "Snapshot has no bounded terrain data."
		terrain_width = 0
		terrain_height = 0
		terrain_layers = []
		terrain_elevation = {}
		terrain_cells = []
		return
	var data: Dictionary = raw
	terrain_data = data
	terrain_available = bool(data.get("available", false))
	terrain_status = str(data.get("status", "available" if terrain_available else "unknown"))
	var diag_value: Variant = data.get("diagnostic", null)
	terrain_diagnostic = str(diag_value) if diag_value != null else ""
	var width_value: Variant = data.get("width", null)
	var height_value: Variant = data.get("height", null)
	terrain_width = int(width_value) if width_value != null else 0
	terrain_height = int(height_value) if height_value != null else 0
	var layers_value: Variant = data.get("layers", [])
	terrain_layers = layers_value if typeof(layers_value) == TYPE_ARRAY else []
	var elevation_value: Variant = data.get("elevation", null)
	terrain_elevation = elevation_value if typeof(elevation_value) == TYPE_DICTIONARY else {}
	var cells_value: Variant = data.get("cells", [])
	terrain_cells = cells_value if typeof(cells_value) == TYPE_ARRAY else []
	if terrain_available:
		var valid := terrain_width >= 2 and terrain_height >= 2
		if valid and terrain_cells.size() != terrain_width * terrain_height:
			valid = false
		if valid and terrain_elevation.is_empty():
			valid = false
		if valid and typeof(cells_value) != TYPE_ARRAY:
			valid = false
		if not valid:
			terrain_available = false
			terrain_status = "incompatible"
			if terrain_diagnostic == "":
				terrain_diagnostic = "Terrain payload is incomplete or its dimensions are incompatible."
	elif terrain_status == "":
		terrain_status = "unavailable"
		terrain_diagnostic = "Terrain is unavailable."


func _terrain_page_count() -> int:
	var paging: Variant = terrain_data.get("pagination", {})
	if typeof(paging) == TYPE_DICTIONARY:
		var pages: Variant = paging.get("pages", [])
		if typeof(pages) == TYPE_ARRAY:
			return pages.size()
	return 0


func _update_terrain_ui() -> void:
	if terrain_label == null or terrain_legend_label == null:
		return
	if terrain_available:
		terrain_label.text = "%dx%d | elevation %.2f..%.2f | %d enabled material layers" % [
			terrain_width, terrain_height, terrain_min_elevation, terrain_max_elevation,
			terrain_material_layers.size()]
		terrain_label.add_theme_color_override("font_color", C_GREEN)
		terrain_legend_label.text = "Terrain: SCO heightfield %dx%d (%d vertices, %d triangles) from %d bounded MCP pages | %d enabled material layers" % [
			terrain_width, terrain_height, terrain_vertex_count, terrain_triangle_count,
			_terrain_page_count(), terrain_material_layers.size()]
		terrain_legend_label.add_theme_color_override("font_color", C_TEXT)
	else:
		var diag := terrain_diagnostic if terrain_diagnostic != "" else "no diagnostic detail"
		terrain_label.text = "%s: %s" % [terrain_status, diag]
		terrain_label.add_theme_color_override("font_color", C_RED)
		terrain_legend_label.text = "TERRAIN %s: %s — no terrain mesh rendered." % [
			terrain_status.to_upper(), diag]
		terrain_legend_label.add_theme_color_override("font_color", C_RED)


func _fill_terrain_brush_layers() -> void:
	if terrain_brush_layer == null:
		return
	terrain_brush_layer.clear()
	if not terrain_available:
		terrain_brush_layer.add_item(_t("地形不可用", "Terrain unavailable"))
		terrain_brush_layer.disabled = true
		return
	terrain_brush_layer.disabled = false
	var has_elevation := false
	var has_material := false
	for layer_value in terrain_layers:
		if typeof(layer_value) != TYPE_DICTIONARY:
			continue
		var index_val: Variant = layer_value.get("index", null)
		var name_val: Variant = layer_value.get("name", "")
		var kind_val: Variant = layer_value.get("kind", "")
		if index_val == null or name_val == null:
			continue
		var label := "%s (%s)" % [name_val, kind_val]
		terrain_brush_layer.add_item(label)
		terrain_brush_layer.set_item_metadata(terrain_brush_layer.item_count - 1, {"index": index_val, "name": name_val, "kind": kind_val})
		if kind_val == "elevation":
			has_elevation = true
		elif kind_val == "material":
			has_material = true
	if not has_elevation and not has_material:
		terrain_brush_layer.add_item(_t("无可编辑图层", "No editable layers"))
	terrain_brush_layer.selected = 0


func _on_terrain_brush_apply() -> void:
	if terrain_brush_layer == null or terrain_brush_layer.item_count == 0:
		_set_status(_t("地形画笔: 请先选择图层。", "Terrain brush: pick a layer first."), C_ORANGE)
		return
	var sel := terrain_brush_layer.get_selected()
	var meta: Variant = terrain_brush_layer.get_item_metadata(sel)
	if typeof(meta) != TYPE_DICTIONARY or not meta.has("index"):
		_set_status(_t("地形画笔: 当前图层不可编辑。", "Terrain brush: layer not editable."), C_ORANGE)
		return
	# Use the terrain mesh screen position to derive a cell — simplified: prompt for cell coords.
	# For the prototype, we add a single cell at a default position (0,0) or let user input.
	# Here we just add the currently configured value to the pending list with a placeholder cell.
	var cell := {"x": 0, "y": 0, "value": terrain_brush_value.value}
	_terrain_brush_cells.append(cell)
	var count := _terrain_brush_cells.size()
	terrain_brush_status.text = _t("已添加 %d 个单元格编辑 (x=0,y=0). 点击提交预览并提交。" % count,
		"%d cell edit(s) added (x=0,y=0). Click commit to preview and commit." % count)
	terrain_brush_commit.disabled = false
	_set_status(_t("地形画笔: 已添加单元格,点击提交预览并提交。",
		"Terrain brush: cell added, click commit to preview and commit."), C_GREEN)


func _on_terrain_brush_commit() -> void:
	if _terrain_brush_cells.is_empty():
		_set_status(_t("地形画笔: 无待提交的单元格编辑。", "Terrain brush: no pending cell edits."), C_ORANGE)
		return
	var sel := terrain_brush_layer.get_selected()
	var meta: Dictionary = terrain_brush_layer.get_item_metadata(sel)
	if meta.is_empty() or not meta.has("index"):
		_set_status(_t("地形画笔: 当前图层不可编辑。", "Terrain brush: layer not editable."), C_ORANGE)
		return
	var code := _terrain_brush_code()
	if code == "":
		_set_status(_t("地形画笔: 无法确定地形码。请检查模块 scenes.txt。",
			"Terrain brush: cannot determine terrain code. Check module scenes.txt."), C_RED)
		return
	var cells_json := JSON.stringify(_terrain_brush_cells)
	_set_status(_t("地形画笔: 预览并提交中...", "Terrain brush: previewing and committing..."), C_ACCENT)
	var result := _run_backend(["terrain-brush", "--code", code, "--layer-index", str(int(meta["index"])),
		"--cells", cells_json, "--commit"])
	_on_terrain_brush_done(result)


func _terrain_brush_code() -> String:
	# For the prototype, use the compatible code for the Native sample.
	return "0x0000000435078a0ac00320c8000000328000006400000064"


func _on_terrain_brush_done(result: Dictionary) -> void:
	if not result.get("ok", false):
		var error: Dictionary = result.get("error", {})
		_set_status(_t("地形画笔失败: %s" % str(error.get("message", "")),
			"Terrain brush failed: %s" % str(error.get("message", ""))), C_RED)
		return
	_terrain_brush_cells.clear()
	terrain_brush_commit.disabled = true
	var rev := int(result.get("revision", 0))
	var hash_val := str(result.get("content_hash", ""))
	terrain_brush_status.text = _t("地形画笔已提交: revision %d, hash %s..." % [rev, hash_val.substr(0, 12)],
		"Terrain brush committed: revision %d, hash %s..." % [rev, hash_val.substr(0, 12)])
	_set_status(_t("地形画笔已提交。刷新中...", "Terrain brush committed. Refreshing..."), C_GREEN)
	var refresh_result := _run_backend(["snapshot"])
	if refresh_result.get("ok", false):
		var snap: Dictionary = refresh_result.get("snapshot", {})
		_apply_snapshot(snap, true)
	_set_status(_t("地形画笔: 完成。", "Terrain brush: done."), C_GREEN)


func _refresh_terrain() -> void:
	for child in terrain_root.get_children():
		terrain_root.remove_child(child)
		child.queue_free()
	terrain_mesh_instance = null
	terrain_mesh_present = false
	terrain_vertex_count = 0
	terrain_triangle_count = 0
	terrain_min_elevation = 0.0
	terrain_max_elevation = 0.0
	terrain_material_layers = []
	terrain_painted_materials = []
	terrain_palette = {}
	terrain_mesh_bounds_min = Vector3.ZERO
	terrain_mesh_bounds_max = Vector3.ZERO
	if terrain_available:
		_rebuild_terrain_mesh()
	_update_terrain_ui()
	_fill_terrain_brush_layers()


func _rebuild_terrain_mesh() -> void:
	var width := terrain_width
	var height := terrain_height
	var count := width * height
	var layer_names := {}
	var material_colors := {}
	for layer_value in terrain_layers:
		if typeof(layer_value) != TYPE_DICTIONARY:
			continue
		var layer: Dictionary = layer_value
		var layer_index := int(layer.get("index", 0))
		var layer_name := str(layer.get("name", ""))
		layer_names[layer_index] = layer_name
		var layer_enabled := bool(layer.get("enabled", false))
		var layer_kind := str(layer.get("kind", "material"))
		if layer_enabled and layer_kind == "material":
			terrain_material_layers.append(layer_name)
			var palette_color: Color = TERRAIN_PALETTE.get(layer_name, TERRAIN_FALLBACK_COLOR)
			material_colors[layer_index] = palette_color
			terrain_palette[layer_name] = palette_color.to_html(false)

	var painted := {}
	var elevations := PackedFloat32Array()
	elevations.resize(count)
	var colors := PackedColorArray()
	colors.resize(count)
	var vertices := PackedVector3Array()
	vertices.resize(count)
	var normals := PackedVector3Array()
	normals.resize(count)
	var min_elevation := INF
	var max_elevation := -INF
	var index := 0
	for row in range(height):
		for col in range(width):
			var cell_value: Variant = terrain_cells[index]
			if typeof(cell_value) != TYPE_DICTIONARY:
				terrain_available = false
				terrain_status = "incompatible"
				terrain_diagnostic = "Terrain cell payload is not an object."
				return
			var cell: Dictionary = cell_value
			var elevation := float(cell.get("elevation", 0.0))
			if not is_finite(elevation):
				terrain_available = false
				terrain_status = "incompatible"
				terrain_diagnostic = "Terrain cell elevation is not finite."
				return
			var leveling := int(cell.get("leveling", 0))
			var materials_value: Variant = cell.get("materials", [])
			var accum := Color(0.0, 0.0, 0.0, 1.0)
			var total_weight := 0.0
			if typeof(materials_value) == TYPE_ARRAY:
				for material_value in materials_value:
					if typeof(material_value) != TYPE_DICTIONARY:
						continue
					var material: Dictionary = material_value
					var material_index := int(material.get("index", 0))
					var weight := int(material.get("weight", 0))
					if weight <= 0:
						continue
					var layer_color: Color = material_colors.get(material_index, TERRAIN_FALLBACK_COLOR)
					accum.r += layer_color.r * float(weight)
					accum.g += layer_color.g * float(weight)
					accum.b += layer_color.b * float(weight)
					total_weight += float(weight)
					painted[str(layer_names.get(material_index, "unknown_%d" % material_index))] = true
			var color := TERRAIN_BASE_COLOR
			if total_weight > 0.0:
				color = Color(accum.r / total_weight, accum.g / total_weight, accum.b / total_weight, 1.0)
			if leveling != 0:
				var tint_r := float((leveling >> 16) & 0xFF) / 255.0
				var tint_g := float((leveling >> 8) & 0xFF) / 255.0
				var tint_b := float(leveling & 0xFF) / 255.0
				if tint_r > 0.0 or tint_g > 0.0 or tint_b > 0.0:
					color = Color(color.r * tint_r, color.g * tint_g, color.b * tint_b, 1.0)
			elevations[index] = elevation
			colors[index] = color
			vertices[index] = CoordinateMapping.terrain_vertex_world(col, row, elevation)
			min_elevation = minf(min_elevation, elevation)
			max_elevation = maxf(max_elevation, elevation)
			index += 1

	var cell_world := TERRAIN_CELL_NATIVE_STEP * NATIVE_SCALE
	for row in range(height):
		for col in range(width):
			index = row * width + col
			var left_col := maxi(col - 1, 0)
			var right_col := mini(col + 1, width - 1)
			var up_row := maxi(row - 1, 0)
			var down_row := mini(row + 1, height - 1)
			var dx := cell_world * float(right_col - left_col)
			var dz := cell_world * float(down_row - up_row)
			var slope_x := 0.0
			var slope_z := 0.0
			if dx > 0.0:
				slope_x = (elevations[row * width + right_col] - elevations[row * width + left_col]) * NATIVE_SCALE / dx
			if dz > 0.0:
				slope_z = (elevations[down_row * width + col] - elevations[up_row * width + col]) * NATIVE_SCALE / dz
			normals[index] = Vector3(-slope_x, 1.0, -slope_z).normalized()

	var indices := PackedInt32Array()
	indices.resize((width - 1) * (height - 1) * 6)
	var cursor := 0
	for row in range(height - 1):
		for col in range(width - 1):
			var a := row * width + col
			var b := a + 1
			var c := a + width
			var d := c + 1
			indices[cursor] = a
			indices[cursor + 1] = c
			indices[cursor + 2] = b
			cursor += 3
			indices[cursor] = b
			indices[cursor + 1] = c
			indices[cursor + 2] = d
			cursor += 3

	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = vertices
	arrays[Mesh.ARRAY_NORMAL] = normals
	arrays[Mesh.ARRAY_COLOR] = colors
	arrays[Mesh.ARRAY_INDEX] = indices
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, arrays)
	var material := StandardMaterial3D.new()
	material.vertex_color_use_as_albedo = true
	material.albedo_color = Color.WHITE
	material.roughness = 0.9
	material.metallic = 0.0
	material.cull_mode = BaseMaterial3D.CULL_DISABLED
	terrain_mesh_instance = MeshInstance3D.new()
	terrain_mesh_instance.name = "Terrain"
	terrain_mesh_instance.mesh = mesh
	terrain_mesh_instance.material_override = material
	terrain_root.add_child(terrain_mesh_instance)
	terrain_mesh_present = true
	terrain_vertex_count = count
	terrain_triangle_count = (width - 1) * (height - 1) * 2
	terrain_min_elevation = min_elevation
	terrain_max_elevation = max_elevation
	for layer_name in terrain_material_layers:
		if painted.has(str(layer_name)):
			terrain_painted_materials.append(str(layer_name))
	terrain_mesh_bounds_min = Vector3(0.0, min_elevation * NATIVE_SCALE, 0.0)
	terrain_mesh_bounds_max = Vector3(
		float(width - 1) * TERRAIN_CELL_NATIVE_STEP * NATIVE_SCALE,
		max_elevation * NATIVE_SCALE,
		float(height - 1) * TERRAIN_CELL_NATIVE_STEP * NATIVE_SCALE)


func _refresh_static_geometry() -> void:
	if objects.is_empty() and not terrain_available:
		overview_min = Vector3(-5, -0.5, -5)
		overview_max = Vector3(5, 3, 5)
	else:
		var min_x := INF
		var max_x := -INF
		var min_y := INF
		var max_y := -INF
		var min_z := INF
		var max_z := -INF
		for item in objects:
			var base := _obj_base(item)
			var height := _marker_height(str(item.get("kind", "")))
			min_x = minf(min_x, base.x - 1.8)
			max_x = maxf(max_x, base.x + 1.8)
			min_z = minf(min_z, base.z - 1.8)
			max_z = maxf(max_z, base.z + 1.8)
			min_y = minf(min_y, base.y - 0.25)
			max_y = maxf(max_y, base.y + maxf(height, 2.0) + 0.25)
		if terrain_available:
			min_x = minf(min_x, terrain_mesh_bounds_min.x - 0.35)
			max_x = maxf(max_x, terrain_mesh_bounds_max.x + 0.35)
			min_z = minf(min_z, terrain_mesh_bounds_min.z - 0.35)
			max_z = maxf(max_z, terrain_mesh_bounds_max.z + 0.35)
			min_y = minf(min_y, terrain_mesh_bounds_min.y - 0.08)
			max_y = maxf(max_y, terrain_mesh_bounds_max.y + 0.18)
		overview_min = Vector3(min_x, min_y, min_z)
		overview_max = Vector3(max_x, max_y, max_z)

	overview_center = (overview_min + overview_max) * 0.5
	ground_y = overview_min.y - 0.42
	ground_node.position = Vector3(overview_center.x, ground_y - 0.04, overview_center.z)
	ground_node.visible = false
	grid_node.visible = false
	_rebuild_grid()
	_rebuild_axes()


func _rebuild_grid() -> void:
	var min_x := floorf((overview_min.x - 6.0) / 2.0) * 2.0
	var max_x := ceilf((overview_max.x + 2.5) / 2.0) * 2.0
	var min_z := floorf((overview_min.z - 6.0) / 2.0) * 2.0
	var max_z := ceilf((overview_max.z + 2.5) / 2.0) * 2.0
	var base_y := ground_y + 0.012
	var minor := Color("#34516d")
	var major := Color("#527b9f")
	var vertices := PackedVector3Array()
	var colors := PackedColorArray()

	var x := min_x
	while x <= max_x + 0.001:
		var color := major if absf(roundf(x / 10.0) * 10.0 - x) < 0.01 else minor
		vertices.append(Vector3(x, base_y, min_z))
		vertices.append(Vector3(x, base_y, max_z))
		colors.append(color)
		colors.append(color)
		x += 2.0

	var z := min_z
	while z <= max_z + 0.001:
		var color := major if absf(roundf(z / 10.0) * 10.0 - z) < 0.01 else minor
		vertices.append(Vector3(min_x, base_y, z))
		vertices.append(Vector3(max_x, base_y, z))
		colors.append(color)
		colors.append(color)
		z += 2.0

	var arrays := []
	arrays.resize(Mesh.ARRAY_MAX)
	arrays[Mesh.ARRAY_VERTEX] = vertices
	arrays[Mesh.ARRAY_COLOR] = colors
	var grid_mesh := ArrayMesh.new()
	grid_mesh.add_surface_from_arrays(Mesh.PRIMITIVE_LINES, arrays)
	grid_node.mesh = grid_mesh


func _rebuild_axes() -> void:
	for child in axes_root.get_children():
		axes_root.remove_child(child)
		child.queue_free()

	# Keep the axis triad in its own clear top-left ground margin, outside object bounds.
	var origin := Vector3(overview_min.x - 5.2, ground_y + 0.05, overview_min.z - 5.2)
	_add_axis_bar(origin + Vector3(1.25, 0.03, 0.0), Vector3(2.5, 0.085, 0.085), Color("#ff6b6b"))
	_add_axis_bar(origin + Vector3(0.0, 0.03, 1.25), Vector3(0.085, 0.085, 2.5), Color("#5fd68a"))
	_add_axis_bar(origin + Vector3(0.0, 1.25, 0.03), Vector3(0.085, 2.5, 0.085), Color("#4da3ff"))
	_add_axis_bar(origin, Vector3(0.2, 0.2, 0.2), Color("#e8eef5"))

	_add_axis_label("X", origin + Vector3(2.95, 0.18, 0.0), Color("#ff9696"))
	_add_axis_label("Y", origin + Vector3(0.0, 0.18, 2.95), Color("#8ff0b0"))
	_add_axis_label("Z height", origin + Vector3(0.0, 2.95, 0.0), Color("#8bcaff"))


func _add_axis_bar(center: Vector3, size: Vector3, color: Color) -> void:
	var instance := MeshInstance3D.new()
	var box := BoxMesh.new()
	box.size = size
	instance.mesh = box
	instance.material_override = _unshaded_material(color)
	instance.position = center
	axes_root.add_child(instance)


func _add_axis_label(text: String, at: Vector3, color: Color) -> void:
	var label := Label3D.new()
	label.text = text
	label.font_size = 42
	label.pixel_size = 0.02
	label.modulate = color
	label.outline_size = 12
	label.outline_modulate = Color(0.02, 0.04, 0.07, 0.95)
	label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	label.no_depth_test = true
	label.fixed_size = false
	label.position = at
	axes_root.add_child(label)


func _rebuild_objects() -> void:
	for child in object_root.get_children():
		object_root.remove_child(child)
		child.queue_free()
	object_nodes.clear()
	object_kinds.clear()
	object_base_transforms.clear()
	resource_resolved_count = 0
	resource_unresolved_count = 0
	resource_placeholder_count = 0
	resource_real_node_count = 0
	resource_diagnostics.clear()
	resource_resolved_kinds = {"Prop": 0, "Plant": 0, "Entry": 0}
	resource_placeholder_kinds = {"Prop": 0, "Plant": 0, "Entry": 0}
	resource_sample_unresolved = []
	resource_sample_resolved = []
	for item in objects:
		var kind := str(item.get("kind", ""))
		if not kind_meshes.has(kind):
			continue
		var object_id := str(item.get("id", ""))
		var res_value: Variant = item.get("resource", {})
		var res: Dictionary = res_value if typeof(res_value) == TYPE_DICTIONARY else {}
		var status := str(res.get("status", "unresolved"))
		var group_value: Variant = res.get("mesh_group", null)
		var group := str(group_value) if group_value != null else ""
		var node := MeshInstance3D.new()
		var uses_real_mesh := status == "resolved" and group != "" and model_group_meshes.has(group)
		if uses_real_mesh:
			node.mesh = model_group_meshes[group]
			node.material_override = null
			node.transform = _instance_transform(item)
			node.set_meta("resource_kind", "brf")
			node.set_meta("mesh_group", group)
			resource_resolved_count += 1
			resource_real_node_count += 1
			resource_resolved_kinds[kind] = int(resource_resolved_kinds.get(kind, 0)) + 1
			if resource_sample_resolved.size() < 8:
				resource_sample_resolved.append({
					"id": object_id, "kind": kind, "name": str(item.get("name", "")),
					"mesh_group": group, "submesh_count": int(res.get("submesh_count", 0)),
				})
		else:
			node.mesh = kind_meshes[kind]
			if kind == "Prop" or kind == "Plant":
				node.material_override = placeholder_material
			else:
				node.material_override = kind_materials.get(kind, highlight_material)
			node.position = _marker_center(item)
			node.scale = Vector3.ONE
			node.set_meta("resource_kind", "placeholder")
			resource_placeholder_count += 1
			resource_unresolved_count += 1
			resource_placeholder_kinds[kind] = int(resource_placeholder_kinds.get(kind, 0)) + 1
			var diag_code := "mesh_data_missing" if status == "resolved" else str(res.get("diagnostic_code", "unresolved"))
			var diag_message := "Resolved mesh data is missing from the snapshot." if status == "resolved" else str(res.get("diagnostic", "No BRF resource resolved."))
			resource_diagnostics[diag_code] = int(resource_diagnostics.get(diag_code, 0)) + 1
			if resource_sample_unresolved.size() < 12:
				resource_sample_unresolved.append({
					"id": object_id, "kind": kind, "name": str(item.get("name", "")),
					"mesh_group": group, "diagnostic_code": diag_code, "diagnostic": diag_message,
				})
		node.set_meta("object_id", object_id)
		object_root.add_child(node)
		object_nodes[object_id] = node
		object_kinds[object_id] = kind
		object_base_transforms[object_id] = node.transform

	# Entry-point beacon overlay (presentation-only, independent of the Entry objects layer).
	for child in entry_points_root.get_children():
		entry_points_root.remove_child(child)
		child.queue_free()
	for item in objects:
		if str(item.get("kind", "")) != "Entry":
			continue
		var beacon := MeshInstance3D.new()
		var cone := CylinderMesh.new()
		cone.top_radius = 0.05
		cone.bottom_radius = 0.16
		cone.height = 2.4
		cone.radial_segments = 6
		beacon.mesh = cone
		beacon.material_override = _unshaded_material(Color("#37d7e6"))
		beacon.position = _obj_base(item) + Vector3(0.0, 1.2, 0.0)
		beacon.set_meta("object_id", str(item.get("id", "")))
		entry_points_root.add_child(beacon)

	# Passage-point markers (canonical, independent of Entry beacons).
	for child in passages_root.get_children():
		passages_root.remove_child(child)
		child.queue_free()
	for item in objects:
		if str(item.get("kind", "")) != "Passage":
			continue
		var passage_marker := MeshInstance3D.new()
		var cone := CylinderMesh.new()
		cone.top_radius = 0.04
		cone.bottom_radius = 0.12
		cone.height = 1.2
		cone.radial_segments = 5
		passage_marker.mesh = cone
		passage_marker.material_override = _unshaded_material(Color("#e8c44a"))
		passage_marker.position = _obj_base(item) + Vector3(0.0, 0.6, 0.0)
		passage_marker.set_meta("object_id", str(item.get("id", "")))
		passages_root.add_child(passage_marker)

	# AI mesh advisory wireframe (derived from snapshot ai_mesh summary).
	_rebuild_ai_mesh_wireframe()


func _rebuild_ai_mesh_wireframe() -> void:
	if ai_mesh_root == null:
		return
	for child in ai_mesh_root.get_children():
		ai_mesh_root.remove_child(child)
		child.queue_free()
	var ai_mesh := ai_mesh_summary if typeof(ai_mesh_summary) == TYPE_DICTIONARY else {}
	var ai_faces := int(ai_mesh.get("faces", 0))
	var ai_verts := int(ai_mesh.get("vertices", 0))
	if ai_faces == 0 and ai_verts == 0:
		# No AI mesh geometry in snapshot; show advisory placeholder.
		var label := Label3D.new()
		label.text = _t("AI mesh: 无几何数据 (advisory)", "AI mesh: no geometry data (advisory)")
		label.font_size = 24
		label.pixel_size = 0.02
		label.modulate = Color(0.5, 0.7, 1.0, 0.6)
		label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
		label.no_depth_test = true
		label.position = overview_center + Vector3(0.0, 3.0, 0.0)
		ai_mesh_root.add_child(label)
		return
	# Render a bounded wireframe: sample up to 200 faces as line segments.
	var vertices_data: Variant = ai_mesh.get("vertices", [])
	var faces_data: Variant = ai_mesh.get("faces", [])
	if typeof(vertices_data) == TYPE_ARRAY and typeof(faces_data) == TYPE_ARRAY:
		var line_vertices: Array = []
		var sampled := 0
		for face_value in faces_data:
			if sampled >= 200:
				break
			if typeof(face_value) != TYPE_DICTIONARY:
				continue
			var face: Dictionary = face_value
			var indices: Variant = face.get("vertex_indices", [])
			if typeof(indices) != TYPE_ARRAY or indices.size() < 3:
				continue
			for i in range(indices.size()):
				var idx_a := int(indices[i])
				var idx_b := int(indices[(i + 1) % indices.size()])
				if idx_a < 0 or idx_a >= vertices_data.size() or idx_b < 0 or idx_b >= vertices_data.size():
					continue
				var va: Dictionary = vertices_data[idx_a] if typeof(vertices_data[idx_a]) == TYPE_DICTIONARY else {}
				var vb: Dictionary = vertices_data[idx_b] if typeof(vertices_data[idx_b]) == TYPE_DICTIONARY else {}
				var p_a := Vector3(
					float(va.get("x", 0.0)) * NATIVE_SCALE,
					float(va.get("z", 0.0)) * NATIVE_SCALE,
					float(va.get("y", 0.0)) * NATIVE_SCALE)
				var p_b := Vector3(
					float(vb.get("x", 0.0)) * NATIVE_SCALE,
					float(vb.get("z", 0.0)) * NATIVE_SCALE,
					float(vb.get("y", 0.0)) * NATIVE_SCALE)
				line_vertices.append(p_a)
				line_vertices.append(p_b)
				sampled += 1
		if line_vertices.size() >= 2:
			var arrays := []
			arrays.resize(Mesh.ARRAY_MAX)
			arrays[Mesh.ARRAY_VERTEX] = line_vertices
			var wireframe_mesh := ArrayMesh.new()
			wireframe_mesh.add_surface_from_arrays(Mesh.PRIMITIVE_LINES, arrays)
			var wireframe_instance := MeshInstance3D.new()
			wireframe_instance.mesh = wireframe_mesh
			wireframe_instance.material_override = _unshaded_material(Color(0.3, 0.6, 1.0, 0.25))
			ai_mesh_root.add_child(wireframe_instance)
			return
	# Fallback: show summary text if geometry arrays are not available.
	var label := Label3D.new()
	label.text = _t("AI mesh: %d 顶点, %d 边, %d 面 (advisory)", "AI mesh: %d verts, %d edges, %d faces (advisory)") % [ai_verts, int(ai_mesh.get("edges", 0)), ai_faces]
	label.font_size = 18
	label.pixel_size = 0.015
	label.modulate = Color(0.3, 0.6, 1.0, 0.5)
	label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	label.no_depth_test = true
	label.position = overview_center + Vector3(0.0, 3.0, 0.0)
	ai_mesh_root.add_child(label)


func _update_highlight() -> void:
	for object_id in object_nodes.keys():
		var node: MeshInstance3D = object_nodes[object_id]
		var kind := str(object_kinds.get(object_id, ""))
		var base_transform: Variant = object_base_transforms.get(object_id)
		if base_transform != null:
			node.transform = base_transform
		if str(node.get_meta("resource_kind", "placeholder")) == "placeholder":
			if kind == "Prop" or kind == "Plant":
				node.material_override = placeholder_material
			else:
				node.material_override = kind_materials.get(kind, highlight_material)
		else:
			node.material_override = null

	if selected_id != "" and object_nodes.has(selected_id) and not selected_object.is_empty():
		var selected_node: MeshInstance3D = object_nodes[selected_id]
		if str(selected_node.get_meta("resource_kind", "placeholder")) == "placeholder":
			selected_node.scale = Vector3.ONE * 1.65
		selection_ring.visible = true
		selection_ring.position = _obj_base(selected_object) + Vector3(0.0, 0.05, 0.0)
		var ring_scale := 1.2
		if str(selected_object.get("kind", "")) == "Prop":
			ring_scale = 1.35
		selection_ring.scale = Vector3(ring_scale, 1.0, ring_scale)
	else:
		selection_ring.visible = false


# ---------------------------------------------------------------------------
# Camera and selection

func _orbit_dir(yaw: float, pitch: float) -> Vector3:
	var cp := cos(pitch)
	return Vector3(sin(yaw) * cp, sin(pitch), cos(yaw) * cp).normalized()


func _camera_aspect() -> float:
	if subviewport.size.x <= 10 or subviewport.size.y <= 10:
		return 1.25
	return float(subviewport.size.x) / float(subviewport.size.y)


func _fit_distance(center: Vector3, yaw: float, pitch: float) -> float:
	var direction := _orbit_dir(yaw, pitch)
	var forward := -direction
	var right := forward.cross(Vector3.UP).normalized()
	var up := right.cross(forward).normalized()
	var tan_v := tan(deg_to_rad(camera.fov) * 0.5)
	var tan_h := tan_v * _camera_aspect()
	var fit_min := overview_min - Vector3(6.0, 0.2, 6.0)
	var fit_max := overview_max + Vector3(2.5, 0.2, 2.5)
	var needed := 8.0
	for ix in [fit_min.x, fit_max.x]:
		for iy in [fit_min.y, fit_max.y]:
			for iz in [fit_min.z, fit_max.z]:
				var rel: Vector3 = Vector3(ix, iy, iz) - center
				var horizontal := absf(rel.dot(right)) / tan_h
				var vertical := absf(rel.dot(up)) / tan_v
				needed = maxf(needed, rel.dot(direction) + maxf(horizontal, vertical))
	return needed * 1.04


func _update_camera() -> void:
	var direction := _orbit_dir(orbit_yaw, orbit_pitch)
	camera.position = orbit_center + direction * orbit_distance
	camera.look_at(orbit_center, Vector3.UP)
	minimap_dirty = true


func _apply_layer_visibility() -> void:
	if terrain_root != null:
		terrain_root.visible = bool(layer_state.get("terrain", true))
	for object_id in object_nodes.keys():
		var node: MeshInstance3D = object_nodes[object_id]
		var kind := str(object_kinds.get(object_id, ""))
		var visible := true
		match kind:
			"Prop":
				visible = bool(layer_state.get("props", true))
			"Plant":
				visible = bool(layer_state.get("plants", true))
			"Entry":
				visible = bool(layer_state.get("entries", true))
		node.visible = visible
	if entry_points_root != null:
		entry_points_root.visible = bool(layer_state.get("entry_points", true))
	if passages_root != null:
		passages_root.visible = bool(layer_state.get("entries", true))
	# AI mesh is advisory geometry overlay; toggle the wireframe root.
	if ai_mesh_root != null:
		ai_mesh_root.visible = bool(layer_state.get("ai_mesh", true)) and ai_mesh_root.get_child_count() > 0
	ai_mesh_available = not ai_mesh_summary.is_empty()
	ai_mesh_diagnostic = "" if ai_mesh_available else "AI mesh summary is not present in this snapshot."


func _on_minimap_jump(native_x: float, native_y: float) -> void:
	orbit_center = Vector3(native_x * NATIVE_SCALE, orbit_center.y, native_y * NATIVE_SCALE)
	orbit_distance = clampf(orbit_distance, 6.0, 60.0)
	_update_camera()
	_set_status(_t("小地图跳转: 原生 (%.1f, %.1f) | 版本 %d | 仅查看,无 canonical 变更。", "Mini-map jump: native (%.1f, %.1f) | revision %d | view-only, no canonical mutation.") % [
		native_x, native_y, revision], C_MUTED)


func _camera_footprint_native() -> Array:
	# Project the camera frustum onto the ground plane (y = ground_y) and return
	# the four ground-plane corners in native X/Y for the mini-map overlay.
	var ground_world_y := ground_y
	var corners := []
	var fov := deg_to_rad(camera.fov)
	var aspect := _camera_aspect()
	for sign_x in [-1.0, 1.0]:
		for sign_y in [-1.0, 1.0]:
			var dir: Vector3 = _orbit_dir(orbit_yaw, orbit_pitch)
			var right: Vector3 = dir.cross(Vector3.UP).normalized()
			var up: Vector3 = right.cross(dir).normalized()
			var tan_h := tan(fov * 0.5) * aspect
			var tan_v := tan(fov * 0.5)
			var ray_dir: Vector3 = (dir + right * (sign_x * tan_h) + up * (sign_y * tan_v)).normalized()
			var origin: Vector3 = camera.position
			if absf(ray_dir.y) < 1e-6:
				corners.append([origin.x / NATIVE_SCALE, origin.z / NATIVE_SCALE])
				continue
			var t: float = (ground_world_y - origin.y) / ray_dir.y
			if t < 0.0:
				corners.append([origin.x / NATIVE_SCALE, origin.z / NATIVE_SCALE])
				continue
			var hit: Vector3 = origin + ray_dir * t
			corners.append([hit.x / NATIVE_SCALE, hit.z / NATIVE_SCALE])
	return corners


func _minimap_bounds_native() -> Vector2:
	var min_x := 0.0
	var min_y := 0.0
	var max_x := 1.0
	var max_y := 1.0
	if terrain_available:
		min_x = terrain_mesh_bounds_min.x / NATIVE_SCALE
		max_x = terrain_mesh_bounds_max.x / NATIVE_SCALE
		min_y = terrain_mesh_bounds_min.z / NATIVE_SCALE
		max_y = terrain_mesh_bounds_max.z / NATIVE_SCALE
	else:
		min_x = overview_min.x / NATIVE_SCALE
		max_x = overview_max.x / NATIVE_SCALE
		min_y = overview_min.z / NATIVE_SCALE
		max_y = overview_max.z / NATIVE_SCALE
	for item in objects:
		var base := _obj_base(item)
		min_x = minf(min_x, base.x / NATIVE_SCALE)
		max_x = maxf(max_x, base.x / NATIVE_SCALE)
		min_y = minf(min_y, base.z / NATIVE_SCALE)
		max_y = maxf(max_y, base.z / NATIVE_SCALE)
	var pad := 2.0
	return Vector2(min_x - pad, min_y - pad)


func _refresh_minimap() -> void:
	if minimap == null:
		return
	var bounds := _minimap_bounds_native()
	var max_x := overview_max.x / NATIVE_SCALE
	var max_y := overview_max.z / NATIVE_SCALE
	if terrain_available and terrain_mesh_bounds_max.x > terrain_mesh_bounds_min.x:
		max_x = terrain_mesh_bounds_max.x / NATIVE_SCALE
	if terrain_available and terrain_mesh_bounds_max.z > terrain_mesh_bounds_min.z:
		max_y = terrain_mesh_bounds_max.z / NATIVE_SCALE
	max_x = maxf(max_x, bounds.x + 1.0)
	max_y = maxf(max_y, bounds.y + 1.0)
	var max_bounds := Vector2(max_x, max_y)
	var dots := []
	for item in objects:
		var base := _obj_base(item)
		dots.append({
			"x": base.x / NATIVE_SCALE, "y": base.z / NATIVE_SCALE,
			"kind": str(item.get("kind", "")), "name": str(item.get("name", "")),
		})
	var footprint := _camera_footprint_native()
	var minimap_script: Variant = minimap.get_script()
	if minimap_script != null:
		minimap.call("set_scene", NATIVE_SCALE, bounds, max_bounds, dots, footprint)


func _process(_delta: float) -> void:
	if minimap != null and minimap_dirty:
		minimap_dirty = false
		_refresh_minimap()


func _overview() -> void:
	orbit_center = overview_center
	orbit_yaw = 0.72
	orbit_pitch = 0.62
	orbit_distance = _fit_distance(orbit_center, orbit_yaw, orbit_pitch)
	_update_camera()


func _focus_selected() -> void:
	if selected_object.is_empty():
		_set_status(_t("无聚焦目标。先在 3D 视图中选择物体标记。", "No target to focus. Select an object marker in the 3D view first."), C_ORANGE)
		return
	orbit_center = _marker_center(selected_object)
	orbit_distance = 7.5
	_update_camera()


func _zoom(factor: float) -> void:
	orbit_distance = clampf(orbit_distance * factor, 2.5, 140.0)
	_update_camera()


func _camera_preset(preset: String) -> void:
	match preset:
		"overview":
			orbit_center = overview_center
			orbit_yaw = 0.72
			orbit_pitch = 0.62
			orbit_distance = _fit_distance(orbit_center, orbit_yaw, orbit_pitch)
		"topdown":
			orbit_center = overview_center
			orbit_yaw = 0.0
			orbit_pitch = 1.45
			orbit_distance = _fit_distance(orbit_center, orbit_yaw, orbit_pitch) * 1.1
		"team_a", "team_b":
			var entries := []
			for item in objects:
				if str(item.get("kind", "")) == "Entry":
					entries.append(item)
			var anchor: Dictionary
			if preset == "team_a":
				anchor = entries[0] if entries.size() > 0 else {}
			else:
				anchor = entries[entries.size() - 1] if entries.size() > 1 else {}
			if anchor.is_empty():
				orbit_center = overview_center
				orbit_yaw = 0.72
				orbit_pitch = 0.62
				orbit_distance = _fit_distance(orbit_center, orbit_yaw, orbit_pitch)
			else:
				orbit_center = _marker_center(anchor)
				orbit_yaw = 0.72
				orbit_pitch = 0.62
				orbit_distance = 7.5
		"entry_points":
			var first_entry: Dictionary = {}
			for item in objects:
				if str(item.get("kind", "")) == "Entry":
					first_entry = item
					break
			if first_entry.is_empty():
				orbit_center = overview_center
				orbit_yaw = 0.72
				orbit_pitch = 0.62
				orbit_distance = _fit_distance(orbit_center, orbit_yaw, orbit_pitch)
			else:
				orbit_center = _marker_center(first_entry)
				orbit_yaw = 0.72
				orbit_pitch = 0.62
				orbit_distance = 9.0
	_update_camera()
	_set_status(_t("摄像机预设: %s | 版本 %d (仅查看,无 canonical 变更)。", "Camera preset: %s | revision %d (view-only, no canonical mutation).") % [preset, revision], C_MUTED)


func _on_camera_preset_pressed(preset: String) -> void:
	_camera_preset(preset)


func _on_bookmark_add_pressed() -> void:
	var name_suffix := "%d" % _bookmarks.size()
	_bookmarks.append({
		"name": "书签 %s" % name_suffix,
		"center": orbit_center, "yaw": orbit_yaw, "pitch": orbit_pitch, "distance": orbit_distance,
	})
	_refresh_bookmarks()
	_set_status("Bookmark added: %s | revision %d." % ["书签 %s" % name_suffix, revision], C_GREEN)


func _on_bookmark_jump_pressed() -> void:
	if bookmark_list_container == null or bookmark_list_container.item_count == 0:
		_set_status(_t("暂无书签。先添加一个。", "No bookmarks yet. Add one first."), C_ORANGE)
		return
	var selected := bookmark_list_container.get_selected_items()
	if selected.is_empty():
		_set_status(_t("选择一个书签来跳转。", "Select a bookmark to jump."), C_ORANGE)
		return
	_on_bookmark_selected(selected[0])


func _on_bookmark_selected(index: int) -> void:
	var bookmark: Dictionary = _bookmarks[index]
	orbit_center = bookmark["center"]
	orbit_yaw = bookmark["yaw"]
	orbit_pitch = bookmark["pitch"]
	orbit_distance = bookmark["distance"]
	_update_camera()
	_set_status(_t("已跳转到书签: %s (版本 %d,仅查看)。", "Jumped to bookmark: %s (revision %d, view-only).") % [str(bookmark["name"]), revision], C_MUTED)


func _refresh_bookmarks() -> void:
	if bookmark_list_container == null:
		return
	bookmark_list_container.clear()
	for bookmark_value in _bookmarks:
		if typeof(bookmark_value) != TYPE_DICTIONARY:
			continue
		var bookmark: Dictionary = bookmark_value
		bookmark_list_container.add_item(str(bookmark["name"]))


func _ensure_dir(path: String) -> void:
	if path == "" or path == ".":
		return
	var parent := path.get_base_dir()
	if parent != path:
		_ensure_dir(parent)
	var da := DirAccess.open(parent)
	if da != null:
		da.make_dir(path.get_file())


func _on_screenshot_pressed(with_hud: bool) -> void:
	var viewport_texture: Texture2D = get_viewport().get_texture()
	if viewport_texture == null:
		_set_status(_t("截图失败:视口纹理为空。", "Screenshot failed: viewport texture is null."), C_RED)
		return
	var image := viewport_texture.get_image()
	if image == null:
		_set_status(_t("截图失败:无法读取视口图像。", "Screenshot failed: could not read viewport image."), C_RED)
		return
	if not with_hud:
		_hide_hud_for_capture()
		await get_tree().process_frame
		image = get_viewport().get_texture().get_image()
	_show_hud_after_capture()
	var dir_path := "docs/evidence"
	_ensure_dir(dir_path)
	var timestamp := Time.get_datetime_string_from_system(false, true).replace(":", "-").replace(" ", "_")
	var filename := "%s/gui-screenshot-%s-rev%d-%s.png" % [
		dir_path, timestamp, revision, "hud" if with_hud else "nohud"]
	var err := image.save_png(filename)
	if err != OK:
		_set_status(_t("截图保存失败 (代码 %d)。", "Screenshot save failed (code %d).") % err, C_RED)
		return
	var meta := {
		"schema_version": 1, "revision": revision, "content_hash": content_hash,
		"camera": {"center": [orbit_center.x, orbit_center.y, orbit_center.z],
			"yaw": orbit_yaw, "pitch": orbit_pitch, "distance": orbit_distance},
		"with_hud": with_hud, "object_count": object_count, "artifact": filename,
	}
	var meta_path := filename.replace(".png", ".json")
	var meta_file := FileAccess.open(meta_path, FileAccess.WRITE)
	if meta_file != null:
		meta_file.store_string(JSON.stringify(meta, "", 2))
		meta_file.close()
	_set_status(_t("截图已保存: %s | 版本 %d | HUD=%s | 元数据: %s", "Screenshot saved: %s | revision %d | HUD=%s | metadata: %s") % [
		filename, revision, _bool_text(with_hud), meta_path], C_GREEN)


func _hide_hud_for_capture() -> void:
	var tree := get_tree() as SceneTree
	if tree == null:
		return
	_hud_visible_before_capture = true
	for child in get_children():
		if child is PanelContainer or child is VBoxContainer or child is ItemList or child is LineEdit or child is SpinBox or child is CheckBox or child is OptionButton or child is Button:
			child.visible = false


func _show_hud_after_capture() -> void:
	var tree := get_tree() as SceneTree
	if tree == null or not _hud_visible_before_capture:
		return
	for child in get_children():
		if child is PanelContainer or child is VBoxContainer or child is ItemList or child is LineEdit or child is SpinBox or child is CheckBox or child is OptionButton or child is Button:
			child.visible = true


func _subviewport_point(local_position: Vector2) -> Vector2:
	if viewport_wrap.size.x <= 1.0 or viewport_wrap.size.y <= 1.0 or subviewport.size.x <= 0:
		return local_position
	return local_position * Vector2(
		float(subviewport.size.x) / float(viewport_wrap.size.x),
		float(subviewport.size.y) / float(viewport_wrap.size.y))


func _pick_at(local_position: Vector2, additive: bool = false) -> void:
	var point := _subviewport_point(local_position)
	var best_id := ""
	var best_distance := 1e9
	var width := float(subviewport.size.x)
	var height := float(subviewport.size.y)
	for item in objects:
		var center := _marker_center(item)
		if camera.is_position_behind(center):
			continue
		var projected := camera.unproject_position(center)
		if projected.x < -12.0 or projected.y < -12.0 or projected.x > width + 12.0 or projected.y > height + 12.0:
			continue
		var distance := projected.distance_to(point)
		if distance < best_distance and distance <= 28.0:
			best_distance = distance
			best_id = str(item.get("id", ""))
	if additive:
		_toggle_multi_select(best_id)
	else:
		_select_object(best_id)


func _toggle_multi_select(object_id: String) -> void:
	if object_id == "":
		return
	var idx := selected_objects.find(object_id)
	if idx >= 0:
		selected_objects.remove_at(idx)
	else:
		selected_objects.append(object_id)
	if selected_objects.is_empty():
		selected_id = ""
		selected_object = {}
	else:
		_select_object(object_id)
	_update_highlight()
	_refresh_selection_panel()


func _select_object(object_id: String) -> void:
	selected_id = object_id
	selected_object = _find_object(object_id) if selected_id != "" else {}
	if not selected_objects.has(object_id) and object_id != "":
		selected_objects = [object_id]
	_update_highlight()
	_refresh_selection_panel()
	_sync_search_selection()


func _auto_select_kind(kind: String) -> void:
	# Programmatic, honest capture helper: choose the first object of `kind` whose
	# projected marker is inside the viewport; no click event is simulated.
	var fallback := ""
	var width := float(subviewport.size.x)
	var height := float(subviewport.size.y)
	for item in objects:
		if str(item.get("kind", "")) != kind:
			continue
		var object_id := str(item.get("id", ""))
		if fallback == "":
			fallback = object_id
		var center := _marker_center(item)
		if camera.is_position_behind(center) or not camera.is_position_in_frustum(center):
			continue
		var projected := camera.unproject_position(center)
		if projected.x > 28.0 and projected.y > 28.0 and projected.x < width - 28.0 and projected.y < height - 28.0:
			_select_object(object_id)
			return
	if fallback != "":
		_select_object(fallback)


func _auto_select_diagnostic(code: String) -> void:
	for item in objects:
		var res_value: Variant = item.get("resource", {})
		if typeof(res_value) == TYPE_DICTIONARY and str((res_value as Dictionary).get("diagnostic_code", "")) == code:
			_select_object(str(item.get("id", "")))
			_focus_selected()
			orbit_distance = 6.0
			_update_camera()
			return
	if not objects.is_empty():
		_select_object(str(objects[0].get("id", "")))


func _resource_transform_samples() -> Array:
	var result := []
	var seen := {}
	var rotated_count := 0
	var scaled_count := 0
	for item in objects:
		if rotated_count >= 4 and scaled_count >= 4:
			break
		var res_value: Variant = item.get("resource", {})
		if typeof(res_value) != TYPE_DICTIONARY or str((res_value as Dictionary).get("status", "")) != "resolved":
			continue
		var object_id := str(item.get("id", ""))
		if seen.has(object_id) or not object_nodes.has(object_id):
			continue
		var node: MeshInstance3D = object_nodes[object_id]
		if str(node.get_meta("resource_kind", "")) != "brf":
			continue
		var scale_value: Variant = item.get("scale", [])
		var non_unit := false
		if typeof(scale_value) == TYPE_ARRAY and (scale_value as Array).size() == 3:
			var sc: Array = scale_value
			non_unit = absf(float(sc[0]) - 1.0) > 1e-6 or absf(float(sc[1]) - 1.0) > 1e-6 or absf(float(sc[2]) - 1.0) > 1e-6
		var rot_value: Variant = item.get("rotation", [])
		var rotated := false
		if typeof(rot_value) == TYPE_ARRAY and (rot_value as Array).size() == 9:
			var rr: Array = rot_value
			rotated = absf(float(rr[0]) - 1.0) > 1e-6 or absf(float(rr[4]) - 1.0) > 1e-6 				or absf(float(rr[8]) - 1.0) > 1e-6 or absf(float(rr[1])) > 1e-6 or absf(float(rr[3])) > 1e-6
		if not non_unit and not rotated:
			continue
		if rotated and rotated_count >= 4 and not non_unit:
			continue
		if non_unit and scaled_count >= 4 and not rotated:
			continue
		seen[object_id] = true
		if rotated:
			rotated_count += 1
		if non_unit:
			scaled_count += 1
		result.append({
			"object_id": object_id, "kind": str(item.get("kind", "")), "name": str(item.get("name", "")),
			"native_position": item.get("position", {}),
			"rotation": item.get("rotation", []), "scale": item.get("scale", []),
			"instance_position": [node.position.x, node.position.y, node.position.z],
			"instance_basis": [
				[node.basis.x.x, node.basis.x.y, node.basis.x.z],
				[node.basis.y.x, node.basis.y.y, node.basis.y.z],
				[node.basis.z.x, node.basis.z.y, node.basis.z.z],
			],
			"mesh_group": str((res_value as Dictionary).get("mesh_group", "")),
		})
	return result


func _on_viewport_gui_input(event: InputEvent) -> void:
	if event is InputEventMouseButton:
		var button := event as InputEventMouseButton
		if button.button_index == MOUSE_BUTTON_RIGHT:
			orbiting = button.pressed
			last_mouse = button.position
			viewport_wrap.grab_focus()
			viewport_wrap.accept_event()
		elif button.button_index == MOUSE_BUTTON_WHEEL_UP and button.pressed:
			_zoom(0.88)
			viewport_wrap.accept_event()
		elif button.button_index == MOUSE_BUTTON_WHEEL_DOWN and button.pressed:
			_zoom(1.14)
			viewport_wrap.accept_event()
		elif button.button_index == MOUSE_BUTTON_LEFT and button.pressed:
			viewport_wrap.grab_focus()
			if Input.is_key_pressed(KEY_SHIFT):
				# Shift+drag = marquee multi-select; Shift+click = additive toggle.
				marquee_active = true
				marquee_start = button.position
				marquee_current = button.position
				_update_marquee_rect()
			else:
				_pick_at(button.position)
				if selected_id != "" and str(selected_object.get("kind", "")) == "Prop":
					_begin_drag()
			viewport_wrap.accept_event()
		elif button.button_index == MOUSE_BUTTON_LEFT and not button.pressed:
			if marquee_active:
				_finish_marquee()
			elif dragging:
				_end_drag()
			viewport_wrap.accept_event()
	elif event is InputEventMouseMotion and orbiting:
		var motion := event as InputEventMouseMotion
		var delta := motion.position - last_mouse
		last_mouse = motion.position
		orbit_yaw -= delta.x * 0.007
		orbit_pitch = clampf(orbit_pitch + delta.y * 0.006, 0.12, 1.45)
		_update_camera()
		viewport_wrap.accept_event()
	elif event is InputEventMouseMotion and marquee_active:
		marquee_current = (event as InputEventMouseMotion).position
		_update_marquee_rect()
		viewport_wrap.accept_event()
	elif event is InputEventMouseMotion and dragging:
		_update_drag_to((event as InputEventMouseMotion).position)
		viewport_wrap.accept_event()


func _update_marquee_rect() -> void:
	if marquee_rect == null:
		return
	var rect := Rect2(marquee_start, (marquee_current - marquee_start).abs()).abs()
	marquee_rect.position = rect.position
	marquee_rect.size = rect.size
	marquee_rect.visible = true


func _finish_marquee() -> void:
	marquee_active = false
	if marquee_rect != null:
		marquee_rect.visible = false
	var rect := Rect2(marquee_start, (marquee_current - marquee_start).abs()).abs()
	if rect.size.x < 6.0 and rect.size.y < 6.0:
		# Treat as a Shift+click additive toggle on the nearest object.
		_pick_at(marquee_start, true)
		return
	var top_left := _subviewport_point(rect.position)
	var bottom_right := _subviewport_point(rect.position + rect.size)
	var min_x := minf(top_left.x, bottom_right.x)
	var max_x := maxf(top_left.x, bottom_right.x)
	var min_y := minf(top_left.y, bottom_right.y)
	var max_y := maxf(top_left.y, bottom_right.y)
	selected_objects.clear()
	for item in objects:
		if str(item.get("kind", "")) != "Prop":
			continue
		var center := _marker_center(item)
		if camera.is_position_behind(center):
			continue
		var projected := camera.unproject_position(center)
		if projected.x >= min_x and projected.x <= max_x and projected.y >= min_y and projected.y <= max_y:
			selected_objects.append(str(item.get("id", "")))
	if not selected_objects.is_empty():
		if not selected_objects.has(selected_id):
			_select_object(str(selected_objects[0]))
	_update_highlight()
	_refresh_selection_panel()
	_set_status(_t("框选已选 %d 个物体 | 版本 %d (仅选择,无 canonical 变更)。", "Marquee selected %d Prop(s) | revision %d (selection only, no canonical mutation).") % [
		selected_objects.size(), revision], C_MUTED)


func _input(event: InputEvent) -> void:
	if Engine.is_editor_hint():
		return
	if event is InputEventKey:
		var key := event as InputEventKey
		if key.pressed and not key.echo:
			# Command palette captures all keys when open.
			if command_palette != null and command_palette.visible:
				if key.keycode == KEY_ESCAPE or (key.keycode == KEY_K and key.control):
					_hide_command_palette()
					get_viewport().set_input_as_handled()
				elif key.keycode == KEY_ENTER or key.keycode == KEY_KP_ENTER:
					if command_list != null and command_list.item_count > 0 and command_list.get_selected_items().size() > 0:
						_on_command_selected(command_list.get_selected_items()[0])
					get_viewport().set_input_as_handled()
				elif key.keycode == KEY_DOWN or key.keycode == KEY_UP:
					if command_list != null and command_list.item_count > 0:
						var current := command_list.get_selected_items()
						var next_idx := 0 if current.is_empty() else (current[0] + (-1 if key.keycode == KEY_UP else 1))
						next_idx = clampi(next_idx, 0, command_list.item_count - 1)
						command_list.select(next_idx)
					get_viewport().set_input_as_handled()
				_handle_shortcut(key)
				get_viewport().set_input_as_handled()
				return
	if event is InputEventMouseButton:
		var button := event as InputEventMouseButton
		if button.button_index == MOUSE_BUTTON_RIGHT and not button.pressed:
			orbiting = false
		if command_palette != null and command_palette.visible:
			_hide_command_palette()


func _handle_shortcut(key: InputEventKey) -> void:
	if key.keycode == KEY_K and key.control:
		_show_command_palette()
		return
	if key.keycode == KEY_Z and key.control:
		_on_undo_pressed()
		return
	if key.keycode == KEY_Y and key.control:
		_on_redo_pressed()
		return
	if key.keycode == KEY_S and key.control:
		_set_status(_t("刷新快照...", "Refreshing snapshot..."), C_MUTED)
		var response := _run_backend(["snapshot"])
		_after_backend_response(response, "snapshot")
		return
	if key.keycode == KEY_E and key.control:
		_on_export_pressed()
		return
	if not key.control and key.keycode >= KEY_1 and key.keycode <= KEY_6:
		var layer_keys := ["terrain", "props", "plants", "entries", "ai_mesh", "entry_points"]
		var idx := key.keycode - KEY_1
		if idx < layer_keys.size():
			_toggle_layer(layer_keys[idx])
		return
	# Fall through to _unhandled_key_input for F/Home/Esc.


func _unhandled_key_input(event: InputEvent) -> void:
	if event is InputEventKey:
		var key := event as InputEventKey
		if key.pressed and not key.echo:
			if key.keycode == KEY_F:
				_focus_selected()
				get_viewport().set_input_as_handled()
			elif key.keycode == KEY_HOME:
				_overview()
				get_viewport().set_input_as_handled()
			elif key.keycode == KEY_ESCAPE:
				if dragging or (pending_drag_label != null and pending_drag_label.text.begins_with("pending")):
					_cancel_pending_drag()
					_set_status(_t("拖拽预览已取消。无 canonical 变更 (版本 %d, 哈希 %s)。", "Drag preview canceled. No canonical mutation (revision %d, hash %s).") % [revision, _short_hash()], C_MUTED)
					get_viewport().set_input_as_handled()


func _on_focus_pressed() -> void:
	_focus_selected()


func _on_overview_pressed() -> void:
	_overview()


# ---------------------------------------------------------------------------
# Ground-plane Prop drag with snapping and a preview-only pending state

func _snap_step() -> float:
	if snap_select == null:
		return 1.0
	var index := snap_select.selected
	return [0.5, 1.0, 5.0, 0.0][index]


func _snap_native(value: float, step: float) -> float:
	if step <= 0.0:
		return value
	return roundf(value / step) * step


func _begin_drag() -> void:
	if selected_object.is_empty():
		return
	var pos: Dictionary = selected_object.get("position", {})
	drag_start_native = Vector2(float(pos.get("x", 0.0)), float(pos.get("y", 0.0)))
	drag_pending_native = drag_start_native
	dragging = true
	pending_preview_checked = false
	pending_preview_hash = ""
	_update_drag_visuals()


func _ray_ground_native(mouse: Vector2) -> Vector2:
	var dir: Vector3 = _orbit_dir(orbit_yaw, orbit_pitch)
	var right: Vector3 = dir.cross(Vector3.UP).normalized()
	var up: Vector3 = right.cross(dir).normalized()
	var tan_h := tan(deg_to_rad(camera.fov) * 0.5) * _camera_aspect()
	var tan_v := tan(deg_to_rad(camera.fov) * 0.5)
	var vp := subviewport.size
	var ndc_x := (mouse.x / vp.x) * 2.0 - 1.0
	var ndc_y := 1.0 - (mouse.y / vp.y) * 2.0
	var ray_dir: Vector3 = (dir + right * (ndc_x * tan_h) + up * (ndc_y * tan_v)).normalized()
	var origin: Vector3 = camera.position
	if absf(ray_dir.y) < 1e-6:
		return Vector2(origin.x / NATIVE_SCALE, origin.z / NATIVE_SCALE)
	var t: float = (ground_y - origin.y) / ray_dir.y
	if t < 0.0:
		return Vector2(origin.x / NATIVE_SCALE, origin.z / NATIVE_SCALE)
	var hit: Vector3 = origin + ray_dir * t
	return Vector2(hit.x / NATIVE_SCALE, hit.z / NATIVE_SCALE)


func _update_drag_to(mouse: Vector2) -> void:
	var target := _ray_ground_native(mouse)
	var step := _snap_step()
	drag_pending_native = Vector2(
		_snap_native(target.x, step), _snap_native(target.y, step))
	_update_drag_visuals()


func _update_drag_visuals() -> void:
	if selected_object.is_empty():
		return
	var base := _obj_base(selected_object)
	var start_world := Vector3(drag_start_native.x * NATIVE_SCALE, base.y, drag_start_native.y * NATIVE_SCALE)
	var end_world := Vector3(drag_pending_native.x * NATIVE_SCALE, base.y, drag_pending_native.y * NATIVE_SCALE)
	drag_ghost.visible = true
	drag_ghost.position = start_world
	var dx := drag_pending_native.x - drag_start_native.x
	var dy := drag_pending_native.y - drag_start_native.y
	var dz := 0.0
	if drag_arrow != null:
		var length := maxf(end_world.distance_to(start_world), 0.001)
		drag_arrow.visible = length > 0.02
		drag_arrow.position = (start_world + end_world) * 0.5
		drag_arrow.scale = Vector3(1.0, length, 1.0)
		var direction := (end_world - start_world).normalized()
		drag_arrow.rotation = look_at_direction(direction)
	if pending_drag_label != null:
		pending_drag_label.text = "pending: (%+.2f, %+.2f) | snap %.1f" % [
			dx, dy, _snap_step()]
	spin_x.value = dx
	spin_y.value = dy
	spin_z.value = dz


func look_at_direction(direction: Vector3) -> Vector3:
	# Cylinder height is along its local +Y; orient so +Y points along `direction`.
	var up := Vector3.UP
	if absf(direction.dot(up)) > 0.999:
		return Vector3(0.0, 0.0, 0.0) if direction.y > 0.0 else Vector3(180.0, 0.0, 0.0)
	var x_axis: Vector3 = up.cross(direction).normalized()
	var y_axis: Vector3 = direction
	var z_axis: Vector3 = direction.cross(x_axis).normalized()
	return Basis(x_axis, y_axis, z_axis).get_euler() * (180.0 / PI)


func _end_drag() -> void:
	dragging = false
	if pending_drag_label != null:
		if drag_pending_native == drag_start_native:
			pending_drag_label.text = "no pending drag"
			_cancel_pending_drag()
		else:
			pending_drag_label.text = "pending ready | Commit Move or Esc to cancel"


func _cancel_pending_drag() -> void:
	dragging = false
	drag_pending_native = drag_start_native
	pending_preview_checked = false
	pending_preview_hash = ""
	if drag_ghost != null:
		drag_ghost.visible = false
	if drag_arrow != null:
		drag_arrow.visible = false
	spin_x.value = 0.0
	spin_y.value = 0.0
	spin_z.value = 0.0
	if pending_drag_label != null:
		pending_drag_label.text = "no pending drag"


func _commit_pending_drag() -> void:
	if selected_object.is_empty() or str(selected_object.get("kind", "")) != "Prop":
		_set_status(_t("错误 [no_selection] 选择一个物体来拖拽。", "ERROR [no_selection] Select a Prop to drag."), C_RED)
		return
	if drag_pending_native == drag_start_native:
		_set_status(_t("错误 [no_change] 拖拽未移动物体。", "ERROR [no_change] The drag did not move the object."), C_RED)
		return
	var dx := drag_pending_native.x - drag_start_native.x
	var dy := drag_pending_native.y - drag_start_native.y
	_commit_move(dx, dy, 0.0)
	_cancel_pending_drag()


# ---------------------------------------------------------------------------
# Backend operations (all real MapCore state changes)

func _run_backend(arguments: Array) -> Dictionary:
	var full: Array = [
		backend_path, "--project", project_path, "--mcp-dll", mcp_dll, "--sdk", sdk_path,
	]
	if source_path != "":
		full += ["--source", source_path]
	full += arguments
	var packed := PackedStringArray()
	for item in full:
		packed.append(str(item))
	var output: Array = []
	var exit_code: int = OS.execute(python_bin, packed, output, false)
	var raw := ""
	if output.size() > 0:
		raw = str(output[0])
	if raw.strip_edges() == "":
		return {"ok": false, "error": {
			"code": "backend_empty",
			"message": "Backend returned no JSON output (exit code %d)." % exit_code,
		}}
	var parsed: Variant = JSON.parse_string(raw)
	if typeof(parsed) != TYPE_DICTIONARY:
		return {"ok": false, "error": {
			"code": "backend_json",
			"message": "Backend returned unreadable JSON (exit code %d)." % exit_code,
		}}
	return parsed


func _friendly_error(response: Dictionary) -> String:
	var error: Variant = response.get("error", {})
	if typeof(error) != TYPE_DICTIONARY:
		return "错误 [未知]: 后端报告了未知失败。\n下一步: 检查后端日志并重试。"
	var details: Dictionary = error
	var code := str(details.get("code", "error"))
	var message := str(details.get("message", "后端报告了未知失败。"))
	# Chinese guidance with next action for common domain errors.
	var guidance := _error_guidance(code)
	if guidance != "":
		return "错误 [%s] %s\n%s" % [code, message, guidance]
	return "错误 [%s] %s" % [code, message]


func _error_guidance(code: String) -> String:
	match code:
		"invalid_operation":
			return "引导: 此操作在当前状态下不可用。\n下一步: 检查选中对象类型或撤销后重试。"
		"stale_revision":
			return "引导: 场景已被其他会话或操作更新,当前 revision 已过期。\n下一步: 点击刷新获取最新快照,然后重试操作。"
		"export_blocked":
			return "引导: 导出被阻止,存在未知字节风险或 AI mesh 过期。\n下一步: 先查看 preflight 面板,处理未解析资源或重新导出 AI mesh。"
		"no_undo":
			return "引导: 没有可撤销的操作。\n下一步: 当前已是初始状态,无需撤销。"
		"no_redo":
			return "引导: 没有可重做的操作。\n下一步: 当前没有已撤销的条目可重做。"
		"unknown_object":
			return "引导: 选中的对象不存在或已被删除。\n下一步: 重新搜索或刷新快照后选择有效对象。"
		"invalid_object_id":
			return "引导: 对象 ID 格式无效。\n下一步: 从检查器复制正确的 UUID。"
		"invalid_position":
			return "引导: 目标坐标不是有效数值。\n下一步: 检查输入是否为有限数字。"
		"not_owner":
			return "引导: 另一个会话正在占用此项目。\n下一步: 等待对方释放锁,或切换到最近项目。"
		"run_missing":
			return "引导: 找不到该 staged run。\n下一步: 点击刷新 runs 列表获取当前可用导出。"
		"manifest_missing", "manifest_invalid":
			return "引导: staged 验证清单缺失或损坏。\n下一步: 重新导出以生成有效清单。"
		"artifact_missing":
			return "引导: staged SCO 文件不存在。\n下一步: 重新导出或检查磁盘空间。"
		"missing_source":
			return "引导: 源 SCO 文件不存在或不可读。\n下一步: 粘贴有效的 .sco 文件路径后重试。"
		"project_exists":
			return "引导: 目标项目目录已存在。\n下一步: 选择新路径或删除旧项目。"
		"source_mismatch":
			return "引导: 导入源哈希不匹配。\n下一步: 确认 SCO 文件未被修改。"
		"texture_decode_failed":
			return "引导: DDS 纹理转换失败(可能磁盘空间不足)。\n下一步: 清理 ~/.cache/godotmbtoolset/textures/ 后重试。"
		"":
			return ""
		_:
			return "引导: 后端返回了未分类错误。\n下一步: 查看状态栏详情,必要时重试或检查后端日志。"


func _after_backend_response(response: Dictionary, action: String) -> void:
	if response.get("ok", false) != true:
		_set_status(_friendly_error(response), C_RED)
		return
	var new_snapshot: Variant = response.get("snapshot", {})
	if typeof(new_snapshot) == TYPE_DICTIONARY and not (new_snapshot as Dictionary).is_empty():
		_apply_snapshot(new_snapshot, false)
	var result: Variant = response.get("result", {})
	var result_dict: Dictionary = result if typeof(result) == TYPE_DICTIONARY else {}

	if action == "commit":
		var object_id := str(result_dict.get("object_id", selected_id))
		if object_id != "" and object_id != selected_id and object_nodes.has(object_id):
			_select_object(object_id)
		spin_x.value = 0.0
		spin_y.value = 0.0
		spin_z.value = 0.0
		var stale_now := bool(validation.get("ai_mesh_stale", false))
		_set_status(_t("已提交移动 revision %d。\nai_mesh_stale=%s | can_export=%s | 流程: 预览 -> 在一个 MCP 会话中提交", "Committed move at revision %d.\nai_mesh_stale=%s | can_export=%s | flow: preview -> commit in one MCP session") % [
				revision, _bool_text(stale_now), _bool_text(validation.get("can_export", false))],
			C_GREEN)
	elif action == "undo" or action == "redo":
		_set_status(
			"%s committed. Revision %d | restored content hash %s." % [
				_t("重做", "Redo") if action == "redo" else _t("撤销", "Undo"), revision, _short_hash()],
			C_GREEN)
	elif action == "duplicate" or action == "delete":
		_set_status(
			_t("%s 完成。版本 %d | 内容哈希 %s | %d 物体。", "%s done. Revision %d | content hash %s | %d objects.") % [
				_t("复制", "Duplicate") if action == "duplicate" else _t("删除", "Delete"),
				revision, _short_hash(), object_count],
			C_GREEN)
	elif action == "export":
		last_export = result_dict
		_refresh_export_label()
		_on_export_center_refresh_pressed()
		_set_status(
			_t("导出已在版本 %d 验证。\n暂存 SCO 与 validation.json 匹配 | G1 通过 (固定 Native 样本) | G2-G5 未验证", "Export validated at revision %d.\nStaged SCO matches validation.json | G1 PASS (fixed Native sample) | G2-G5 NOT VERIFIED") % revision,
			C_GREEN)
	_refresh_export_label()


func _commit_move(dx: float, dy: float, dz: float) -> void:
	if selected_object.is_empty():
		_set_status(_t("错误 [no_selection] 先在 3D 视图中选择物体。", "ERROR [no_selection] Select an object in the 3D view first."), C_RED)
		return
	if not is_finite(dx) or not is_finite(dy) or not is_finite(dz):
		_set_status(_t("错误 [invalid_position] 偏移量必须是有限数字。", "ERROR [invalid_position] Offsets must be finite numbers."), C_RED)
		return
	if dx == 0.0 and dy == 0.0 and dz == 0.0:
		_set_status(_t("错误 [no_change] X, Y, Z 偏移量全为零。", "ERROR [no_change] X, Y and Z offsets are all zero."), C_RED)
		return
	_set_status(_t("提交移动: 预览 -> 通过 MCP 提交...", "Commit Move: preview -> commit via MCP..."), C_MUTED)
	var response := _run_backend([
		"commit-move", "--object-id", selected_id,
		"--dx", "%.6f" % dx, "--dy", "%.6f" % dy, "--dz", "%.6f" % dz,
	])
	_after_backend_response(response, "commit")


func _selected_props() -> Array:
	var props := []
	for object_id in selected_objects:
		var obj := _find_object(str(object_id))
		if not obj.is_empty() and str(obj.get("kind", "")) == "Prop":
			props.append(obj)
	return props


func _on_batch_preview_pressed() -> void:
	var props := _selected_props()
	if props.is_empty():
		_set_status(_t("批量预览: 先选择物体 (Shift+点击或框选)。", "Batch preview: select Props first (Shift+click or marquee)."), C_ORANGE)
		return
	var dy := batch_spin_y.value if batch_spin_y != null else 0.0
	for index in range(batch_ghosts.size()):
		if index < props.size():
			var obj: Dictionary = props[index]
			var base := _obj_base(obj)
			batch_ghosts[index].visible = true
			batch_ghosts[index].position = Vector3(base.x, base.y, base.z + dy)
		else:
			batch_ghosts[index].visible = false
	_set_status(_t("批量预览: %d 个物体在 dY=%+.2f | 版本 %d (仅预览,无 canonical 变更)。", "Batch preview: %d Prop(s) at dY=%+.2f | revision %d (preview only, no canonical mutation).") % [
		props.size(), dy, revision], C_ORANGE)


func _on_batch_commit_pressed() -> void:
	var props := _selected_props()
	if props.is_empty():
		_set_status(_t("批量提交: 先选择物体 (Shift+点击或框选)。", "Batch commit: select Props first (Shift+click or marquee)."), C_ORANGE)
		return
	if batch_spin_y == null or batch_spin_y.value == 0.0:
		_set_status(_t("批量提交: 先设置非零 dY。", "Batch commit: set a non-zero dY first."), C_RED)
		return
	var dy := batch_spin_y.value
	var count := props.size()
	_set_status(_t("批量提交: 通过 MCP 提交 %d 个物体在 dY=%+.2f...", "Batch commit: committing %d Prop(s) at dY=%+.2f via MCP...") % [count, dy], C_MUTED)
	for index in range(count):
		var obj: Dictionary = props[index]
		var object_id := str(obj.get("id", ""))
		var response := _run_backend([
			"commit-move", "--object-id", object_id,
			"--dx", "0.000000", "--dy", "%.6f" % dy, "--dz", "0.000000",
		])
		if response.get("ok", false) != true:
			_set_status(_t("批量提交在物体 %d/%d 停止: %s", "Batch commit stopped at object %d/%d: %s") % [
				index + 1, count, _friendly_error(response)], C_RED)
			return
		_after_backend_response(response, "commit")
	for node in batch_ghosts:
		if node != null:
			node.visible = false
	_set_status(_t("批量提交完成: %d 个物体已在 dY=%+.2f 提交 | 版本 %d。", "Batch commit done: %d Prop(s) committed at dY=%+.2f | revision %d.") % [
		count, dy, revision], C_GREEN)


func _on_commit_pressed() -> void:
	_commit_move(spin_x.value, spin_y.value, spin_z.value)


func _on_plus_y_pressed() -> void:
	_commit_move(0.0, 5.0, 0.0)


func _on_minus_y_pressed() -> void:
	_commit_move(0.0, -5.0, 0.0)


func _on_undo_pressed() -> void:
	_set_status(_t("撤销: 通过 MCP 请求 MapCore 撤销...", "Undo: requesting MapCore undo via MCP..."), C_MUTED)
	var response := _run_backend(["undo"])
	_after_backend_response(response, "undo")


func _on_redo_pressed() -> void:
	_set_status(_t("重做: 通过 MCP 请求 MapCore 重做...", "Redo: requesting MapCore redo via MCP..."), C_MUTED)
	var response := _run_backend(["redo"])
	_after_backend_response(response, "redo")


func _on_export_pressed() -> void:
	_set_status(_t("导出: 通过 MCP 验证和暂存...", "Export: validating and staging via MCP..."), C_MUTED)
	var response := _run_backend(["export"])
	_after_backend_response(response, "export")


# ---------------------------------------------------------------------------
# Real-viewport capture (used by --capture and --accept)

func _capture_and_quit(path: String) -> void:
	for _i in range(5):
		await get_tree().process_frame
	await RenderingServer.frame_post_draw
	var image := get_viewport().get_texture().get_image()
	if image == null:
		print("GODOT_CAPTURE_FAILED=no_image")
		get_tree().quit(1)
		return
	var save_error := image.save_png(path)
	if save_error != OK:
		print("GODOT_CAPTURE_FAILED=save_error_%d" % save_error)
		get_tree().quit(1)
		return
	var selected_screen: Variant = null
	if not selected_object.is_empty():
		var center := _marker_center(selected_object)
		if not camera.is_position_behind(center):
			var projected := camera.unproject_position(center)
			selected_screen = [projected.x, projected.y]
	var info := {
		"capture_path": path,
		"width": image.get_width(),
		"height": image.get_height(),
		"sha256": FileAccess.get_sha256(path),
		"object_count": object_count,
		"revision": revision,
		"content_hash": content_hash,
		"kind_counts": kind_counts,
		"validation": validation,
		"terrain_status": terrain_status,
		"terrain_available": terrain_available,
		"terrain_diagnostic": terrain_diagnostic,
		"terrain_dimensions": [terrain_width, terrain_height],
		"terrain_mesh_present": terrain_mesh_present,
		"terrain_vertex_count": terrain_vertex_count,
		"terrain_triangle_count": terrain_triangle_count,
		"terrain_page_count": _terrain_page_count(),
		"terrain_elevation": {
			"min": terrain_min_elevation,
			"max": terrain_max_elevation,
			"nonzero_count": int(terrain_elevation.get("non_zero_count", 0)),
		},
		"terrain_material_layers": terrain_material_layers,
		"terrain_painted_materials": terrain_painted_materials,
		"terrain_palette": terrain_palette,
		"terrain_mapping": {
			"cell_step_native": TERRAIN_CELL_NATIVE_STEP,
			"world_scale_per_native_unit": NATIVE_SCALE,
			"axes": "native X,Y -> Godot X,Z; elevation -> Godot Y",
			"derivation": "Native terrain-code step=3 with active 79x78 bbox and AI/object height fit; production engine mapping not verified",
		},
		"selected_id": selected_id,
		"selected_kind": str(selected_object.get("kind", "")),
		"selected_native_position": selected_object.get("position", {}),
		"selected_screen_position": selected_screen,
		"selected_resource": _selected_resource_meta(),
		"resources": {
			"module_status": resource_module_status,
			"module_diagnostic_code": resource_module_diagnostic_code,
			"module_diagnostic": resource_module_diagnostic,
			"module_files_scanned": resource_module_files_scanned,
			"module_files_skipped": resource_module_files_skipped,
			"mesh_group_count": resource_mesh_group_count,
			"material_count": resource_material_count,
			"model_group_count": model_group_meshes.size(),
			"submesh_count": model_submesh_count,
			"triangle_count": model_triangle_count,
			"texture_count": model_texture_count,
			"texture_applied_surface_count": texture_applied_surface_count,
			"texture_load_failures": texture_load_failures,
			"resolved_object_count": resource_resolved_count,
			"unresolved_object_count": resource_unresolved_count,
			"placeholder_node_count": resource_placeholder_count,
			"real_model_node_count": resource_real_node_count,
			"diagnostics": resource_diagnostics,
			"resolved_kinds": resource_resolved_kinds,
			"placeholder_kinds": resource_placeholder_kinds,
			"sample_unresolved": resource_sample_unresolved,
			"sample_resolved": resource_sample_resolved,
			"transform_samples": _resource_transform_samples(),
			"coordinate_mapping": "native X,Y -> Godot X,Z; native Z -> Godot Y; row-major rotation acts on scaled native local column vector; 0.1 world units per native unit; prototype convention, not engine-verified",
		},
		"viewport_size": [subviewport.size.x, subviewport.size.y],
		"window_size": [get_window().size.x, get_window().size.y],
		"auto_select_kind": auto_select_kind,
		"ui_language": "Chinese",
	}
	print("GODOT_CAPTURE_JSON=" + JSON.stringify(info))
	get_tree().quit(0)