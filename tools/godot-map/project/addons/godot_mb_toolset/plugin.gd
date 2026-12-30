@tool
extends EditorPlugin

# Production editor entry point: registers the docked map editor panel.
# The dock owns only presentation; canonical state stays in MapCore over MCP.

const MapDock = preload("res://addons/godot_mb_toolset/map_dock.gd")

var dock: Control = null


func _enter_tree() -> void:
	if dock == null:
		dock = MapDock.new()
		dock.name = "GodotMBToolset"
	add_control_to_dock(DOCK_SLOT_LEFT_UR, dock)
	print("GMBT_PLUGIN_ENTERED name=GodotMBToolset editor=%s" % str(Engine.is_editor_hint()))


func _exit_tree() -> void:
	if dock != null:
		remove_control_from_docks(dock)
		dock.queue_free()
		dock = null
	print("GMBT_PLUGIN_EXITED")