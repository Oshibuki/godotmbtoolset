@tool
extends Control

# Production Godot Editor dock for the Warband map editor.
# MapCore (through the stdio MCP backend) remains the only owner of canonical
# state. This dock configures a private project from a read-only source SCO,
# hosts the derived projection/inspector/export UI, and never parses or writes
# SCO or BRF bytes directly.

const MAIN_SCENE := "res://main.tscn"
const ENV_KEYS := {
	"source": "GMBT_SOURCE_SCO",
	"mcp_dll": "GMBT_MCP_DLL",
	"sdk": "GMBT_SDK",
	"backend": "GMBT_BACKEND",
	"python": "GMBT_PYTHON",
	"project_root": "GMBT_PROJECT_ROOT",
}

var _fields: Dictionary = {}
var _config_panel: Control = null
var _config_toggle: Button = null
var _load_button: Button = null
var _status_label: Label = null
var _host: Control = null
var main_editor: Control = null
var current_config: Dictionary = {}
var current_project: String = ""
var current_snapshot_file: String = ""
var _accept_running := false
var _lang := "zh"


func _ready() -> void:
	_build_ui()
	_sync_config_panel()
	if OS.get_environment("GMBT_PLUGIN_AUTOLOAD") == "1":
		_auto_load.call_deferred()


func _t(zh: String, en: String) -> String:
	return zh if _lang == "zh" else en


func _setting_default(key: String, fallback: String) -> String:
	var env_name: String = str(ENV_KEYS.get(key, ""))
	if env_name != "":
		var env_value := OS.get_environment(env_name)
		if env_value != "":
			return env_value
	var setting = ProjectSettings.get_setting("godot_mb_toolset/" + key, null)
	if setting != null and str(setting) != "":
		return str(setting)
	return fallback


func _project_root_default() -> String:
	var base := _setting_default("project_root", "")
	if base != "":
		return base
	var home := OS.get_environment("HOME")
	if home == "":
		home = OS.get_user_data_dir()
	return home.path_join(".cache").path_join("godotmbtoolset").path_join("plugin-projects")


func _backend_default() -> String:
	var from_setting := _setting_default("backend", "")
	if from_setting != "":
		return from_setting
	return ProjectSettings.globalize_path("res://").path_join("../backend.py").simplify_path()


func _build_ui() -> void:
	custom_minimum_size = Vector2(960, 640)
	size_flags_horizontal = Control.SIZE_EXPAND_FILL
	size_flags_vertical = Control.SIZE_EXPAND_FILL
	var root := VBoxContainer.new()
	root.name = "DockRoot"
	root.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	root.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	root.size_flags_vertical = Control.SIZE_EXPAND_FILL
	add_child(root)

	var bar := HBoxContainer.new()
	bar.name = "Toolbar"
	var title := Label.new()
	title.text = _t("GodotMBToolset 地图", "GodotMBToolset Map")
	bar.add_child(title)
	_config_toggle = Button.new()
	_config_toggle.text = _t("配置", "Settings")
	_config_toggle.pressed.connect(_on_toggle_config)
	bar.add_child(_config_toggle)
	_load_button = Button.new()
	_load_button.text = _t("加载地图", "Load Map")
	_load_button.pressed.connect(_on_load_pressed)
	bar.add_child(_load_button)
	root.add_child(bar)

	_config_panel = VBoxContainer.new()
	_config_panel.name = "ConfigPanel"
	_config_panel.visible = false
	root.add_child(_config_panel)

	_status_label = Label.new()
	_status_label.name = "Status"
	_status_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_status_label.text = _t("未加载地图。配置源 SCO 后点击“加载地图”。", "No map loaded. Configure the source SCO and press Load Map.")
	root.add_child(_status_label)

	_host = Control.new()
	_host.name = "MapHost"
	_host.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_host.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_host.clip_contents = true
	root.add_child(_host)

	var labels := {
		"source": _t("源 SCO", "Source SCO"),
		"mcp_dll": _t("MCP DLL", "MCP DLL"),
		"sdk": _t(".NET SDK", ".NET SDK"),
		"backend": _t("后端脚本", "Backend"),
		"python": _t("Python", "Python"),
		"project_root": _t("私有项目根目录", "Private project root"),
	}
	for key in ["source", "mcp_dll", "sdk", "backend", "python", "project_root"]:
		var row := HBoxContainer.new()
		var label := Label.new()
		label.text = str(labels[key])
		label.custom_minimum_size = Vector2(120, 0)
		row.add_child(label)
		var edit := LineEdit.new()
		edit.name = "field_" + key
		edit.size_flags_horizontal = Control.SIZE_EXPAND_FILL
		edit.placeholder_text = str(ENV_KEYS.get(key, ""))
		row.add_child(edit)
		_config_panel.add_child(row)
		_fields[key] = edit


