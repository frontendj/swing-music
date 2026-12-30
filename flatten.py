"""Preview and move fully reviewed picks into the top level of the same folder."""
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
from processed import WORK_FILE


def cleanup_preview(root):
    files = []
    for rel in sorted(entries(root)):
        path = root / rel
        if path.is_symlink():
            raise ValueError(f"Linked input: {rel}")
        if path.is_dir() or rel.suffix.lower() == ".mp3" or str(rel) in {WORK_FILE, "swing-decisions.json"}:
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
    names = Names(root)
    files = []
    for track in tracks:
        path = track["path"]
        name = flat_name(track)
        ready = key(path) == key(name)
        target = path if ready else names.reserve(name)
        files.append({"path": path, "destination": target, "selection": track["selection"],
                      "sha256": digest(root / path), "status": "ready" if ready else "move"})
        counts["ready" if ready else "move"] += 1
        if key(target) != key(name):
            counts["renamed"] += 1
    decisions = root / "swing-decisions.json"
    extras = cleanup_preview(root)
    report = {"cleanup": extras, "deleted": 0, "source": str(root), "files": files, "skipped": skipped, "summary": dict(counts),
              "decisions_hash": digest(decisions) if decisions.exists() else None, "moved": 0}
    if counts["undecided"] or counts["stale_decision"]:
        report["blocked"] = "Finish reviewing every track. Unreviewed or changed recordings remain."
    elif counts["move"] or (tracks and extras):
        report["token"] = hashlib.sha256(json.dumps(report, sort_keys=True).encode()).hexdigest()[:24]
        actions = []
        if counts["move"]:
            actions.append(f'move {counts["move"]} accepted MP3s to the top level')
        if extras:
            actions.append(f'permanently delete {len(extras)} listed non-MP3 files')
        question = f'In {root}, {" and ".join(actions)}?'
        if counts["renamed"]:
            question += f' {counts["renamed"]} filenames need a suffix.'
        if counts["rejected"]:
            question += f' Keep {counts["rejected"]} rejected MP3s in place.'
        question += ' Originals, archive and library stay untouched.'
        report["confirmation"] = {"questions": [{"title": question,
                                  "options": ["Approve", "Change", "Skip", "Stop"]}]}
    return report


def move_picks(root, report):
    """Link first without overwriting. Keep all originals until every new path exists."""
    moves = [row for row in report["files"] if row["status"] == "move"]
    decisions = root / "swing-decisions.json"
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
    title = "Review folder updated" if done else "Review folder preview"
    message = report.get("blocked") or ("Complete. The library is unchanged." if done else
              "Preview only. No files changed. Rejected tracks stay in place.")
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
    if not root.is_dir() or not root.name.endswith("-to-review"):
        raise ValueError("Choose a -to-review working folder")
    config = load_config()
    for field in ("library", "archive"):
        if config.get(field):
            protected = Path(config[field]).resolve()
            if root.is_relative_to(protected) or protected.is_relative_to(root):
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
        move_picks(root, report)
        cleanup(root, report)
        del report["token"], report["confirmation"]
    write_json(output, {k: v for k, v in report.items() if k not in {"token", "confirmation"}})
    with atomic_writer(html) as stream:
        stream.write(render_moves(report))
    if report["moved"]:
        report["updated_review"] = save_review(root).get("html_report")
    return dict(report, report=str(output), html_report=str(html))
