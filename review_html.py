"""Render a self-contained, offline listening report from a review snapshot."""
import re
from collections import Counter, defaultdict
from datetime import datetime
from html import escape
from pathlib import Path
from string import Template

from library import load_config
from processed import PICKS, REVIEW, release_dir
from name_hints import flat_name

STATUS = {"close": "Close duration", "other": "Other match", "none": "No match", "unknown": "Not checked"}
ALBUM = {"all_tracks_matched": "All tracks matched", "partial": "Partial album",
         "album_name_only": "Album name only", "no_album_match": "No album match"}
SIGNALS = {"artist_title": "Artist and title", "filename": "Filename", "album": "Album",
           "size": "Same file size", "duration": "Within 2 seconds"}


def duration(seconds):
    if seconds is None:
        return "—"
    minutes, seconds = divmod(round(seconds), 60)
    return f"{minutes}:{seconds:02}"


def difference(match):
    delta = match.get("difference_seconds")
    return "—" if delta is None else f"{delta:.3f} s"


def status(track, checked):
    if not checked:
        return "unknown"
    if any(m["close_duration"] for m in track["library_matches"]):
        return "close"
    return "other" if track["library_matches"] else "none"


def recording(track, root, label, signals="", audio_url=None):
    rel = Path(track["path"])
    size = track.get("size_bytes")
    size_text = f"{size:,} bytes" if size is not None else "Size unknown"
    bpm = escape(str(track.get("bpm") or "—"))
    evidence = f'<div class="signals">{signals}</div>' if signals else ""
    name = escape(track.get("title") or rel.stem)
    if root and not rel.is_absolute() and ".." not in rel.parts and rel.suffix.lower() in {
            ".mp3", ".m4a", ".ogg", ".wav", ".flac", ".aiff", ".opus"}:
        url = audio_url(root, rel) if audio_url else (Path(root) / rel).as_uri()
        name = f'<a href="{escape(url)}" target="_blank" rel="noopener">{name} ↗</a>'
    meta = " · ".join(escape(str(track[k])) for k in ("artist", "album", "year") if track.get(k))
    return (f'<div class="record"><div class="kicker">{label}</div><strong>{name}</strong>'
            f'<div>{meta}</div><div>{duration(track.get("duration_seconds"))} · <b>BPM {bpm}</b> · {size_text}</div>'
            f'<code>{escape(str(rel))}</code>{evidence}</div>')


def edit_fields(track, order):
    if not track.get("audio_hash"):
        return ""
    choice = "wow" if re.fullmatch(r"wow_\d{2}", track.get("composer") or "") else track["decision"]
    return (f' data-audio-hash="{track["audio_hash"]}" data-pack="{escape(track["genre"])}"'
            f' data-composer="{escape(str(track.get("composer") or ""))}" data-bpm="{escape(str(track.get("bpm") or ""))}"'
            f' data-path="{escape(track["path"])}" data-size="{track["size_bytes"]}"'
            f' data-flat="{escape(flat_name(track))}" data-order="{order}"'
            f' data-decision="{escape(choice)}"')


def track_row(track, group, state, repeated, report, library, order, audio_url):
    matches = track["library_matches"]
    closest = next((m for m in matches if m["close_duration"]), matches[0] if matches else {})
    track_no = str(track.get("track") or "—").split("/")[0]
    title = escape(track.get("title") or Path(track["path"]).stem)
    if re.fullmatch(r"wow_\d{2}", track.get("composer") or ""):
        title += ' <span class="award" aria-label="WOW">★</span>'
    fields = edit_fields(track, order)
    artist = escape(track.get("artist") or "Unknown artist")
    extra = " · Repeated in batch" if repeated else ""
    n = f" ×{len(matches)}" if len(matches) > 1 else ""
    candidate_rows = []
    for i, match in enumerate(matches, 1):
        signals = " · ".join(SIGNALS[s] for s in match["evidence"] if s in SIGNALS)
        delta = difference(match)
        label = f"Library {i} of {len(matches)} · Δ {delta}"
        candidate_rows.append(recording(match, library, label, signals, audio_url))
    alternatives = "".join(candidate_rows) or ("No library candidate found." if report["checked"]
                                               else "Library comparison unavailable.")
    album = escape(track.get("album") or "")
    return f'''<details class="track" data-album="{group}" data-state="{state}" data-repeat="{int(repeated)}"{fields}>
<summary class="grid">
  <span class="num">{escape(track_no)}</span>
  <span class="song"><strong>{title}</strong><small>{artist} · {album}{extra}</small></span>
  <span class="length">{duration(track["duration_seconds"])}</span>
  <span class="delta">{difference(closest)}</span>
  <span class="pill {state}">{STATUS[state]}{n}</span><span class="arrow" aria-hidden="true"></span>
</summary>
<div class="comparison">{recording(track, report["source"], "Review copy", audio_url=audio_url)}<div class="library">{alternatives}</div></div>
</details>'''