func _defaults() -> Dictionary:
	return {
		"source": _setting_default("source", ""),
		"mcp_dll": _setting_default("mcp_dll", ""),
		"sdk": _setting_default("sdk", ""),
		"backend": _backend_default(),
		"python": _setting_default("python", "python3"),
		"project_root": _project_root_default(),
	}


func _sync_config_panel() -> void:
	var defaults := _defaults()
	for key in _fields.keys():
		var edit: LineEdit = _fields[key]
		edit.text = str(defaults.get(key, ""))


func _on_toggle_config() -> void:
	if _config_panel != null:
		_config_panel.visible = not _config_panel.visible


func _config_from_fields() -> Dictionary:
	var result := {}
	for key in _fields.keys():
		var edit: LineEdit = _fields[key]
		result[key] = edit.text.strip_edges()
	return result


func _path_exists(path: String) -> bool:
	return path != "" and FileAccess.file_exists(path)


func _validate_config(config: Dictionary) -> String:
	for key in ["source", "mcp_dll", "sdk", "backend"]:
		var value := str(config.get(key, ""))
		if value == "":
			return _t("配置缺少 %s。", "Configuration is missing %s.") % key
	if not _path_exists(str(config["source"])):
		return _t("源 SCO 不存在或不可读：%s", "Source SCO missing or unreadable: %s") % str(config["source"])
	if not _path_exists(str(config["mcp_dll"])):
		return _t("MCP DLL 不存在：%s", "MCP DLL missing: %s") % str(config["mcp_dll"])
	if not _path_exists(str(config["backend"])):
		return _t("后端脚本不存在：%s", "Backend script missing: %s") % str(config["backend"])
	if not _path_exists(str(config["sdk"]).path_join("dotnet")):
		return _t(".NET SDK 缺少 dotnet：%s", ".NET SDK lacks dotnet: %s") % str(config["sdk"])
	if str(config.get("python", "")) == "":
		return _t("Python 可执行文件为空。", "Python executable is empty.")
	if str(config.get("project_root", "")) == "":
		return _t("私有项目根目录为空。", "Private project root is empty.")
	return ""


func _new_private_project(root: String) -> Dictionary:
	DirAccess.make_dir_recursive_absolute(root)
	var suffix := "%08x" % (Time.get_ticks_usec() & 0xffffffff)
	var project_dir := root.path_join("project." + suffix)
	var snapshot_file := root.path_join("snapshot." + suffix + ".json")
	var attempts := 0
	while DirAccess.dir_exists_absolute(project_dir) and attempts < 20:
		suffix = "%08x" % (randi() & 0xffffffff)
		project_dir = root.path_join("project." + suffix)
		snapshot_file = root.path_join("snapshot." + suffix + ".json")
		attempts += 1
	return {"project": project_dir, "snapshot": snapshot_file}


func _set_status(text: String, kind: String = "info") -> void:
	if _status_label != null:
		_status_label.text = text
		if kind == "error":
			_status_label.modulate = Color("#ff7b72")
		elif kind == "ok":
			_status_label.modulate = Color("#5fd68a")
		else:
			_status_label.modulate = Color("#8fa4bb")
	if kind == "error":
		print("GMBT_PLUGIN_ERROR=" + text)


