"""Inspect a batch of music without changing the source files."""

import argparse
import filecmp
import json
import re
import shutil
import subprocess
import sys
import unicodedata
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from mutagen import File, MutagenError
from mutagen.mp3 import MP3, EasyMP3

from catalog_mp3 import extract_track
from name_hints import suggest_tags

AUDIO = set("mp3 flac wav wave aif aiff m4a m4b mp4 aac ogg oga opus wma ape wv mpc alac tta dsf dff ac3".split())
FIELDS = ("artist", "title", "album", "track")


def read_track(path, root):
    is_mp3 = path.suffix.lower() == ".mp3"
    try:
        audio = File(path, easy=not is_mp3)
    except MutagenError as original:
        # An extension such as .flac can outweigh MPEG frames in format detection.
        if is_mp3:
            raise
        try:
            audio = MP3(path)
        except MutagenError:
            raise original
    if audio is None or not getattr(audio.info, "length", 0):
        raise ValueError("Unknown or unreadable audio format")
    if isinstance(audio, MP3) and audio.info.layer == 3:
        if not is_mp3:
            # Require reliable MPEG frame headers and read native ID3 fields.
            if audio.info.sketchy:
                raise ValueError("Uncertain MPEG audio format")
            if isinstance(audio, EasyMP3):
                audio = MP3(path)
        raw = extract_track(path, root, audio=audio)
        fields = (*FIELDS, "year", "disc", "track_total", "genre", "composer",
                  "duration_seconds", "chapters", "comment")
        return {"detected_format": "mp3", **{k: raw[k] for k in fields if k in raw}}

    tags = audio.tags or {}
    track = {"duration_seconds": round(audio.info.length, 3)}
    chapters = getattr(audio, "chapters", None)
    if chapters:
        track["chapters"] = len(chapters)
    for key, aliases in {
        "artist": ("artist", "TPE1", "Author"), "title": ("title", "TIT2", "Title"),
        "album": ("album", "TALB", "WM/AlbumTitle"),
        "track": ("tracknumber", "TRCK", "WM/TrackNumber"),
        "disc": ("discnumber", "TPOS"), "year": ("date", "TDRC"),
    }.items():
        for alias in aliases:
            value = tags.get(alias)
            if value:
                track[key] = str(value[0] if isinstance(value, list) else value).strip()
                break
    return track


def normal(text):
    return unicodedata.normalize("NFC", text).casefold()


def apply_cues(root, tracks, sidecars):
    images = {normal(t["path"]): t for t in tracks}
    warnings = []
    for cue in sidecars:
        if not cue.lower().endswith(".cue"):
            continue
        counts = Counter()
        current = None
        try:
            lines = (root / cue).read_text(encoding="utf-8-sig", errors="replace").splitlines()
        except OSError as exc:
            warnings.append(f"{cue}: {exc}")
            continue
        for line in lines:
            match = re.match(r'^\s*FILE\s+(.+?)\s+\S+\s*$', line, re.I)
            if match:
                name = match[1].strip('"').replace("\\", "/")
                current = normal((Path(cue).parent / name).as_posix())
            elif current and re.match(r"^\s*TRACK\s+\d+\s+AUDIO\b", line, re.I):
                counts[current] += 1
        if not counts or counts.keys() - images.keys():
            warnings.append(f"{cue}: check audio references and track markers")
        for key, count in counts.items():
            item = images.get(key)
            if item and count > 1 and "error" not in item:
                item.update(route="split", cue=cue, cue_tracks=count)
    return warnings


def inspect_folder(root):
    tracks, sidecars = [], []
    formats = Counter()
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.name.startswith(("._", ".DS_Store")):
            continue
        rel = path.relative_to(root).as_posix()
        fmt = path.suffix.lower().lstrip(".")
        if fmt not in AUDIO:
            sidecars.append(rel)
            continue
        formats[fmt] += 1
        item = {"path": rel, "route": "update" if fmt == "mp3" else "convert"}
        tracks.append(item)
        try:
            item.update(read_track(path, root))
        except Exception as exc:
            item.update(route="review", error=str(exc))
            continue
        if item.get("detected_format") == "mp3" and fmt != "mp3":
            item.update(route="review", reason="extension_mismatch", extension_mismatch=True)
        if item.get("chapters", 0) > 1:
            item["route"] = "split"
        genre = item.get("genre", "")
        if re.fullmatch(r"pack_(?:0[1-9]|1[012])\.\d\d", genre):
            item["pack"] = genre
        loose = "different" in {normal(s) for s in (Path(root.name) / rel).parent.parts}
        required = ("artist", "title") if loose else FIELDS
        item["missing"] = [k for k in required if not item.get(k)]
    warnings = apply_cues(root, tracks, sidecars)
    for item in tracks:
        if item.get("duration_seconds", 0) >= 30 * 60 and item["route"] != "split":
            item.update(route="review", reason="long_recording")
        if "error" not in item and item["route"] != "split" and item.get("reason") != "long_recording":
            suggest_tags(root.name, Path(item["path"]), item)
    return {"source": root.name, "warnings": warnings, "formats": formats, "tracks": tracks, "sidecars": sidecars}


