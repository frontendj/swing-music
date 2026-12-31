"""Compare incoming and final tracks against the saved library without rescanning it."""
import hashlib
import json
import re
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from artist_review import canonical, key
from catalog_mp3 import extract_track
from library import ROOT, atomic_writer, default_catalog, load_config, write_json
from name_hints import DATE_PREFIX, GENERIC, candidate
from processed import DECISIONS, PICKS, WORK_FILE, metadata_folder, is_review_folder, marker, release_dir
from review_html import render


MAX_COMPARISON_SECONDS = 20


def identity(track):
    return key(canonical(candidate(track, "artist"))), key(candidate(track, "title"))


def filename(track):
    stem = Path(track.get("filename") or track["path"]).stem
    stem = re.sub(r"^\s*\d{1,3}(?:\s+-\s+|[.)]\s*)", "", stem)
    name = key(stem)
    return "" if re.fullmatch(r"(?:track[ _-]*)?\d*|untitled|unknown", name) else name


def album_keys(track):
    directory = release_dir(track["path"])
    folder_album = directory.name if directory.parent.name else ""
    album = key(DATE_PREFIX.sub("", track.get("album") or folder_album))
    if not album or album in GENERIC or album == "unknown album":
        return set()
    artists = (track.get("artist"), track.get("album_artist"), directory.parent.name)
    return {(key(canonical(name)), album) for name in artists if name and key(name) not in GENERIC}


def library_size(track, folder):
    if track.get("size_bytes") is not None:
        return track["size_bytes"], "catalog"
    # Legacy snapshots lack sizes. Only stat individual candidates under the configured root.
    if folder:
        rel = Path(track["path"])
        try:
            path = folder / rel
            if not rel.is_absolute() and ".." not in rel.parts and path.resolve() == path and path.is_file():
                return path.stat().st_size, "file"
        except (OSError, RuntimeError):
            pass
    return None, None


def find_matches(tracks, library, *, final=False, folder=None):
    tags, names, sizes, batch = (defaultdict(list) for _ in range(4))
    for i, other in enumerate(library):
        tags[identity(other)].append(i)
        if final:
            if name := filename(other):
                names[name].append(i)
            if other.get("size_bytes"):
                sizes[other["size_bytes"]].append(i)

    for track in tracks:
        pair = identity(track)
        indices = set()
        if all(pair):
            batch[pair].append(track["path"])
            indices.update(tags[pair])
        if final:
            indices.update(names[filename(track)])
            indices.update(sizes[track["size_bytes"]])
        for i in sorted(indices):
            other = library[i]
            duration = other.get("duration_seconds")
            diff = None if duration is None else round(abs(track["duration_seconds"] - duration), 3)
            if diff is not None and diff > MAX_COMPARISON_SECONDS:
                continue
            close = diff is not None and diff <= 2
            match = {"path": other["path"], "difference_seconds": diff,
                     "album": other.get("album"), "duration_seconds": duration,
                     "suggested_fields": [k for k in ("artist", "title") if not track.get(k)],
                     "close_duration": close}
            if final:
                evidence = []
                if all(pair) and pair == identity(other):
                    evidence.append("artist_title")
                if filename(track) and filename(track) == filename(other):
                    evidence.append("filename")
                size, origin = library_size(other, folder)
                if not evidence and not (size == track["size_bytes"] and close):
                    continue
                if size == track["size_bytes"]:
                    evidence.append("size")
                if close:
                    evidence.append("duration")
                if album_keys(other) & album_keys(track):
                    evidence.append("album")
                delta = abs(size - track["size_bytes"]) if size is not None else None
                match.update(evidence=evidence, size_bytes=size, size_source=origin, difference_bytes=delta,
                             artist=other.get("artist"), title=other.get("title"), bpm=other.get("bpm"))
            track.setdefault("library_matches", []).append(match)
        if final:
            track["library_matches"].sort(key=lambda m: (
                "artist_title" not in m["evidence"] and "filename" not in m["evidence"],
                not m["close_duration"], m["difference_seconds"] if m["difference_seconds"] is not None else float("inf")))
    return [paths for paths in batch.values() if len(paths) > 1]


def album_results(tracks, library):
    releases, indexed = defaultdict(list), defaultdict(set)
    for song in tracks:
        releases[str(release_dir(song["path"]))].append(song)
    for other in library:
        for label in album_keys(other):
            indexed[label].add(other["path"])
    for path, songs in releases.items():
        candidates = set()
        used = set()
        for song in songs:
            for label in album_keys(song):
                candidates.update(indexed[label])
            # Never count the same library file twice toward a complete release.
            same = [m for m in song["library_matches"] if "album" in m["evidence"]
                    and ("artist_title" in m["evidence"] or "filename" in m["evidence"])]
            for match in sorted(same, key=lambda m: not m["close_duration"]):
                if match["path"] not in used:
                    used.add(match["path"])
                    break
        status = ("all_tracks_matched" if len(used) == len(songs) else "partial" if used
                  else "album_name_only" if candidates else "no_album_match")
        yield {"path": path, "status": status, "tracks": len(songs),
               "matched_tracks": sum(bool(t["library_matches"]) for t in songs),
               "same_album_tracks": len(used), "library_album_paths": sorted(candidates)}


