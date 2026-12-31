"""Collect reviewed picks in _TO_LIBRARY. Legacy review folders flatten in place."""
import hashlib
import json
import os
from collections import Counter
from html import escape
from pathlib import Path

from archive_batch import digest, entries
from artist_review import key
from duplicates import save_review
from library import ROOT, atomic_writer, load_config, write_json
from migration import Names, select
from name_hints import flat_name
from processed import DECISIONS, LAUNCHER, PICKS, REVIEW, WORK_FILE, is_review_folder


def cleanup_preview(root):
    files = []
    for rel in sorted(entries(root)):
        path = root / rel
        if path.is_symlink():
            raise ValueError(f"Linked input: {rel}")
        if path.is_dir() or rel.suffix.lower() == ".mp3" or str(rel) in {WORK_FILE, DECISIONS, LAUNCHER}:
            continue
        if not path.is_file() or path.resolve() != path:
            raise ValueError(f"Unexpected file in review folder: {rel}")
        files.append({"path": str(rel), "sha256": digest(path), "bytes": path.stat().st_size})
    return files


def cleanup(root, report):
    for row in report["cleanup"]:
        path = root / row["path"]
        if path.resolve() != path or not path.is_file() or digest(path) != row["sha256"]:
            raise ValueError(f"Cleanup stopped. File changed: {path}")
        path.unlink()
        report["deleted"] += 1


def move_preview(root):
    tracks, skipped = select(root)
    counts = Counter(item["status"] for item in skipped)
    separate = root.name == REVIEW
    target_dir = root.parent / PICKS if separate else root
    controls = {}
    if separate:
        for item in (target_dir, *(root.parent / name for name in (WORK_FILE, DECISIONS, LAUNCHER))):
            if item.exists() or item.is_symlink():
                raise ValueError(f"Already exists. Check {item} before collecting picks.")
        for name in (WORK_FILE, DECISIONS, LAUNCHER):
            path = root / name
            if path.exists():
                if not path.is_file() or path.is_symlink():
                    raise ValueError(f"Check {path}")
                controls[name] = digest(path)
        # Never discard a hidden MP3 or an unknown file during directory removal.
        for rel in entries(root):
            if rel.suffix.lower() == ".mp3" and any(p.startswith(".") for p in rel.parts):
                raise ValueError(f"Check hidden MP3 before collection: {rel}")
    names = Names(None if separate else root)
    if separate:
        # Only unchanged flat tracks reserve names in the new folder.
        for track in tracks:
            if key(track["path"]) == key(flat_name(track)):
                names.reserve(flat_name(track))
    files = []
    for track in tracks:
        path = track["path"]
        name = flat_name(track)
        same_name = key(path) == key(name)
        ready = same_name and not separate
        target = (name if separate else path) if same_name else names.reserve(name)
        files.append({"path": path, "destination": target, "selection": track["selection"],
                      "sha256": digest(root / path), "status": "ready" if ready else "move"})
        counts["ready" if ready else "move"] += 1
        if key(target) != key(name):
            counts["renamed"] += 1
    decisions = root / DECISIONS
    extras = cleanup_preview(root)
    report = {"cleanup": extras, "deleted": 0, "source": str(root), "files": files, "skipped": skipped, "summary": dict(counts),
              "decisions_hash": digest(decisions) if decisions.exists() else None, "moved": 0}
    report.update(destination=str(target_dir), controls=controls)
    if counts["undecided"] or counts["stale_decision"]:
        report["blocked"] = "Finish reviewing every track. Unreviewed or changed recordings remain."
    elif separate and counts["rejected"]:
        report["blocked"] = "Resolve rejected files in Listening review first. Use the red delete button or change the decisions."
    elif counts["move"] or (tracks and extras):
        report["token"] = hashlib.sha256(json.dumps(report, sort_keys=True).encode()).hexdigest()[:24]
        actions = []
        if counts["move"]:
            actions.append(f'move {counts["move"]} accepted MP3s to {target_dir}')
        if extras:
            actions.append(f'permanently delete {len(extras)} listed non-MP3 files')
        question = f'In {root}, {" and ".join(actions)}?'
        if separate:
            question += f" Remove the empty {REVIEW} folder."
            if controls:
                question += f" Keep {', '.join(controls)} in {root.parent}."
        if counts["renamed"]:
            question += f' {counts["renamed"]} filenames need a suffix.'
        if counts["rejected"]:
            question += f' Keep {counts["rejected"]} rejected MP3s in place.'
        question += ' Originals, archive and library stay untouched.'
        report["confirmation"] = {"questions": [{"title": question,
                                  "options": ["Approve", "Change", "Skip", "Stop"]}]}
    return report


