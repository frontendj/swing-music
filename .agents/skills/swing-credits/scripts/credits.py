"""Print one compact record per credit group from an inspection JSON."""

import argparse
import json
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("report", type=Path)
parser.add_argument("path_filter", nargs="?", default="")
args = parser.parse_args()
data = json.loads(args.report.read_text(encoding="utf-8"))
if "artist_review" not in data:
    parser.error("Run swing inspect again to include artist evidence")

tracks = {t["path"]: t for t in data["tracks"]}
for group in data["artist_review"]:
    paths = [p for p in group["paths"] if args.path_filter.casefold() in p.casefold()]
    if not paths:
        continue
    print(json.dumps({
        "folder": str(Path(paths[0]).parent),
        "track_numbers": [tracks[p].get("track", "").split("/")[0] for p in paths],
        "example": Path(paths[0]).name,
        "evidence": group["evidence"],
        "library_artists": group["library_artists"],
    }, ensure_ascii=False))
