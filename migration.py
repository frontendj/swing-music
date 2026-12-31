"""Plan a flat list of DJ picks and copy approved files to existing library folders."""
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from archive_batch import copy_verified, digest, entries
from artist_review import canonical, key
from catalog_mp3 import extract_track
from duplicates import MAX_COMPARISON_SECONDS, identity, read_decisions, review_audio_hash
from library import ROOT, atomic_writer, default_catalog, load_config, write_json
from migration_html import render_migration
from name_hints import flat_name
from processed import REVIEW, WORK_FILE, metadata_folder


def artist_key(name):
    return key(canonical(name))


def select(root):
    receipt = metadata_folder(root) / WORK_FILE
    if receipt.is_symlink() or (receipt.exists() and json.loads(receipt.read_text()).get("pending")):
        raise ValueError("Finish preparing the pending tracks before migration")
    choices = read_decisions(root)
    selected, skipped = [], []
    for rel in sorted(entries(root)):
        path = root / rel
        if path.is_symlink():
            raise ValueError(f"Linked input: {rel}")
        if rel.suffix.lower() != ".mp3" or any(p.startswith(".") for p in rel.parts) or not path.is_file():
            continue
        try:
            track = extract_track(path, root)
        except Exception as exc:
            raise ValueError(f"Could not read {rel}: {exc}") from exc
        saved = choices.get(str(rel))
        wow = bool(re.fullmatch(r"wow_\d{2}", track.get("composer") or ""))
        decision = "undecided"
        if str(rel) in choices:
            if (not isinstance(saved, dict) or not saved.get("audio_hash")
                    or saved.get("audio_hash") != review_audio_hash(root, track)
                    or saved.get("decision") not in ("accepted", "rejected", "undecided")):
                skipped.append({"path": str(rel), "status": "stale_decision"})
                continue
            decision = saved["decision"]
        if decision == "rejected" or (decision == "undecided" and not wow):
            skipped.append({"path": str(rel), "status": decision})
            continue
        if not track.get("artist") or not track.get("title"):
            raise ValueError(f"Review missing Artist or Title before migration: {rel}")
        track["selection"] = "wow" if wow else "accepted"
        selected.append(track)
    return selected, skipped


def catalogue_evidence(tracks):
    counts, candidates = defaultdict(Counter), defaultdict(list)
    wanted = {artist_key(t["artist"]) for t in tracks}
    catalog = default_catalog()
    if catalog:
        data = json.loads(catalog.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("tracks"), list):
            raise ValueError("Invalid catalog.json. Check the reference catalogue.")
        for other in data["tracks"]:
            if not isinstance(other, dict) or not isinstance(other.get("path"), str):
                raise ValueError("Invalid track in catalog.json")
            name = artist_key(other.get("artist") or "")
            if name not in wanted:
                continue
            rel = Path(other["path"])
            if len(rel.parts) != 2 or rel.is_absolute() or ".." in rel.parts:
                continue
            counts[name][rel.parent.name] += 1
            candidates[identity(other)].append(other)
    return counts, candidates


def folder_map(library):
    folders = {}
    for folder in sorted(library.iterdir()):
        if folder.name.startswith((".", "_")) or folder.is_symlink() or not folder.is_dir():
            continue
        label = key(folder.name)
        if label in folders:
            raise ValueError(f"Ambiguous folder spelling: {folder.name}")
        folders[label] = folder.name
    return folders


def destination(track, folders, history, overrides):
    artist = artist_key(track["artist"])
    for label in (key(track["path"]), artist):
        if label in overrides:
            return overrides[label], "chosen"
    if key(track["artist"]) in folders:
        return folders[key(track["artist"])], "artist"
    if artist in folders:
        return folders[artist], "artist"
    # Require a unique majority in an existing dedicated folder. Never infer dance style.
    if history:
        folder, count = history.most_common(1)[0]
        label = key(folder)
        if count * 2 > sum(history.values()) and label in folders and not label.startswith("different "):
            return folders[label], "catalogue"
    return None, "choose_folder"


def split_version(name):
    stem = Path(name).stem
    match = re.search(r" \[([1-9]\d{0,8})\]$", stem)
    return (stem[:match.start()], int(match[1])) if match else (stem, 1)


class Names:
    """Reserve names for both the virtual flat list and individual live folders."""
    def __init__(self, folder=None):
        self.versions = defaultdict(list)
        self.used = set()
        if folder:
            for path in sorted(folder.iterdir()):
                self.used.add(key(path.name))
                if path.suffix.lower() == ".mp3":
                    self.versions[key(split_version(path.name)[0])].append(path)

    def reserve(self, name):
        stem, n = split_version(name)
        while key(name) in self.used:
            n += 1
            name = f"{stem} [{n}].mp3"
        self.used.add(key(name))
        return name


def compare_candidates(library, names, track, matches, row):
    """Inspect only same-name versions or indexed artist/title candidates."""
    paths = {p: None for p in names.versions[key(split_version(row["flat_name"])[0])]}
    for other in matches:
        paths[library / other["path"]] = other.get("duration_seconds")
    row["similar"] = []
    for path, seconds in sorted(paths.items()):
        if not path.is_file() or path.resolve() != path:
            continue
        relative = str(path.relative_to(library))
        if path.stat().st_size == row["size_bytes"] and digest(path) == row["sha256"]:
            return relative
        delta = None if seconds is None else round(abs(track["duration_seconds"] - seconds), 3)
        if delta is not None and delta > MAX_COMPARISON_SECONDS:
            continue
        row["similar"].append({"path": relative, "difference_seconds": delta})
    return None


