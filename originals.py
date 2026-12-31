"""Put source material away after the archive and listening copies are verified."""
import hashlib
import json
import subprocess
from pathlib import Path

from archive_batch import digest, entries
from library import ROOT, load_config
from prepare import require, version, workspace
from processed import (ARCHIVE, AUDIO, PICKS, LEGACY_ARCHIVE, LEGACY_REVIEW, ORIGINAL, REVIEW,
                       WORK_FILE, archive_folder)


def remaining(source):
    reserved = {ORIGINAL, ARCHIVE, REVIEW, PICKS, source.name + LEGACY_ARCHIVE, source.name + LEGACY_REVIEW,
                "Open Swing.command", "swing-decisions.json"}
    return sorted(path for path in source.iterdir()
                  if not path.name.startswith(".") and path.name not in reserved)


def check_copies(work, archive, state):
    recorded = state.get("local_archive", {})
    require(recorded and not state["pending"], "Finish archive and review copies first.")
    for name, checksum in recorded.items():
        rel = Path(name)
        require(not rel.is_absolute() and ".." not in rel.parts, "Invalid archive record.")
        for root in (archive, work):
            path = root / rel
            require(path.resolve() == path and path.is_file() and digest(path) == checksum,
                    f"Missing or changed copy. Check {path}")
        require(not (archive / rel).samefile(work / rel), f"Copies must be independent. Check {rel}")
    for file in work.rglob("*"):
        if file.is_file() and file.suffix.lower() == ".mp3":
            require(str(file.relative_to(work)) in recorded, f"Archive this track first: {file}")


def move_entry(path, folder):
    target = folder / path.name
    require(folder.resolve() == folder and folder.is_dir() and path.resolve() == path
            and not target.is_symlink() and not target.exists(), f"Check destination {target}")
    # Both directories are on the batch volume. Never replace an existing entry.
    subprocess.run(["/bin/mv", "-n", str(path), str(folder)], check=True)
    require(not path.exists() and target.exists(), f"Could not move {path} safely.")


def move_originals(source, approve=None):
    work, state = workspace({}, source)
    destination = source / ORIGINAL
    require(destination.resolve() == destination and (not destination.exists() or destination.is_dir()),
            f"Check {destination}")
    protected = [ROOT, *(Path(p).resolve() for k,p in load_config().items() if k in {"archive","library"} and p)]
    check_copies(work, archive_folder(source), state)
    paths = remaining(source)
    rows, snapshot = [], {}
    for path in paths:
        target = destination / path.name
        require(not target.exists() and not target.is_symlink(), f"Already exists: {target}")
        require(not any(p.is_relative_to(path) or path.is_relative_to(p) for p in protected),
                f"Keep project, library and archive folders separate. Check {path}")
        count = 0
        def inspect(item):
            nonlocal count
            rel = str(item.relative_to(source))
            require(not item.is_symlink() and (item.is_dir() or item.is_file())
                    and item.stat().st_dev == source.stat().st_dev, f"Check linked or external item {rel}")
            require(item.name not in {WORK_FILE, REVIEW, PICKS, ORIGINAL, ARCHIVE, ".git"},
                    f"Separate nested batches or projects before moving {rel}")
            snapshot[rel] = version(item)
            if item.is_file():
                count += 1
                if item.suffix.lower()[1:] in AUDIO and not item.name.startswith("._"):
                    require(snapshot[rel] == state.get("prepared", {}).get(rel),
                            f"Finish preparing the new or changed track first: {rel}")
        inspect(path)
        if path.is_dir():
            for rel in entries(path):
                inspect(path / rel)
        rows.append(dict(path=path.name, destination=str(target.relative_to(source)),
                         status=f"{count} file" + ("" if count == 1 else "s")))
    report = dict(source=str(source), destination=str(destination), files=rows, moved=0)
    if not rows:
        require(approve is None, "Originals have moved. Refresh the batch.")
        return report
    token = hashlib.sha256(json.dumps([report, snapshot, state], sort_keys=True).encode()).hexdigest()
    if approve is None:
        report["token"] = token
        report["confirmation"] = {"questions":[{"title":(
            f"Move the {len(rows)} listed items and their contents into {destination}?\n"
            "Keep the original names and folder structure. Archive and review copies stay in place."
        )}]}
        return report
    require(approve == token, "Source contents changed. Preview the moves again.")
    destination.mkdir(exist_ok=True)
    moved = []
    try:
        for path in paths:
            move_entry(path, destination)
            moved.append(path)
    except BaseException:
        for path in reversed(moved):
            move_entry(destination / path.name, source)
        raise
    report["moved"] = len(moved)
    return report
