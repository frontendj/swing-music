"""Manage the reference catalogue and inspect incoming music."""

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

from artist_review import artist_review
from archive_batch import archive_batch
from duplicates import find_matches, save_review
from catalog_mp3 import basic_tags, extract_track
from library import configure, default_catalog, update
from migration import migrate
from flatten import flatten
from name_hints import DISC, candidate, suggest_tags
from processed import AUDIO, inventory, release_dir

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
        fields = (*FIELDS, "album_artist", "year", "disc", "track_total", "genre", "composer",
                  "duration_seconds", "chapters", "comment")
        return {"detected_format": "mp3", **{k: raw[k] for k in fields if k in raw}}

    return basic_tags(audio)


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
    active, skipped = inventory(root)
    for path in active:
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
        loose = "different" in {normal(s) for s in (Path(root.name) / rel).parent.parts}
        required = ("artist", "title") if loose else FIELDS
        item["missing"] = [k for k in required if not item.get(k)]
    warnings = apply_cues(root, tracks, sidecars)
    for item in tracks:
        if item.get("duration_seconds", 0) >= 30 * 60 and item["route"] != "split":
            item.update(route="review", reason="long_recording")
        if "error" not in item and item["route"] != "split" and item.get("reason") != "long_recording":
            suggest_tags(root.name, Path(item["path"]), item)
    return {"source": root.name, "warnings": warnings, "formats": formats,
            "tracks": tracks, "sidecars": sidecars, "skipped": skipped}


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
        disc_dir = DISC.fullmatch(folder.name)
        release = release_dir(item["path"])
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
            else:
                item["archive"] = "different"
        except OSError as exc:
            item.update(archive="error", archive_error=str(exc))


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
        "skipped_files": sum(r["files"] for r in report["skipped"]),
        "skipped_releases": len(report["skipped"]),
        "archive": Counter(t["archive"] for t in tracks if "archive" in t),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    app = commands.add_parser("open", help="Open the local batch app")
    app.add_argument("folder", type=Path, nargs="?", help="Incoming or review folder. Omit to choose one on macOS.")
    app.add_argument("--no-browser", action="store_true", help="Print the local URL without opening it")
    app.add_argument("--install-only", action="store_true", help="Install the Finder launcher in a review folder")
    settings = commands.add_parser("configure", help="Set the local reference library")
    settings.add_argument("--library", type=Path, help="Folder containing your collection")
    settings.add_argument("--archive", type=Path, help="Archive destination for complete releases")
    review = commands.add_parser("review", help="Refresh the advisory library match report")
    review.add_argument("folder", type=Path, help="Folder with tagged MP3s ready for listening")
    flatten_cmd = commands.add_parser("flatten", help="Preview collecting reviewed picks in _TO_LIBRARY")
    flatten_cmd.add_argument("folder", type=Path)
    flatten_cmd.add_argument("--approve", help="Token for the exact approved move preview")
    migration = commands.add_parser("migrate", help="Preview library destinations for reviewed DJ picks")
    migration.add_argument("folder", type=Path, help="Reviewed folder")
    migration.add_argument("--route", action="append", default=[], metavar="ARTIST=FOLDER",
                           help="Choose an existing library folder for an artist or relative MP3 path")
    migration.add_argument("--approve", help="Token for the exact approved migration preview")
    archive_cmd = commands.add_parser("archive", help="Preview duplicate checks and archive copies")
    archive_cmd.add_argument("folder", type=Path, help="Tagged review folder")
    archive_cmd.add_argument("--approve", help="Token for the exact user-approved archive preview")
    refresh = commands.add_parser("update", help="Refresh local catalog.json from the configured library")
    refresh.add_argument("--full", action="store_true", help="Read every track again")
    inspect = commands.add_parser("inspect", help="Inspect an incoming folder without changing it")
    inspect.add_argument("folder", type=Path)
    inspect.add_argument("--archive", type=Path, help="Compare audio bytes at matching relative paths")
    reference = inspect.add_mutually_exclusive_group()
    reference.add_argument("--catalog", type=Path, help="Reference library for credit review and duplicate checks")
    reference.add_argument("--no-catalog", action="store_true", help="Skip the default artist lookup")
    inspect.add_argument("--out", type=Path, help="New JSON report outside the music folders (default: stdout)")
    inspect.add_argument("--decode", action="store_true", help="Check full audio streams with FFmpeg")
    args = parser.parse_args()
    try:
        if args.command == "open":
            from swing_app import launch
            return launch(args.folder, args.no_browser, args.install_only)
        if args.command == "configure":
            return configure(args.library, args.archive)
        if args.command == "review":
            report = save_review(args.folder)
            report.pop("matches")
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return
        if args.command == "flatten":
            report = flatten(args.folder, args.approve)
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return
        if args.command == "migrate":
            report = migrate(args.folder, args.route, args.approve)
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return
        if args.command == "archive":
            report = archive_batch(args.folder, args.approve)
            print(json.dumps(report, ensure_ascii=False, indent=2))
            return
        if args.command == "update":
            return update(args.full)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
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
    report = inspect_folder(root)
    library = None
    try:
        catalog = None if args.no_catalog or not report["tracks"] else args.catalog or default_catalog()
        if catalog:
            data = json.loads(catalog.expanduser().read_text(encoding="utf-8"))
            library = data["tracks"]
            report["catalog_generated_at"] = data.get("generated_at")
            if not isinstance(library, list) or not all(isinstance(t, dict) and t.get("path") for t in library):
                raise ValueError("expected a list of tracks with paths")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(f"Invalid catalogue or configuration: {exc}")
    report["artist_catalog_checked"] = library is not None
    report["batch_matches"] = find_matches(report["tracks"], library if args.catalog and library else [])
    if args.decode:
        check_decode(root, report["tracks"])
    if archive:
        check_archive(root, archive, report["tracks"])
    report["releases"] = group_releases(root, report["tracks"])
    report["artist_review"] = artist_review(report["tracks"], library, root.name)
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
