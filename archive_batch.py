"""Preview a tagged batch against the saved catalogue and archive before copying."""
import hashlib
import json
import os
import re
import shutil
from collections import Counter, defaultdict
from pathlib import Path

from artist_review import key
from duplicates import check_final_tracks
from library import load_config
from processed import AUDIO, WORK_FILE, marker, release_dir


SIDECARS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff",
            ".pdf", ".cue", ".log", ".txt", ".m3u", ".m3u8", ".nfo"}


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def entries(root):
    def fail(error):
        raise error

    for parent, dirs, files in os.walk(root, onerror=fail):
        for name in dirs + files:
            yield (Path(parent) / name).relative_to(root)


def album_key(folder):
    if not folder.name:
        return "."
    name = re.sub(r"^\d{4}\s+-\s+", "", folder.name)
    return key(str(folder.parent / name))


def preview(root, archive):
    if (not root.is_dir() or not archive.is_dir() or root.is_relative_to(archive)
            or archive.is_relative_to(root)):
        raise ValueError("Choose separate, available review and archive folders")
    receipt = root / WORK_FILE
    if receipt.is_symlink() or (receipt.exists() and json.loads(receipt.read_text()).get("pending")):
        raise ValueError("Finish preparing the pending tracks before archiving")

    files, audio, ignored = [], [], []
    for rel in sorted(entries(root)):
        path = root / rel
        if path.is_symlink():
            raise ValueError(f"Linked input: {rel}")
        if path.is_dir() or any(part.startswith(".") for part in rel.parts):
            continue
        if not path.is_file():
            raise ValueError(f"Unexpected input: {rel}")
        suffix = rel.suffix.lower()[1:]
        if suffix in AUDIO:
            if suffix != "mp3" or not marker(path):
                raise ValueError(f"Expected a tagged MP3: {rel}")
            audio.append(rel)
        elif rel.suffix.lower() not in SIDECARS:
            ignored.append(str(rel))
            continue
        files.append(rel)
    if not audio or len({key(str(p)) for p in files}) != len(files):
        raise ValueError("Expected tagged tracks with unique, case-insensitive paths")

    # Index names and sizes first. Read archive bytes only for plausible exact copies.
    existing, sizes, albums = {}, defaultdict(list), defaultdict(set)
    for rel in entries(archive):
        path = archive / rel
        existing[key(str(rel))] = rel
        if path.is_symlink():
            continue
        if path.is_dir():
            albums[album_key(rel)].add(str(rel))
        elif path.is_file() and rel.suffix.lower() == ".mp3":
            sizes[path.stat().st_size].append(rel)

    releases = {release_dir(p) for p in audio}
    found = sorted({name for folder in releases for name in albums[album_key(folder)]})
    alternate = [name for name in found if Path(name) not in releases]
    rows = []
    for rel in files:
        file = root / rel
        for parent in rel.parents:
            actual = existing.get(key(str(parent)))
            if actual and (actual != parent or (archive / actual).is_symlink()
                           or not (archive / actual).is_dir()):
                raise ValueError(f"Check archive directory before copying: {actual}")
        checksum = digest(file)
        row = {"path": str(rel), "sha256": checksum, "status": "new"}
        match = existing.get(key(str(rel)))
        if match:
            other = archive / match
            same = not other.is_symlink() and other.is_file() and digest(other) == checksum
            row.update(status="identical" if same else "conflict", existing=str(match))
        elif rel.suffix.lower() == ".mp3":
            for other in sorted(sizes[file.stat().st_size]):
                if digest(archive / other) == checksum:
                    row.update(status="identical", existing=str(other))
                    break
        rows.append(row)

    duplicates = check_final_tracks(root, audio)
    counts = Counter(row["status"] for row in rows)
    report = {"source": str(root), "destination": str(archive), "files": rows,
              "tracks": len(audio), "releases": len(releases), "summary": dict(counts),
              "existing_releases": found, "alternate_releases": alternate,
              "duplicates": duplicates, "excluded": ignored, "copied": 0}
    if counts["conflict"] or alternate:
        report["blocked"] = "Review existing archive conflicts before copying."
    elif counts["new"]:
        signature = json.dumps(report, sort_keys=True).encode()
        report["token"] = hashlib.sha256(signature).hexdigest()[:24]
        note = (f'{duplicates["matched_tracks"]} catalogue candidates, {duplicates["close_tracks"]} close in duration. '
                f'{len(duplicates["album_alerts"])} possible album matches.'
                if duplicates["checked"] else "Catalogue check unavailable.")
        question = (f'Archive {counts["new"]} new files and skip {counts["identical"]} identical copies?\n'
                    f'{root} → {archive}\n{note} Keep the review folder intact.')
        report["confirmation"] = {"questions": [{"title": question,
                                                 "options": ["Approve", "Change", "Skip", "Stop"]}]}
    return report


def copy_verified(source, target, expected):
    if target.resolve() != target or source.resolve() != source:
        raise ValueError(f"Path changed: {target}")
    # Exclusive creation protects a file that appeared after the check.
    with source.open("rb") as src, target.open("xb") as dest:
        try:
            shutil.copyfileobj(src, dest)
            dest.flush()
            if digest(target) != expected:
                raise ValueError(f"Verification failed for {target}")
        except BaseException:
            target.unlink()
            raise


def archive_batch(folder, approve=None):
    configured = load_config().get("archive")
    if not configured:
        raise ValueError('Set the destination with ./swing configure --archive "/path/to/archive"')
    archive = Path(configured)
    if archive.resolve() != archive:
        raise ValueError("The configured archive path has changed. Check the destination.")
    root = folder.expanduser().resolve()
    report = preview(root, archive)
    if approve is None:
        return report
    if approve != report.get("token"):
        raise ValueError("Archive preview changed or blocked. Review again before copying.")
    for row in report["files"]:
        if row["status"] != "new":
            continue
        source, target = root / row["path"], archive / row["path"]
        if target.parent.resolve() != target.parent:
            raise ValueError(f"Path changed: {target}")
        target.parent.mkdir(parents=True, exist_ok=True)
        copy_verified(source, target, row["sha256"])
        report["copied"] += 1
    del report["token"], report["confirmation"]
    return report
