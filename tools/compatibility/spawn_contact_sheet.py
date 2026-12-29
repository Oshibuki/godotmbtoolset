"""Build labeled review contact sheets and a review template from a captured run."""

import argparse
import hashlib
import json
import math
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def candidate_shots(manifest):
    shots = {}
    for event in manifest.get("executed_actions", []):
        step = event.get("step", {})
        if not isinstance(step, dict) or "shot" not in step:
            continue
        label = re.sub(r"[^A-Za-z0-9_.-]", "_", str(step["shot"]))
        name = f"shot_{label}.png"
        if step.get("spawn_candidate") is True and event.get("result") == name:
            shots[name] = float(event.get("elapsed", 0.0))
    return shots


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, help="captured run directory containing evidence/")
    parser.add_argument("--out-dir", type=Path, help="output directory (default: run root)")
    parser.add_argument("--columns", type=int, default=3)
    args = parser.parse_args()
    evidence = args.run / "evidence"
    manifest_path = evidence / "manifest.json"
    manifest = json.loads(manifest_path.read_text())
    out = args.out_dir or args.run
    out.mkdir(parents=True, exist_ok=True)
    shots = candidate_shots(manifest)
    if not shots:
        raise SystemExit("no spawn_candidate screenshots found")

    font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    try:
        font = ImageFont.truetype(font_path, 22)
    except OSError:
        font = ImageFont.load_default()
    names = sorted(shots, key=lambda name: (shots[name], name))
    columns = max(1, args.columns)
    tile_w, tile_h, label_h = 512, 384, 32
    sheet_rows = 4
    sheets = []
    for sheet_index in range(0, len(names), columns * sheet_rows):
        batch = names[sheet_index:sheet_index + columns * sheet_rows]
        rows = math.ceil(len(batch) / columns)
        canvas = Image.new("RGB", (columns * tile_w, rows * (tile_h + label_h)), (20, 20, 20))
        draw = ImageDraw.Draw(canvas)
        for index, name in enumerate(batch):
            row, column = divmod(index, columns)
            image = Image.open(evidence / name).convert("RGB").resize((tile_w, tile_h))
            x, y = column * tile_w, row * (tile_h + label_h)
            canvas.paste(image, (x, y + label_h))
            draw.text((x + 8, y + 5), f"{name}  t={shots[name]}s", fill=(255, 255, 255), font=font)
        path = out / f"contact-{sheet_index // (columns * sheet_rows) + 1}.jpg"
        canvas.save(path, quality=88)
        sheets.append(path)

    candidate_list = [
        {"shot": name, "elapsed": shots[name], "sha256": manifest["files"][name]}
        for name in names
    ]
    (out / "candidate-shots.json").write_text(json.dumps({
        "run_directory": str(args.run),
        "run_id": manifest.get("run_id"),
        "scene_revision": manifest.get("scene_revision"),
        "scene_sha256": manifest.get("scene_sha256"),
        "manifest_sha256": digest(manifest_path),
        "shots": candidate_list,
    }, indent=2) + "\n")
    template = {
        "manifest_sha256": digest(manifest_path),
        "scene_revision": manifest.get("scene_revision"),
        "scene_sha256": manifest.get("scene_sha256"),
        "teams": {
            "1": {"actor": "", "observation": "", "shot": "", "sha256": ""},
            "2": {"actor": "", "observation": "", "shot": "", "sha256": ""},
        },
    }
    (out / "review.template.json").write_text(json.dumps(template, indent=2) + "\n")
    for path in sheets:
        print(path)


if __name__ == "__main__":
    main()
