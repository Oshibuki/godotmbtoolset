#!/usr/bin/env bash
# Capture grouped visual evidence in an isolated Godot/Xvfb process and replay adversarial cases.
set -euo pipefail
src=$(cd "$(dirname "$0")" && pwd)
cd "${GMBT_CACHE:-"$HOME/.cache/godotmbtoolset/spike-451"}"
dest=$(mktemp -d "$PWD/visual.XXXXXXXX")
echo "$dest"
mkdir -p "$dest/project" "$dest/evidence"
cat > "$dest/project/project.godot" <<'EOF'
config_version=5

[application]
config/name="GroupedVisualEvidence"
run/main_scene="res://visual_evidence.tscn"

[display]
window/size/viewport_width=640
window/size/viewport_height=360
window/size/window_width_override=640
window/size/window_height_override=360

[rendering]
renderer/rendering_method="gl_compatibility"
renderer/rendering_method.mobile="gl_compatibility"
EOF
cp "$src/visual_evidence.gd" "$dest/project/"
cat > "$dest/project/visual_evidence.tscn" <<'EOF'
[gd_scene load_steps=2 format=3]

[ext_resource type="Script" path="res://visual_evidence.gd" id="1_script"]

[node name="VisualEvidence" type="Node3D"]
script = ExtResource("1_script")
EOF
sandbox=(bwrap --unshare-all --hostname visual-spike --new-session --die-with-parent --clearenv
    --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64
    --ro-bind /etc/alternatives /etc/alternatives --ro-bind /etc/fonts /etc/fonts
    --ro-bind /etc/hosts /etc/hosts --ro-bind /etc/ld.so.cache /etc/ld.so.cache
    --dev /dev --proc /proc --perms 1777 --tmpfs /tmp --dir /home/test
    --setenv HOME /home/test --setenv LANG C.UTF-8 --setenv LIBGL_ALWAYS_SOFTWARE 1)
timeout 90 "${sandbox[@]}" --bind "$dest/project" /project --bind "$dest/evidence" /evidence \
    --ro-bind "$PWD/engine" /engine --ro-bind "$PWD/sdk" /sdk \
    --setenv PATH /sdk:/usr/bin --setenv DOTNET_ROOT /sdk --chdir /project \
    xvfb-run -a -s "-screen 0 640x360x24" bash -ec '
        godot=(/engine/*/Godot_v*)
        exec "${godot[0]}" --path /project --audio-driver Dummy
    ' > "$dest/godot.log" 2>&1
test -f "$dest/evidence/complete"
python3 "$src/visual_evidence.py" "$dest/evidence" > "$dest/check.json"
for kind in stale-revision missing-id occlusion bad-png; do
    cp -a "$dest/evidence" "$dest/$kind"
    python3 "$src/visual_evidence.py" "$dest/$kind" --tamper "$kind"
    if python3 "$src/visual_evidence.py" "$dest/$kind" > "$dest/$kind.out" 2>&1; then
        echo "visual tamper accepted: $kind" >&2
        exit 1
    fi
    printf 'VISUAL rejected %s: ' "$kind"
    sed -n 's/^visual evidence check failed: //p' "$dest/$kind.out"
done
python3 - <<'PY' "$dest"
import json, sys
from pathlib import Path
directory = Path(sys.argv[1])
evidence = json.loads((directory / "evidence/evidence.json").read_text())
print(json.dumps({
    "directory": str(directory),
    "group_id": evidence["group_id"],
    "scene_revision": evidence["scene_revision"],
    "frames": [frame["name"] for frame in evidence["frames"]],
    "negative_cases": ["stale-revision", "missing-id", "occlusion", "bad-png"],
}, indent=2))
PY
