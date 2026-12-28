"""Compare final tag values against the saved library, without scanning the library."""
import json
from collections import defaultdict

from artist_review import canonical, key
from catalog_mp3 import extract_track
from library import default_catalog
from name_hints import candidate


def identity(track):
    return key(canonical(candidate(track, "artist"))), key(candidate(track, "title"))


def find_matches(tracks, library):
    index, batch = defaultdict(list), defaultdict(list)
    for other in library:
        index[identity(other)].append(other)
    for track in tracks:
        key = identity(track)
        if not all(key):
            continue
        batch[key].append(track["path"])
        for other in index.get(key, []):
            duration = other.get("duration_seconds")
            diff = None if duration is None else round(abs(track["duration_seconds"] - duration), 3)
            track.setdefault("library_matches", []).append({
                "path": other["path"], "difference_seconds": diff,
                "album": other.get("album"), "duration_seconds": duration,
                "suggested_fields": [k for k in ("artist", "title") if not track.get(k)],
                "close_duration": diff is not None and diff <= 2,
            })
    return [paths for paths in batch.values() if len(paths) > 1]


def check_final_tracks(root, paths):
    """Check only the final outputs, including their newly assigned pack labels."""
    result = {"checked": False, "matched_tracks": None, "close_tracks": None}
    try:
        tracks = []
        for rel in paths:
            row = extract_track(root / rel, root)
            tracks.append({k: row.get(k) for k in ("path", "artist", "title", "album", "duration_seconds")})
        catalog = default_catalog()
        data = json.loads(catalog.read_text(encoding="utf-8")) if catalog else None
        result["batch_matches"] = find_matches(tracks, data["tracks"] if data is not None else [])
        if data is None:
            result["warning"] = "No current catalog.json. Library duplicates are unknown."
            return result
        matches = [t for t in tracks if t.get("library_matches")]
        close = sum(any(m["close_duration"] for m in t["library_matches"]) for t in matches)
        result.update(checked=True, generated_at=data.get("generated_at"), matched_tracks=len(matches),
                      close_tracks=close, matches=matches)
    except Exception as exc:
        result["warning"] = f"Could not check the saved catalogue: {exc}"
    return result
