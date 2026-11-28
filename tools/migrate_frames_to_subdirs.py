#!/usr/bin/env python3
"""Move flat frame files into per-video folders and update result JSON paths.

- Never deletes files: frames are moved, result JSONs are backed up first.
- Dry-run by default; pass --apply to execute.
"""
import argparse
import json
import shutil
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STORAGE = ROOT / "storage"
FRAMES = STORAGE / "frames"
RESULTS = STORAGE / "results"


def normalized(raw: str) -> str:
    return raw.replace("\\", "/")


def video_id_from_filename(name: str):
    """Legacy flat files are named <video_id>_frame_<n>_<t>s.jpg."""
    if "_frame_" in name:
        return name.split("_frame_")[0]
    return None


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="move files and rewrite JSON")
    args = parser.parse_args()

    moves = []       # (source, destination)
    rewrites = []    # (result json path, data)
    referenced = set()

    for result_file in sorted(RESULTS.glob("*.json")):
        data = json.loads(result_file.read_text(encoding="utf-8"))
        result = data.get("result", data)
        video_id = result.get("video_id") or data.get("video_id")
        if not video_id:
            continue

        changed = False
        for frame in result.get("frames") or []:
            name = Path(normalized(frame.get("path") or "")).name
            if not name:
                continue
            referenced.add(name)
            source = FRAMES / name
            target = FRAMES / video_id / name
            new_path = f"storage/frames/{video_id}/{name}"

            if target.exists():
                if frame.get("path") != new_path:
                    frame["path"] = new_path
                    changed = True
            elif source.exists():
                moves.append((source, target))
                frame["path"] = new_path
                changed = True

        translated = result.get("translated_subtitle")
        if translated:
            fixed = normalized(translated)
            if fixed.startswith("../storage/"):
                result["translated_subtitle"] = fixed.replace("../storage/", "storage/", 1)
                changed = True

        if changed:
            rewrites.append((result_file, data))

    # Flat files that no result references: classify by filename prefix.
    for path in sorted(FRAMES.iterdir()):
        if not path.is_file() or path.name in referenced:
            continue
        video_id = video_id_from_filename(path.name)
        if not video_id:
            continue
        target = FRAMES / video_id / path.name
        if not target.exists():
            moves.append((path, target))

    flat_count = sum(1 for p in FRAMES.iterdir() if p.is_file())
    print(f"flat frame files : {flat_count}")
    print(f"moves planned    : {len(moves)}")
    print(f"json rewrites    : {len(rewrites)}")
    for source, target in moves[:5]:
        print(f"  move {source.name} -> {target.relative_to(ROOT).as_posix()}")
    if len(moves) > 5:
        print(f"  ... and {len(moves) - 5} more")

    if not args.apply:
        print("dry run only; re-run with --apply to execute")
        return

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup = STORAGE / f"results-backup-{stamp}"
    shutil.copytree(RESULTS, backup)
    print(f"backup created   : {backup.relative_to(ROOT).as_posix()}")

    moved = 0
    for source, target in moves:
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            shutil.move(str(source), str(target))
            moved += 1

    for path, data in rewrites:
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    log = STORAGE / f"frames-migration-{stamp}.log"
    log.write_text(
        "\n".join(f"{s.relative_to(ROOT).as_posix()} -> {d.relative_to(ROOT).as_posix()}" for s, d in moves),
        encoding="utf-8",
    )

    print(f"moved files      : {moved}")
    print(f"results rewritten: {len(rewrites)}")
    print(f"move log         : {log.relative_to(ROOT).as_posix()}")


if __name__ == "__main__":
    main()
