"""Prepare independent local archive and listening copies without retagging finished music."""
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

from archive_batch import SIDECARS, album_key, copy_verified, digest, entries
from artist_review import key
from library import load_config, write_json
from prepare import require, version, workspace
from processed import AUDIO, WORK_FILE, archive_folder, marker, release_dir, source_files

PERIOD = re.compile(r"((?:19|20)\d\d)(?:-((?:19|20)\d\d))?")


def missing_year(folder):
    return (folder.name and "different" not in {part.casefold() for part in folder.parts}
            and not PERIOD.fullmatch(folder.name.split(" - ", 1)[0]))


def labelled_files(source, prepared):
    """Only finished releases are eligible. A partial label never authorises retagging."""
    groups = {}
    for path in sorted(source_files(source)):
        rel = path.relative_to(source)
        if any(p.startswith(".") for p in rel.parts):
            continue
        require(not path.is_symlink(), f"Check linked input {rel}")
        if path.suffix.lower()[1:] in AUDIO or path.suffix.lower() in SIDECARS:
            groups.setdefault(release_dir(rel), []).append(rel)
    for folder, files in groups.items():
        audio = [p for p in files if p.suffix.lower()[1:] in AUDIO]
        if not audio or all(prepared.get(str(p)) == version(source / p) for p in audio):
            continue
        if all(p.suffix.lower() == ".mp3" and marker(source / p) for p in audio):
            yield folder, files, len(audio)


def scan_copies(source, suggestions):
    work, state = workspace({}, source)
    years = json.loads(suggestions.read_text()) if suggestions.is_file() and not suggestions.is_symlink() else {}
    albums = []
    for folder, _, count in labelled_files(source, state.get("prepared", {})):
        row = {"path": str(folder), "tracks": count}
        if missing_year(folder):
            row["year"] = years.get(str(folder), "")
        albums.append(row)
    archived = state.get("local_archive", {})
    unarchived = sum(p.is_file() and p.suffix.lower() == ".mp3" and str(p.relative_to(work)) not in archived
                     and str(p.relative_to(work)) not in state["pending"] for p in work.rglob("*"))
    return {"unarchived": unarchived, "albums": albums, "archive": str(archive_folder(source)), "review": str(work),
            "archived": len(state.get("local_archive", {}))}


def destination(folder, rel, years):
    year = years.get(str(folder), "")
    if not year:
        return rel
    require(missing_year(folder) and re.fullmatch(r"(?:19|20)[0-9]{2}", year),
            f"Check the recording year for {folder}. Use YYYY.")
    return folder.with_name(year + " - " + folder.name) / rel.relative_to(folder)


def check_target(root, rel, original, checksum):
    target = root / rel
    require(target.resolve() == target and not target.is_symlink(), f"Linked destination {target}")
    for parent in rel.parents:
        path = root / parent
        require(not path.exists() or path.is_dir(), f"Check destination folder {path}")
    if not target.exists():
        return "new"
    require(target.is_file() and not target.samefile(original) and digest(target) == checksum,
            f"Existing copy conflicts with the source. No overwrite allowed. Check {target}")
    return "identical"