def collect_picks(root, report):
    """Reserve every destination and verify the complete set before unlinking any source."""
    target = root.parent / PICKS
    controls = report["controls"]
    data = json.loads((root / DECISIONS).read_text()) if DECISIONS in controls else None
    if data:
        old = data["tracks"]
        data["tracks"] = {row["destination"]: old[row["path"]] for row in report["files"]
                          if row["path"] in old}
    target.mkdir()
    linked = []
    created = []
    try:
        for row in report["files"]:
            src, dest = root / row["path"], target / row["destination"]
            if dest.parent != target or src.resolve() != src or dest.resolve() != dest:
                raise ValueError(f"Check pick path: {src}")
            os.link(src, dest, follow_symlinks=False)
            linked.append((src, dest))
            if digest(dest) != row["sha256"]:
                raise ValueError(f"Changed pick: {src}")
        for name, checksum in controls.items():
            src, dest = root / name, root.parent / name
            if src.resolve() != src or digest(src) != checksum:
                raise ValueError(f"Changed batch file: {name}")
            if name == DECISIONS and any(r["path"] != r["destination"] for r in report["files"]):
                fd = os.open(dest, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                with os.fdopen(fd, "w", encoding="utf-8") as stream:
                    created.append(dest)
                    json.dump(data, stream, indent=2, ensure_ascii=False)
                    stream.flush()
                    os.fsync(stream.fileno())
                if json.loads(dest.read_text()) != data:
                    raise ValueError("Decision verification failed.")
            else:
                os.link(src, dest, follow_symlinks=False)
                linked.append((src, dest))
        for src, dest in linked:
            if dest.is_symlink() or not src.samefile(dest):
                raise ValueError(f"Changed destination: {dest}")
    except BaseException:
        for src, dest in reversed(linked):
            if dest.exists() and not dest.is_symlink() and src.samefile(dest):
                dest.unlink()
        for dest in created:
            dest.unlink()
        target.rmdir()
        raise
    # Cleanup is limited to the specifically approved extras. Never remove a tree recursively.
    cleanup(root, report)
    for row in report["files"]:
        src = root / row["path"]
        if not src.samefile(target / row["destination"]):
            raise ValueError(f"Changed source: {src}")
        src.unlink()
        report["moved"] += 1
    for name, checksum in controls.items():
        dest = root.parent / name
        if dest.is_symlink() or (dest in created and json.loads(dest.read_text()) != data) or (
                dest not in created and not dest.samefile(root / name)):
            raise ValueError(f"Changed batch destination: {name}")
        if digest(root / name) != checksum:
            raise ValueError(f"Changed batch file: {name}")
        (root / name).unlink()
    for path in sorted(root.rglob("*"), reverse=True):
        if path.is_dir() and not path.is_symlink():
            path.rmdir()
    root.rmdir()


def move_picks(root, report):
    """Link first without overwriting. Keep all originals until every new path exists."""
    moves = [row for row in report["files"] if row["status"] == "move"]
    decisions = root / DECISIONS
    data = json.loads(decisions.read_text(encoding="utf-8")) if decisions.exists() else None
    linked = []
    try:
        for row in moves:
            source, target = root / row["path"], root / row["destination"]
            if target.parent != root or source.resolve() != source or digest(source) != row["sha256"]:
                raise ValueError(f"Source changed: {source}")
            # Both names are in the review folder on the same volume. link fails on collisions.
            os.link(source, target, follow_symlinks=False)
            linked.append((source, target))
            if data and row["path"] in data["tracks"]:
                data["tracks"][row["destination"]] = data["tracks"].pop(row["path"])
        if data:
            if digest(decisions) != report["decisions_hash"]:
                raise ValueError("Review decisions changed. Preview the moves again.")
            write_json(decisions, data)
    except BaseException:
        for source, target in reversed(linked):
            if source.exists() and target.exists() and source.samefile(target):
                target.unlink()
        raise
    for source, target in linked:
        if not source.samefile(target) or target.is_symlink():
            raise ValueError(f"Paths changed while moving {source}. Check both locations.")
        source.unlink()
        report["moved"] += 1


def render_moves(report):
    moved = report["moved"]
    done = moved or report["deleted"]
    title = "Picks collected" if done else "Collection preview"
    message = report.get("blocked") or ("Complete. The library is unchanged." if done else
              "Preview only. No files changed. Rejected tracks stay in place.")
    if report["source"] != report["destination"]:
        message += f' Destination · {report["destination"]}'
    counts = report["summary"]
    items = []
    for row in report["files"]:
        label = "In place" if row["status"] == "ready" else "Moved" if moved else "Move"
        items.append(f'<article><span>{escape(row["path"])}</span><b>{escape(row["destination"])}</b>'
                     f'<strong>{label}</strong></article>')
    if report["cleanup"]:
        action = "Permanently deleted" if done else "Proposed permanent deletion"
        items.append(f'<h2 style="color:#92262b">{action} · {len(report["cleanup"])}</h2><ul>')
        for row in report["cleanup"]:
            items.append(f'<li>{escape(row["path"])} ({row["bytes"]:,} bytes)</li>')
        items.append("</ul>")
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>{title}</title><style>
body{{margin:0;color:#152f30;background:#faf8f1;font:15px/1.5 system-ui,sans-serif;overflow-wrap:anywhere}}
header{{color:white;background:#103b3b;border-bottom:5px solid #dfa551}}header div,main{{padding:26px;max-width:1080px;margin:auto}}
header b{{text-transform:uppercase;letter-spacing:2px;color:#f6c982;font-size:12px}}
h1{{font:normal 38px Georgia,serif;margin:8px 0}}article{{display:grid;grid-template-columns:1fr 1fr 80px;align-items:center;gap:22px;border-bottom:1px solid #dadbd0;padding:13px}}
article:nth-child(odd){{background:#fffef9}}span{{color:#536660;font-size:13px}}strong{{color:#11655d}}
@media(max-width:720px){{article{{grid-template-columns:1fr;gap:6px}}h1{{font-size:28px}}}}
</style><header><div><b>Swing music · Stage 2</b><h1>{title}</h1>{escape(report["source"])}</div></header>
<main><strong>{counts.get("move",0)} {"moved" if moved else "to move"} · {counts.get("ready",0)} already in place ·
{counts.get("renamed",0)} name collisions · {counts.get("rejected",0)} rejected</strong>
<p>{escape(message)}</p>{"".join(items)}</main></html>"""


def flatten(folder, approve=None):
    root = folder.expanduser().resolve()
    if not root.is_dir() or not is_review_folder(root):
        raise ValueError("Choose the _TO_REVIEW working folder")
    config = load_config()
    for field in ("library", "archive"):
        if config.get(field):
            protected = Path(config[field]).resolve()
            locations = [root, root.parent / PICKS] if root.name == REVIEW else [root]
            if any(p.is_relative_to(protected) or protected.is_relative_to(p) for p in locations):
                raise ValueError("Keep the review folder separate from the library and archive")
    directory = ROOT / "reports"
    if directory.is_symlink() or directory.is_relative_to(root):
        raise ValueError("Keep reports outside the review folder")
    directory.mkdir(exist_ok=True)
    suffix = hashlib.sha256(str(root).encode()).hexdigest()[:10]
    output = directory / f"moves-{root.name}-{suffix}.json"
    html = output.with_suffix(".html")
    if output.is_symlink() or html.is_symlink():
        raise ValueError("Unexpected link for move report")
    report = move_preview(root)
    if approve is not None:
        if approve != report.get("token"):
            raise ValueError("Move preview changed or blocked. Preview again before moving.")
        if root.name == REVIEW:
            collect_picks(root, report)
        else:
            move_picks(root, report)
            cleanup(root, report)
        del report["token"], report["confirmation"]
    write_json(output, {k: v for k, v in report.items() if k not in {"token", "confirmation"}})
    with atomic_writer(html) as stream:
        stream.write(render_moves(report))
    if report["moved"]:
        report["updated_review"] = save_review(Path(report["destination"])).get("html_report")
    return dict(report, report=str(output), html_report=str(html))