def preview(root, library, routes):
    tracks, skipped = select(root)
    folders = folder_map(library)
    history, candidates = catalogue_evidence(tracks)
    overrides = {}
    valid = {artist_key(t["artist"]) for t in tracks} | {key(t["path"]) for t in tracks}
    for rule in routes:
        label, _, target = rule.rpartition("=")
        label = key(label) if key(label) in valid else artist_key(label)
        if label not in valid or key(target) not in folders or label in overrides:
            raise ValueError(f"Expected a selected artist or relative file and an existing folder: {rule}")
        overrides[label] = folders[key(target)]
    flat, destinations, planned = Names(), {}, {}
    files = []
    for track in tracks:
        source = root / track["path"]
        evidence = history[artist_key(track["artist"])]
        folder, reason = destination(track, folders, evidence, overrides)
        row = {"path": track["path"], "artist": track["artist"], "selection": track["selection"],
               "flat_name": flat.reserve(flat_name(track)), "folder": folder, "reason": reason,
               "history": dict(evidence), "size_bytes": source.stat().st_size, "sha256": digest(source)}
        files.append(row)
        if not folder:
            row.update(status="needs_folder", destination=None)
            continue
        if folder not in destinations:
            destinations[folder] = Names(library / folder)
        names = destinations[folder]
        existing = compare_candidates(library, names, track, candidates[identity(track)], row)
        if existing or row["sha256"] in planned:
            row.update(status="identical", destination=existing or planned[row["sha256"]])
            continue
        target = names.reserve(row["flat_name"])
        row.update(status="new", destination=str(Path(folder) / target))
        planned[row["sha256"]] = row["destination"]

    counts = Counter(f["status"] for f in files + skipped)
    counts["renamed"] = sum(f["status"] == "new" and
                            Path(f["destination"]).name != flat_name(t) for f, t in zip(files, tracks))
    counts["similar"] = sum(f["status"] == "new" and bool(f.get("similar")) for f in files)
    report = {"source": str(root), "library": str(library),
              "files": files, "skipped": skipped, "summary": dict(counts), "copied": 0}
    if counts["undecided"] or counts["stale_decision"]:
        report["blocked"] = "Finish reviewing every track before collecting picks."
    elif root.name == REVIEW:
        report["blocked"] = "Collect picks with ./swing flatten first, then open _TO_LIBRARY."
    elif any(f["path"] != f["flat_name"] for f in files):
        report["blocked"] = "Check the filenames and collect your picks before migration."
    elif counts["needs_folder"]:
        report["available_styles"] = [name for label, name in folders.items() if label.startswith("different ")]
        report["blocked"] = "Choose an existing folder for each unresolved artist or track with --route."
    elif counts["new"]:
        report["token"] = hashlib.sha256(json.dumps(report, sort_keys=True).encode()).hexdigest()[:24]
        question = (f'Copy {counts["new"]} picks to {library}? {counts["renamed"]} need a suffix, '
                    f'{counts["similar"]} have possible matches. Skip {counts["identical"]} identical copies. '
                    'Keep the staged picks and all existing library files intact.')
        report["confirmation"] = {"questions": [{"title": question,
                                  "options": ["Approve", "Change", "Skip", "Stop"]}]}
    return report


def migrate(folder, routes=(), approve=None):
    settings = load_config()
    root = folder.expanduser().resolve()
    if not settings.get("library"):
        raise ValueError("Configure the main library with ./swing configure --library first")
    library = Path(settings["library"])
    if not root.is_dir() or not library.is_dir() or library.resolve() != library:
        raise ValueError("Check the review folder and configured library")
    protected = [library]
    if settings.get("archive"):
        protected.append(Path(settings["archive"]).resolve())
    if any(root.is_relative_to(p) or p.is_relative_to(root) for p in protected):
        raise ValueError("Choose a review folder separate from the library and archive")
    directory = ROOT / "reports"
    if directory.is_symlink() or any(directory.is_relative_to(p) for p in [root, *protected]):
        raise ValueError("Keep migration reports outside music folders")
    directory.mkdir(exist_ok=True)
    suffix = hashlib.sha256(str(root).encode()).hexdigest()[:10]
    output = directory / f"migration-{root.name}-{suffix}.json"
    html = output.with_suffix(".html")
    if output.is_symlink() or html.is_symlink():
        raise ValueError("Unexpected link for migration report")
    report = preview(root, library, routes)
    if approve is not None:
        if approve != report.get("token"):
            raise ValueError("Migration preview changed or blocked. Preview again before copying.")
        for row in report["files"]:
            if row["status"] == "new":
                copy_verified(root / row["path"], library / row["destination"], row["sha256"])
                report["copied"] += 1
        del report["token"], report["confirmation"]
    write_json(output, {k: v for k, v in report.items() if k not in {"token", "confirmation"}})
    with atomic_writer(html) as stream:
        stream.write(render_migration(report))
    return dict(report, report=str(output), html_report=str(html))