def local_copies(source, years, approve=None):
    work, state = workspace({}, source)
    archive = archive_folder(source)
    require(not state["pending"], "Finish tagging pending tracks before making archive copies.")
    require(archive.resolve() == archive and not archive.is_symlink(), "Check the local archive path.")
    config = load_config()
    for setting in ("archive", "library"):
        path = config.get(setting)
        if path:
            other = Path(path).resolve()
            require(not (archive.is_relative_to(other) or other.is_relative_to(archive)),
                    "Keep the local archive separate from the configured archive and library.")
    archived = state.get("local_archive", {})
    prepared = state.get("prepared", {})
    rows, seen = [], set()
    # An existing album under another year must be resolved before copying.
    existing = {}
    if archive.exists():
        require(archive.is_dir(), f"Expected a local archive folder at {archive}")
        for rel in entries(archive):
            path = archive / rel
            require(not path.is_symlink(), f"Check linked archive entry {path}")
            if path.is_dir():
                existing.setdefault(album_key(rel), set()).add(rel)
    for name, checksum in archived.items():
        path = archive / name
        require(path.is_relative_to(archive) and path.resolve() == path and path.is_file()
                and digest(path) == checksum, f"Previous archive copy is missing or changed. Check {path}")


    # Existing review tracks were already tagged in place. They need only an archive copy.
    def add(root, rel, out):
        original = root / rel
        require(original.is_file() and original.resolve() == original, f"Check input {original}")
        require(key(str(out)) not in seen, f"Two files would share a destination. Check {out}")
        seen.add(key(str(out)))
        album = release_dir(out)
        alternate = existing.get(album_key(album), set()) - {album}
        require(not alternate, f"Check existing album folders before copying {album}: {sorted(map(str, alternate))}")
        checksum = digest(original)
        backup = check_target(archive, out, original, checksum)
        review = "prepared" if root == work else check_target(work, out, original, checksum)
        if backup == review == "identical":
            require(not (archive / out).samefile(work / out), f"Review and archive must be independent. Check {out}")
        rows.append(dict(path=str(rel), destination=str(out), sha256=checksum, review=review,
                         archive=backup, status=f"Archive · {backup} / Review · {review}"))

    if work.is_dir():
        if archived and (work / "swing-decisions.json").exists():
            require(not any(p.suffix.lower() == ".mp3" and p.name not in archived for p in work.iterdir()),
                    "Review tracks have moved to the root. Keep the original archive intact.")
        for rel in sorted(entries(work)):
            path = work / rel
            require(not path.is_symlink(), f"Check linked file {rel}")
            if not path.is_file() or any(p.startswith(".") for p in rel.parts):
                continue
            if str(rel) in archived:
                continue  # Never replace the archived version with a later WOW or BPM edit.
            if rel.suffix.lower() == ".mp3":
                require(marker(path), f"Finish tagging {rel} before archiving.")
            elif rel.suffix.lower() not in SIDECARS:
                continue
            add(work, rel, rel)
    for folder, files, _ in labelled_files(source, prepared):
        for rel in files:
            out = destination(folder, rel, years)
            add(source, rel, out)

    counts = Counter(field for row in rows for field in ("archive", "review") if row[field] == "new")
    report = dict(source=str(source), destination=str(archive), review=str(work),
                  files=rows, summary=dict(counts), copied=0)
    if not rows:
        require(approve is None, "Batch changed. Preview again.")
        return report
    token = hashlib.sha256(json.dumps([report, state], sort_keys=True).encode()).hexdigest()
    if approve is None:
        report["token"] = token
        report["confirmation"] = {"questions":[{"title":(
            f'Archive · {counts["archive"]} new files → {archive}\n'
            f'Review · {counts["review"]} new files → {work}\n'
            'Keep original files and tags unchanged. Skip identical copies. The configured archive stays untouched.'
        )}]}
        return report

    require(token == approve, "Files or destinations changed. Preview again.")
    # Finish the archive first. Interrupted copies can be verified on the next preview.
    for field, root in (("archive", archive), ("review", work)):
        if root == work and not root.exists():
            root.mkdir()
            write_json(root / WORK_FILE, state)
        for row in rows:
            if row[field] != "new":
                continue
            original = (work if row["review"] == "prepared" else source) / row["path"]
            target = root / row["destination"]
            require(target.resolve() == target, f"Check destination {target}")
            target.parent.mkdir(parents=True, exist_ok=True)
            copy_verified(original, target, row["sha256"])
            report["copied"] += 1
    for row in rows:
        if row["review"] != "prepared":
            prepared[row["path"]] = version(source / row["path"])
        archived[row["destination"]] = row["sha256"]
    write_json(work / WORK_FILE, dict(state, prepared=prepared, local_archive=archived))
    return report
