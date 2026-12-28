"""Print one compact record per credit group from a music folder or inspection JSON."""

import argparse
import json
import subprocess
import sys
from pathlib import Path


def read_source(source, catalog, no_catalog, parser):
    if source.is_dir():
        repo = Path(__file__).resolve().parents[4]
        python = repo / ".venv" / "bin" / "python"
        cmd = [python if python.is_file() else sys.executable,
               repo / "swing.py", "inspect", source.resolve()]
        if catalog:
            cmd.extend(["--catalog", catalog.expanduser().resolve()])
        if no_catalog:
            cmd.append("--no-catalog")
        result = subprocess.run(cmd, stdout=subprocess.PIPE)
        if result.returncode:
            raise SystemExit(result.returncode)
        return json.loads(result.stdout)
    if catalog or no_catalog:
        parser.error("--catalog is for a music folder. An existing report contains its own comparisons.")
    try:
        return json.loads(source.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        parser.error(f"Expected a music folder or inspection JSON: {exc}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Music folder or inspection JSON")
    parser.add_argument("path_filter", nargs="?", default="")
    reference = parser.add_mutually_exclusive_group()
    reference.add_argument("--catalog", type=Path, help="Use this DJ catalogue for a folder scan")
    reference.add_argument("--no-catalog", action="store_true", help="Skip the default artist lookup")
    args = parser.parse_args()
    data = read_source(args.source.expanduser(), args.catalog, args.no_catalog, parser)
    if not isinstance(data, dict) or "artist_review" not in data or "tracks" not in data:
        parser.error("Provide a music folder or an inspection report with artist evidence")

    if "skipped" not in data:
        parser.error("This report predates the processed-release check. Inspect the folder again.")

    if "artist_catalog_checked" not in data:
        parser.error("This report predates main artist lookup. Inspect the folder again.")

    tracks = {t["path"]: t for t in data["tracks"]}
    for group in data["artist_review"]:
        paths = [p for p in group["paths"] if args.path_filter.casefold() in p.casefold()]
        if not paths:
            continue
        numbers = []
        for path in paths:
            track = tracks[path]
            hint = track.get("suggestions", {}).get("track", {})
            number = track.get("track") or hint.get("value", "")
            numbers.append(number.split("/")[0])
        print(json.dumps({
            "folder": str(Path(paths[0]).parent),
            "track_numbers": numbers,
            "example": Path(paths[0]).name,
            **{k: v for k, v in group.items() if k != "paths"},
        }, ensure_ascii=False))


if __name__ == "__main__":
    main()