func _on_load_pressed() -> void:
	load_map()


func _auto_load() -> void:
	var loaded := load_map()
	if not loaded and OS.get_environment("GMBT_PLUGIN_ACCEPT") == "1":
		print("GMBT_PLUGIN_ACCEPT_JSON=" + JSON.stringify({"status": "FAIL", "reason": "load_map_failed"}))
		get_tree().quit(1)


func load_map() -> bool:
	var config := _config_from_fields()
	current_config = config
	var validation := _validate_config(config)
	if validation != "":
		_set_status(validation, "error")
		return false
	if main_editor != null:
		main_editor.queue_free()
		main_editor = null
	var paths := _new_private_project(str(config["project_root"]))
	current_project = str(paths["project"])
	current_snapshot_file = str(paths["snapshot"])
	_set_status(_t("正在通过 MapCore MCP 创建私有项目...", "Creating a private MapCore project via MCP..."), "info")
	var args := PackedStringArray([
		str(config["backend"]), "--project", current_project,
		"--mcp-dll", str(config["mcp_dll"]), "--sdk", str(config["sdk"]),
		"--source", str(config["source"]), "init",
	])
	var output: Array = []
	var exit_code: int = OS.execute(str(config["python"]), args, output, false)
	var raw := ""
	if output.size() > 0:
		raw = str(output[0])
	if raw.strip_edges() == "":
		_set_status(_t("后端返回空输出（退出码 %d）。", "Backend returned no output (exit code %d).") % exit_code, "error")
		return false
	var parsed: Variant = JSON.parse_string(raw)
	if typeof(parsed) != TYPE_DICTIONARY:
		_set_status(_t("后端返回无法解析的 JSON（退出码 %d）。", "Backend returned unreadable JSON (exit code %d).") % exit_code, "error")
		return false
	var payload: Dictionary = parsed
	if not bool(payload.get("ok", false)):
		var error_value: Variant = payload.get("error", {})
		var error_text := str(error_value)
		if typeof(error_value) == TYPE_DICTIONARY:
			error_text = "%s: %s" % [str((error_value as Dictionary).get("code", "error")), str((error_value as Dictionary).get("message", ""))]
		_set_status(_t("创建私有项目失败：%s", "Private project failed: %s") % error_text, "error")
		return false
	var snapshot_value: Variant = payload.get("snapshot", {})
	if typeof(snapshot_value) != TYPE_DICTIONARY:
		_set_status(_t("后端响应缺少快照。", "Backend response lacks a snapshot."), "error")
		return false
	var file := FileAccess.open(current_snapshot_file, FileAccess.WRITE)
	if file == null:
		_set_status(_t("无法写入快照文件：%s", "Cannot write snapshot file: %s") % current_snapshot_file, "error")
		return false
	file.store_string(JSON.stringify(payload))
	file.close()

	var packed: PackedScene = load(MAIN_SCENE)
	if packed == null:
		_set_status(_t("无法加载地图编辑器场景。", "Cannot load the map editor scene."), "error")
		return false
	var editor: Control = packed.instantiate()
	editor.name = "MapEditor"
	editor.set("embedded_in_editor", true)
	editor.set("project_path", current_project)
	editor.set("mcp_dll", str(config["mcp_dll"]))
	editor.set("sdk_path", str(config["sdk"]))
	editor.set("backend_path", str(config["backend"]))
	editor.set("python_bin", str(config["python"]))
	editor.set("snapshot_path", current_snapshot_file)
	editor.set("source_path", str(config["source"]))
	_host.add_child(editor)
	editor.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	main_editor = editor
	_set_status(_t("地图已加载：%d 个物体 | 版本 %d", "Map loaded: %d objects | revision %d") % [
		int(editor.get("object_count")), int(editor.get("revision"))], "ok")
	_log_snapshot_marker(editor)
	if OS.get_environment("GMBT_PLUGIN_ACCEPT") == "1":
		_run_acceptance.call_deferred()
	return true