def candidate(track, key):
    return track.get(key) or track.get("suggestions", {}).get(key, {}).get("value", "")


def numbering(disc, tracks):
    numbers, totals = Counter(), set()
    for t in tracks:
        number, _, total = candidate(t, "track").partition("/")
        total = total or t.get("track_total", "")
        if re.fullmatch(r"\d{1,4}", number):
            numbers[int(number)] += 1
        if re.fullmatch(r"\d{1,4}", total):
            totals.add(int(total))
    end = max(totals or numbers or [0])
    missing = sorted(set(range(1, end + 1)) - numbers.keys())
    repeats = sorted(n for n, count in numbers.items() if count > 1)
    if missing or repeats or len(totals) > 1 or any(n > end or n == 0 for n in numbers):
        return {"disc": disc, "missing": missing, "repeated": repeats, "totals": sorted(totals)}


def group_releases(root, tracks):
    groups = defaultdict(list)
    for item in tracks:
        folder = Path(item["path"]).parent
        disc_dir = re.fullmatch(r"(?:cd|disc|disk)[ _-]*0*(\d+)", folder.name, re.I)
        release = folder.parent if disc_dir else folder
        disc = disc_dir[1] if disc_dir else item.get("disc", "1").split("/")[0]
        groups[release].append((disc, item))
    releases = []
    for path, entries in sorted(groups.items()):
        discs = defaultdict(list)
        for disc, item in entries:
            discs[disc].append(item)
        names = {normal(part) for part in (Path(root.name) / path).parts}
        kind = "album"
        if "different" in names:
            kind = "loose"
        elif "various artists" in names:
            kind = "compilation"
        elif len({t.get("album") for _, t in entries if t.get("album")}) > 1:
            kind = "mixed"
        issues = []
        if kind in ("album", "compilation"):
            for disc, songs in discs.items():
                if issue := numbering(disc, songs):
                    issues.append(issue)
        releases.append({"path": path.as_posix(), "kind": kind, "tracks": len(entries),
                         "routes": Counter(t["route"] for _, t in entries),
                         "discs": len(discs), "numbering": issues})
    return releases


def check_decode(root, tracks):
    def decode(item):
        path = root / item["path"]
        cmd = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist", "file"]
        for options in ([], ["-f", "mp3"]):
            result = subprocess.run(
                [*cmd, *options, "-i", str(path), "-map", "0:a:0", "-f", "null", "-"],
                stderr=subprocess.PIPE,
            )
            if result.returncode == 0 and not result.stderr:
                item["decode"] = "ok" if not options else "requires_mp3_hint"
                if options:
                    item.update(route="review", reason="format_detection")
                return
            if item.get("detected_format") != "mp3" and path.suffix.lower() != ".mp3":
                break
        message = result.stderr.decode(errors="replace").replace(str(path), item["path"])
        item.update(route="review", decode="failed", decode_error=message[:400])

    with ThreadPoolExecutor(max_workers=4) as pool:
        for i, _ in enumerate(pool.map(decode, tracks), 1):
            if i % 250 == 0:
                print(f"Decoded {i}/{len(tracks)}", file=sys.stderr)


def check_archive(root, archive, tracks):
    for item in tracks:
        path = item["path"]
        other = archive / path
        try:
            if not other.exists():
                item["archive"] = "absent"
            elif filecmp.cmp(root / path, other, shallow=False):
                item["archive"] = "identical"
                if item["route"] == "update" and "pack" in item:
                    item["route"] = "archived"
            else:
                item["archive"] = "different"
        except OSError as exc:
            item.update(archive="error", archive_error=str(exc))


def identity(track):
    return tuple(" ".join(normal(candidate(track, k)).split()) for k in ("artist", "title"))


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
                "suggested_fields": [k for k in ("artist", "title") if not track.get(k)],
                "close_duration": diff is not None and diff <= 2,
            })
    return [paths for paths in batch.values() if len(paths) > 1]


