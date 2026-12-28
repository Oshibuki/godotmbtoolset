@tool
extends EditorPlugin

var previous := {}


func _process(_delta: float) -> void:
	var scene := EditorInterface.get_edited_scene_root()
	if scene == null or scene.scene_file_path != "res://Main.tscn":
		return
	var wall := scene.get_node_or_null("Wall") as Node3D
	if wall == null:
		return
	# Tag the pending projection in memory. Never repair the revision on load.
	if wall.position == Vector3(2, 0, 0) and scene.get_meta("scene_revision") == 7:
		scene.set_meta("scene_revision", 8)
	var state := {
		"pid": OS.get_process_id(),
		"scene_revision": scene.get_meta("scene_revision"),
		"object_id": wall.get_meta("object_id"),
		"position": [wall.position.x, wall.position.y, wall.position.z],
	}
	if state == previous:
		return
	previous = state
	var file := FileAccess.open("/out/editor-states.jsonl", FileAccess.READ_WRITE)
	file.seek_end()
	file.store_line(JSON.stringify(state))
	file.close()