func _log_snapshot_marker(editor: Control) -> void:
	var marker := {
		"editor_mode": Engine.is_editor_hint(),
		"dock_name": str(name),
		"dock_in_tree": is_inside_tree(),
		"backend": current_config.get("backend", ""),
		"project": current_project,
		"source": current_config.get("source", ""),
		"revision": int(editor.get("revision")),
		"content_hash": str(editor.get("content_hash")),
		"object_count": int(editor.get("object_count")),
		"kind_counts": editor.get("kind_counts"),
		"terrain_status": str(editor.get("terrain_status")),
		"terrain_available": bool(editor.get("terrain_available")),
		"terrain_width": int(editor.get("terrain_width")),
		"terrain_height": int(editor.get("terrain_height")),
		"panels": {
			"projection": bool(editor.get("terrain_mesh_present")),
			"inspector": editor.get("sel_id_label") != null,
			"export": editor.get("export_label") != null,
		},
	}
	print("GMBT_PLUGIN_SNAPSHOT=" + JSON.stringify(marker))


func _wait_frames(count: int) -> void:
	for _i in range(count):
		await get_tree().process_frame


func _find_prop(editor: Control) -> String:
	var objects_value: Variant = editor.get("objects")
	if typeof(objects_value) != TYPE_ARRAY:
		return ""
	for raw in (objects_value as Array):
		if typeof(raw) == TYPE_DICTIONARY and str((raw as Dictionary).get("kind", "")) == "Prop":
			return str((raw as Dictionary).get("id", ""))
	return ""


