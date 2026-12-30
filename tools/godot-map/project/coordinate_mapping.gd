extends RefCounted

# Single source of truth for the documented native-to-Godot coordinate mapping.
# Native X/Y are the ground axes, native Z is height, 0.1 world units per native
# unit, row-major SCO rotation acts on scaled native local column vectors, and
# terrain cell spacing is 3.0 native units per cell from origin (0, 0).

const NATIVE_SCALE := 0.1
const TERRAIN_CELL_NATIVE_STEP := 3.0


static func native_position_to_godot(x: float, y: float, z: float) -> Vector3:
	return Vector3(x * NATIVE_SCALE, z * NATIVE_SCALE, y * NATIVE_SCALE)


static func object_position_to_godot(position: Dictionary) -> Vector3:
	return native_position_to_godot(
		float(position.get("x", 0.0)),
		float(position.get("y", 0.0)),
		float(position.get("z", 0.0)))


static func object_basis(rotation_value: Variant, scale_value: Variant) -> Basis:
	var m := [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0]
	if typeof(rotation_value) == TYPE_ARRAY and (rotation_value as Array).size() == 9:
		var rotation: Array = rotation_value
		for i in range(9):
			m[i] = float(rotation[i])
	var sx := 1.0
	var sy := 1.0
	var sz := 1.0
	if typeof(scale_value) == TYPE_ARRAY and (scale_value as Array).size() == 3:
		var scale: Array = scale_value
		sx = float(scale[0])
		sy = float(scale[1])
		sz = float(scale[2])
	var basis := Basis.IDENTITY
	basis.x = Vector3(m[0] * sx, m[6] * sx, m[3] * sx)
	basis.y = Vector3(m[2] * sz, m[8] * sz, m[5] * sz)
	basis.z = Vector3(m[1] * sy, m[7] * sy, m[4] * sy)
	return basis


static func object_transform(item: Dictionary) -> Transform3D:
	var position_value: Variant = item.get("position", item.get("native_position", {}))
	var position: Dictionary = position_value if typeof(position_value) == TYPE_DICTIONARY else {}
	return Transform3D(
		object_basis(item.get("rotation", []), item.get("scale", [])),
		object_position_to_godot(position))


static func terrain_vertex_world(col: int, row: int, elevation: float) -> Vector3:
	return Vector3(
		float(col) * TERRAIN_CELL_NATIVE_STEP * NATIVE_SCALE,
		elevation * NATIVE_SCALE,
		float(row) * TERRAIN_CELL_NATIVE_STEP * NATIVE_SCALE)


static func terrain_cell_world_size() -> float:
	return TERRAIN_CELL_NATIVE_STEP * NATIVE_SCALE