def compare(root, paths):
    result = {"checked": False, "matched_tracks": None, "close_tracks": None, "albums": [],
              "album_alerts": [], "tracks": [], "read_errors": []}
    tracks = result["tracks"]
    for rel in paths:
        try:
            row = extract_track(root / rel, root)
            track = {k: row.get(k) for k in ("path", "artist", "title", "album", "album_artist",
                                              "track", "year", "bpm", "genre", "composer", "duration_seconds")}
            track.update(size_bytes=(root / rel).stat().st_size, library_matches=[])
            tracks.append(track)
        except Exception as exc:
            result["read_errors"].append({"path": str(rel), "error": str(exc)})
    try:
        catalog = default_catalog()
        data = json.loads(catalog.read_text(encoding="utf-8")) if catalog else None
        library = data["tracks"] if data is not None else []
        if not isinstance(library, list) or any(not isinstance(t, dict) or not t.get("path") for t in library):
            raise ValueError("Expected a list of tracks with paths")
        folder = load_config().get("library")
        result["batch_matches"] = find_matches(tracks, library, final=True,
                                                folder=Path(folder) if folder else None)
        if data is None:
            result["warning"] = "No current catalog.json. Library duplicates are unknown."
            return result
        albums = list(album_results(tracks, library))
        result.update(checked=True, generated_at=data.get("generated_at"),
                      matched_tracks=sum(bool(t["library_matches"]) for t in tracks),
                      close_tracks=sum(any(m["close_duration"] for m in t["library_matches"]) for t in tracks),
                      catalog_tracks=len(library), catalog_sizes=sum("size_bytes" in t for t in library),
                      albums=albums, album_alerts=[a["path"] for a in albums if a["status"] != "no_album_match"])
    except Exception as exc:
        result["warning"] = f"Could not check the saved catalogue: {exc}"
    return result


def summary(report):
    compact = {k: v for k, v in report.items() if k != "tracks"}
    compact.setdefault("track_count", len(report["tracks"]))
    compact["matches"] = [t for t in report["tracks"] if t["library_matches"]]
    return compact


def check_final_tracks(root, paths):
    return summary(compare(root, paths))


def review_audio_hash(root, track):
    """Bind edits to the audio after the ID3 block, which survives our tag changes."""
    genre = track.get("genre") or ""
    if not root or not re.fullmatch(r"pack_(?:0[1-9]|1[0-2])\.\d{2}", genre):
        return None
    path = root / track["path"]
    try:
        if not path.is_relative_to(root) or path.resolve() != path or path.suffix.lower() != ".mp3":
            return None
        with path.open("rb") as stream:
            header = stream.read(10)
            if len(header) != 10 or header[:6] != b"ID3\x04\0\0" or max(header[6:]) >= 128:
                return None
            size = sum(b << (7 * i) for i, b in enumerate(reversed(header[6:])))
            stream.seek(size, 1)
            digest = hashlib.sha256()
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
    except (OSError, RuntimeError):
        return None
    return digest.hexdigest()


def read_decisions(root):
    path = metadata_folder(root) / DECISIONS
    if path.is_symlink():
        raise ValueError("Unexpected link for swing-decisions.json")
    if not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("version") != 1 or not isinstance(data.get("tracks"), dict):
        raise ValueError("Unknown swing-decisions.json format")
    return data["tracks"]


def attach_decisions(root, report):
    """Import only decisions bound to this path and recording in the working folder."""
    if root.name != PICKS and not is_review_folder(root):
        return
    try:
        config = load_config()
        protected = [Path(config[k]).resolve() for k in ("library", "archive") if config.get(k)]
        if any(root.is_relative_to(p) or p.is_relative_to(root) for p in protected):
            return
    except (ValueError, OSError, RuntimeError):
        return

    choices = {}
    try:
        choices = read_decisions(root)
    except (OSError, ValueError) as exc:
        report["decision_warning"] = f"Could not read swing-decisions.json. {exc}"

    for track in report["tracks"]:
        digest = review_audio_hash(root, track)
        if not digest:
            continue
        track.update(audio_hash=digest, decision="undecided")
        saved = choices.get(track["path"])
        if (isinstance(saved, dict) and saved.get("audio_hash") == digest
                and saved.get("decision") in ("accepted", "rejected")):
            track["decision"] = saved["decision"]
        if re.fullmatch(r"wow_\d{2}", track.get("composer") or ""):
            track["decision"] = "accepted"


def save_review(root):
    """Refresh a single report across tag cards. Never repeat tagging to retry a lookup."""
    root = root.expanduser().resolve()
    if not root.is_dir():
        raise ValueError("Choose a review folder")
    receipt = metadata_folder(root) / WORK_FILE
    if receipt.is_symlink():
        raise ValueError("Unexpected link for working folder record")
    pending = json.loads(receipt.read_text(encoding="utf-8"))["pending"] if receipt.is_file() else {}
    paths = [p.relative_to(root) for p in sorted(root.rglob("*"))
             if p.suffix.lower() == ".mp3" and not any(s.startswith(".") for s in p.relative_to(root).parts)
             and not p.is_symlink() and p.is_file()
             and p.relative_to(root).as_posix() not in pending and marker(p)]
    report = compare(root, paths)
    attach_decisions(root, report)
    report.update(source=str(root), reviewed_at=datetime.now(timezone.utc).isoformat(),
                  track_count=len(paths), pending_tracks=len(pending))
    directory = ROOT / "reports"
    if directory.is_symlink() or directory.is_relative_to(root):
        raise ValueError("Keep reports outside the music folder")
    directory.mkdir(exist_ok=True)
    suffix = hashlib.sha256(str(root).encode()).hexdigest()[:10]
    output = directory / f"{root.name}-{suffix}.json"
    write_json(output, report)
    result = dict(summary(report), report=str(output))
    html_file = output.with_suffix(".html")
    try:
        with atomic_writer(html_file) as stream:
            stream.write(render(report))
        result["html_report"] = str(html_file)
    except Exception as exc:
        # The JSON is already saved. Do not retry a successful tag action.
        result["html_warning"] = f"Could not create the HTML report: {exc}"
    return result