def artist_review(tracks, library):
    """Group evidence for a human decision. A library count is not a vote."""
    history = defaultdict(Counter)
    for record in library:
        if not record.get("artist"):
            continue
        credits = {normal(record[k]) for k in ("comment", "original_artist") if record.get(k)}
        for credit in credits:
            history[credit][record["artist"]] += 1

    groups = {}
    for item in tracks:
        evidence = item.pop("artist_evidence", None)
        if evidence is None or item["route"] == "archived":
            continue
        # Never pool tracks with no artist evidence across unrelated releases.
        key = (Path(item["path"]).parent, tuple(evidence.items()))
        if key not in groups:
            credit = evidence.get("folder_credit") or evidence.get("tag") or evidence.get("filename")
            groups[key] = {
                "evidence": evidence, "paths": [],
                "library_artists": history.get(normal(credit or ""), {}),
            }
        groups[key]["paths"].append(item["path"])
    return list(groups.values())


def summarise(report):
    tracks = report["tracks"]
    return {
        "releases": Counter(r["kind"] for r in report["releases"]),
        "numbering_issues": sum(bool(r["numbering"]) for r in report["releases"]),
        "batch_match_groups": len(report["batch_matches"]),
        "extension_mismatches": sum(bool(t.get("extension_mismatch")) for t in tracks),
        "read_errors": sum("error" in t for t in tracks),
        "files": len(tracks),
        "decode": Counter(t["decode"] for t in tracks if "decode" in t),
        "without_year": sum("year" not in t and "error" not in t for t in tracks),
        "library_matches": sum("library_matches" in t for t in tracks),
        "close_library_matches": sum(any(m["close_duration"] for m in t.get("library_matches", []))
                                     for t in tracks),
        "routes": Counter(t["route"] for t in tracks),
        "artist_review_groups": len(report["artist_review"]),
        "name_conflicts": sum("name_conflicts" in t for t in tracks),
        "suggested": Counter(k for t in tracks for k in t.get("suggestions", {})),
        "missing": Counter(field for t in tracks for field in t.get("missing", [])),
        "packs": Counter(t["pack"] for t in tracks if "pack" in t),
        "archive": Counter(t["archive"] for t in tracks if "archive" in t),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inspect = parser.add_subparsers(required=True).add_parser("inspect")
    inspect.add_argument("folder", type=Path)
    inspect.add_argument("--archive", type=Path, help="Compare audio bytes at matching relative paths")
    inspect.add_argument("--catalog", type=Path, help="Reference library JSON from catalog_mp3.py")
    inspect.add_argument("--out", type=Path, help="New JSON report outside the music folders (default: stdout)")
    inspect.add_argument("--decode", action="store_true", help="Check full audio streams with FFmpeg")
    args = parser.parse_args()
    if args.decode and not shutil.which("ffmpeg"):
        parser.error("--decode requires ffmpeg on PATH")
    root = args.folder.expanduser().resolve()
    if not root.is_dir():
        parser.error("Choose a music folder")
    archive = args.archive.expanduser().resolve() if args.archive else None
    if archive and (not archive.is_dir() or root.is_relative_to(archive) or archive.is_relative_to(root)):
        parser.error("Choose a separate archive directory")
    out = args.out.expanduser().resolve() if args.out else None
    if out and (out.exists() or out.suffix.lower() != ".json" or out.is_relative_to(root)
                or (archive and out.is_relative_to(archive))):
        parser.error("Choose a new JSON file outside the source and archive")
    library = []
    if args.catalog:
        try:
            library = json.loads(args.catalog.expanduser().read_text(encoding="utf-8"))["tracks"]
            if not isinstance(library, list) or not all(isinstance(t, dict) and t.get("path") for t in library):
                raise ValueError("expected a list of tracks with paths")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            parser.error(f"Invalid catalogue: {exc}")
    report = inspect_folder(root)
    report["batch_matches"] = find_matches(report["tracks"], library)
    if args.decode:
        check_decode(root, report["tracks"])
    if archive:
        check_archive(root, archive, report["tracks"])
    report["releases"] = group_releases(root, report["tracks"])
    report["artist_review"] = artist_review(report["tracks"], library)
    report["summary"] = summarise(report)
    content = json.dumps(report, ensure_ascii=False, indent=2)
    if out:
        try:
            out.parent.mkdir(parents=True, exist_ok=True)
            with out.open("x", encoding="utf-8") as dest:
                print(content, file=dest)
        except OSError as exc:
            parser.error(str(exc))
    else:
        print(content)
    print(json.dumps(report["summary"], ensure_ascii=False), file=sys.stderr)


if __name__ == "__main__":
    main()