def render(report, audio_url=None):
    template = Template(Path(__file__).with_name("review.html").read_text(encoding="utf-8"))
    checked = report["checked"]
    source = Path(report["source"])
    destination = source.parent / PICKS if source.name == REVIEW else source
    editable = source.name != PICKS and any(t.get("audio_hash") for t in report["tracks"])
    try:
        library = load_config().get("library")
    except (ValueError, OSError, RuntimeError):
        library = None
    repeated = {path for group in report.get("batch_matches", []) for path in group}
    albums = {a["path"]: a for a in report["albums"]}
    groups = defaultdict(list)
    counts = Counter()
    rows = []
    for track in report["tracks"]:
        path = str(release_dir(track["path"]))
        state = status(track, checked)
        groups[path].append(state)
        counts[state] += 1
        rows.append((state, path, track))
    group_ids = {path: i for i, path in enumerate(groups)}
    order = {path: i for i, path in enumerate(sorted(Path(t["path"]) for t in report["tracks"]))}
    by_priority = sorted(rows, key=lambda item: list(STATUS).index(item[0]))
    tracks = "".join(track_row(t, group_ids[path], state, t["path"] in repeated, report, library, order[Path(t["path"])], audio_url)
                     for state, path, t in by_priority)

    album_rows = []
    options = []
    for path, states in groups.items():
        label = escape(" · ".join(Path(path).parts) if path != "." else Path(report["source"]).name)
        options.append(f'<option value="{group_ids[path]}">{label}</option>')
        album = albums.get(path)
        total = len(states)
        close = states.count("close")
        other = states.count("other")
        bar = (f'<span class="bar"><i style="width:{100*close/total:.2f}%"></i>'
               f'<i style="width:{100*other/total:.2f}%"></i></span>')
        verdict = "Not checked"
        alert = bool(album and album["status"] != "no_album_match")
        if album:
            verdict = ALBUM[album["status"]]
            if alert:
                verdict += f' · {album["same_album_tracks"]}/{total}'
        count = f"{close + other} of {total}" if checked else f"{total} tracks"
        album_rows.append(f'''<div class="release">
<span class="group-name">{label}</span>{bar}<span>{count}</span>
<span class="{'alert' if alert else 'muted'}">{verdict}</span></div>''')
    warnings = []
    if report.get("warning"):
        warnings.append(report["warning"])
    if report.get("decision_warning"):
        warnings.append(report["decision_warning"])
    if report["pending_tracks"]:
        warnings.append(f'{report["pending_tracks"]} pending tracks excluded.')
    for row in report["read_errors"]:
        warnings.append(f'{row["path"]} — {row["error"]}')
    total = len(rows)
    choices = [("all", "All tracks", total)]
    if checked:
        choices += [("matched", "Candidates", report["matched_tracks"]), ("close", "Close", counts["close"]),
                    ("other", "Other", counts["other"]), ("none", "No match", counts["none"])]
    if repeated:
        choices.append(("repeat", "Repeated in batch", len(repeated)))
    filters = "".join(f'<button data-filter="{k}" aria-pressed="{str(k == "all").lower()}">{v} <b>{n}</b></button>'
                      for k, v, n in choices)
    catalogue = f'{report["catalog_tracks"]:,} library tracks' if checked else "Library not checked"
    if report.get("generated_at"):
        catalogue += ' · Catalogue dated ' + escape(str(report["generated_at"])[:10])
    editor = Path(__file__).with_name("review_editor.js").read_text(encoding="utf-8") if editable else ""
    request = """async function appRequest(action, data = {}) {
  const response = await fetch(action, {method:'POST', headers:{'Content-Type':'application/json'},
    body:JSON.stringify(data),keepalive:action === 'position'});
  const result = await response.json();
  if (!response.ok) throw new Error(result.error);
  return result;
}
""" if audio_url else ""
    return template.substitute(request=request, editor=editor, mode="app" if audio_url else "offline",
        navigation='<a href="./" style="color:#fff">← Batch overview</a>' if audio_url else "Swing music",
        policy="media-src 'self'; connect-src 'self'" if audio_url else "media-src file:",
        folder=escape(source.name), source=escape(report["source"]), destination=escape(str(destination)),
        collection=("Keep the batch files in the parent folder and remove the empty _TO_REVIEW folder."
                    if source.name == REVIEW else "Rejected MP3s stay in place."),
        blocked=int(bool(report["pending_tracks"] or report["read_errors"] or report.get("decision_warning")
                         or any(not t.get("artist") or not t.get("title") for t in report["tracks"]))),
        date=datetime.fromisoformat(report["reviewed_at"]).astimezone().strftime("%d %b %Y"),
        catalogue=catalogue, total=total, candidates=report["matched_tracks"] if checked else "—",
        close=counts["close"] if checked else "—", alerts=len(report["album_alerts"]) if checked else "—",
        warnings="".join(f'<p class="notice">{escape(w)}</p>' for w in warnings),
        albums="".join(album_rows), options="".join(options), filters=filters,
        tracks=tracks or '<p class="notice">No tagged tracks are ready for review.</p>')