func _run_acceptance() -> void:
	if _accept_running:
		return
	_accept_running = true
	await _wait_frames(4)
	var editor := main_editor
	if editor == null:
		print("GMBT_PLUGIN_ACCEPT_JSON=" + JSON.stringify({"status": "FAIL", "reason": "no_main_editor"}))
		get_tree().quit(1)
		return
	var prop_id := _find_prop(editor)
	if prop_id == "":
		print("GMBT_PLUGIN_ACCEPT_JSON=" + JSON.stringify({"status": "FAIL", "reason": "no_prop"}))
		get_tree().quit(1)
		return
	editor.call("_select_object", prop_id)
	await _wait_frames(1)
	var hash0 := str(editor.get("content_hash"))
	var revision0 := int(editor.get("revision"))
	var selected_value: Variant = editor.get("selected_object")
	var selected: Dictionary = selected_value if typeof(selected_value) == TYPE_DICTIONARY else {}
	var position0: Dictionary = selected.get("position", {})
	var inspector_fields := {
		"id": str(selected.get("id", "")),
		"kind": str(selected.get("kind", "")),
		"name": str(selected.get("name", "")),
		"has_rotation": typeof(selected.get("rotation", null)) == TYPE_ARRAY,
		"has_scale": typeof(selected.get("scale", null)) == TYPE_ARRAY,
		"has_position": typeof(position0) == TYPE_DICTIONARY,
		"entry_no": selected.get("entry_no", null),
		"menu_entry_no": selected.get("menu_entry_no", null),
	}

	# Preview rejection: zero offset must not mutate canonical state.
	var spin_x: Variant = editor.get("spin_x")
	var spin_y: Variant = editor.get("spin_y")
	var spin_z: Variant = editor.get("spin_z")
	spin_x.set("value", 0.0)
	spin_y.set("value", 0.0)
	spin_z.set("value", 0.0)
	editor.call("_on_commit_pressed")
	await _wait_frames(1)
	var status_value: Variant = editor.get("status_label")
	var zero_status := str(status_value.get("text")) if status_value != null else ""
	var zero_rejected := int(editor.get("revision")) == revision0 and zero_status.contains("no_change")

	# Preview -> commit move through the real Commit Move callback.
	spin_x.set("value", 0.0)
	spin_y.set("value", 5.0)
	spin_z.set("value", 0.0)
	editor.call("_on_commit_pressed")
	await _wait_frames(2)
	var commit_revision := int(editor.get("revision"))
	var validation_value: Variant = editor.get("validation")
	var commit_validation: Dictionary = validation_value if typeof(validation_value) == TYPE_DICTIONARY else {}
	var moved_object_value: Variant = editor.get("selected_object")
	var moved_object: Dictionary = moved_object_value if typeof(moved_object_value) == TYPE_DICTIONARY else {}
	var moved_position: Dictionary = moved_object.get("position", {})
	var moved_by_five := absf(float(moved_position.get("y", 0.0)) - (float(position0.get("y", 0.0)) + 5.0)) <= 1e-4

	# Staged export through the real Export callback.
	editor.call("_on_export_pressed")
	await _wait_frames(2)
	var export_value: Variant = editor.get("last_export")
	var last_export: Dictionary = export_value if typeof(export_value) == TYPE_DICTIONARY else {}
	var staged_path := str(last_export.get("staged_path", ""))

	# Undo through the real Undo callback; content hash returns, revision advances.
	editor.call("_on_undo_pressed")
	await _wait_frames(2)
	var undo_revision := int(editor.get("revision"))
	var undo_hash_restored := str(editor.get("content_hash")) == hash0
	var undo_validation_value: Variant = editor.get("validation")
	var undo_validation: Dictionary = undo_validation_value if typeof(undo_validation_value) == TYPE_DICTIONARY else {}

	var evidence := {
		"status": "PASS",
		"editor_mode": Engine.is_editor_hint(),
		"godot_version": str(Engine.get_version_info().get("string", "")),
		"dock": {
			"name": str(name),
			"in_tree": is_inside_tree(),
			"main_editor_present": main_editor != null,
		},
		"snapshot": {
			"project": current_project,
			"source": str(current_config.get("source", "")),
			"revision": revision0,
			"content_hash": hash0,
			"object_count": int(editor.get("object_count")),
			"kind_counts": editor.get("kind_counts"),
			"terrain_status": str(editor.get("terrain_status")),
			"terrain_width": int(editor.get("terrain_width")),
			"terrain_height": int(editor.get("terrain_height")),
		},
		"inspector": inspector_fields,
		"preview_zero_offset": {
			"rejected": zero_rejected,
			"status": zero_status,
			"revision": revision0,
		},
		"commit": {
			"revision": commit_revision,
			"moved_by_five": moved_by_five,
			"ai_mesh_stale": bool(commit_validation.get("ai_mesh_stale", false)),
			"can_export": bool(commit_validation.get("can_export", false)),
		},
		"export": {
			"validated": bool(last_export.get("validated", false)),
			"staged_path": staged_path,
			"staged_exists": staged_path != "" and FileAccess.file_exists(staged_path),
		},
		"undo": {
			"revision": undo_revision,
			"content_hash_restored": undo_hash_restored,
			"content_hash": str(editor.get("content_hash")),
			"ai_mesh_stale": bool(undo_validation.get("ai_mesh_stale", true)),
		},
	}
	var passed: bool = (
		engine_mode_ok(evidence) and
		bool(evidence["preview_zero_offset"]["rejected"]) and
		commit_revision == revision0 + 1 and
		moved_by_five and
		bool(evidence["commit"]["ai_mesh_stale"]) and
		bool(evidence["export"]["validated"]) and
		bool(evidence["export"]["staged_exists"]) and
		undo_revision == revision0 + 2 and
		undo_hash_restored
	)
	evidence["status"] = "PASS" if passed else "FAIL"
	if not passed:
		evidence["reason"] = "assertion_failed"
	print("GMBT_PLUGIN_ACCEPT_JSON=" + JSON.stringify(evidence))
	await _wait_frames(2)
	get_tree().quit(0 if passed else 1)


func engine_mode_ok(evidence: Dictionary) -> bool:
	return bool(evidence.get("editor_mode", false)) and \
		bool(evidence.get("dock", {}).get("in_tree", false)) and \
		bool(evidence.get("dock", {}).get("main_editor_present", false)) and \
		int(evidence.get("snapshot", {}).get("object_count", 0)) > 0