"""Read-only, offline migration preview and copy receipt."""
from collections import defaultdict
from html import escape
from pathlib import Path


def render_migration(report):
    counts = report["summary"]
    copied = report["copied"]
    title = "Library copy receipt" if copied else "Library migration preview"
    groups = defaultdict(list)
    for row in report["files"]:
        groups[(row["folder"], row["artist"], row["reason"])].append(row)
    parts = [f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>{title}</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;color:#152f30;background:#faf8f1;font:15px/1.5 system-ui,sans-serif;overflow-wrap:anywhere}}
header{{background:#103b3b;color:white;border-bottom:4px solid #dfa551}}header div,main{{max-width:1080px;margin:auto;padding:24px}}
h1,h2{{font:normal 36px Georgia,serif;margin:6px 0}}h2{{font-size:25px}}header b{{color:#f6c982;text-transform:uppercase;letter-spacing:2px;font-size:12px}}
p{{margin:8px 0 14px}}header p{{color:#cde2d9;margin-bottom:0}}section{{margin:28px 0}}
article{{display:grid;grid-template-columns:1fr 1fr 125px;gap:20px;border-bottom:1px solid #dadbd0;padding:12px}}
article:nth-child(even){{background:#fffef9}}small,summary{{color:#536660}}small{{display:block}}
summary{{cursor:pointer}}strong{{color:#11655d}}.alert{{color:#a13e23}}.summary{{display:flex;flex-wrap:wrap;gap:10px 26px;font-weight:600}}
@media(max-width:700px){{article{{grid-template-columns:1fr;gap:6px}}h1{{font-size:28px}}}}
</style>
<header><div><b>Swing music &nbsp; / &nbsp; {escape(Path(report["source"]).name)}</b>
<h1>{title}</h1><p>{escape(report["library"])}</p></div></header><main>
<div class="summary"><strong>{counts.get("new",0)} {"copied" if copied else "to copy"}</strong>
<span>{counts["renamed"]} renamed for collisions</span><span>{counts["similar"]} possible matches</span>
<span>{counts.get("identical",0)} identical</span><span>{len(report["skipped"])} excluded</span></div>"""]
    if report.get("blocked"):
        parts.append(f'<p class="alert">{escape(report["blocked"])}</p>')
    elif not copied:
        parts.append("<p>No music changed. Copies require approval. The review folder stays intact.</p>")
    for (folder, artist, reason), rows in groups.items():
        label = folder or "Choose a folder"
        history = rows[0]["history"]
        description = {"artist": "Artist folder", "chosen": "Selected destination",
                       "choose_folder": "No clear artist folder", "catalogue": "Suggested from catalogue"}[reason]
        parts.append(f'<section><h2>{escape(artist)} → {escape(label)}</h2><p>{description}</p>')
        if history:
            evidence = " · ".join(f"{escape(k)} ({v})" for k, v in sorted(history.items(), key=lambda x: -x[1]))
            parts.append(f'<p><small>Previous locations &nbsp; {evidence}</small></p>')
        for row in rows:
            dest = row["destination"]
            name = Path(dest).name if dest else row["flat_name"]
            status = {"identical": "Skip identical", "new": "Copied" if copied else "Copy",
                      "needs_folder": "Choose folder"}[row["status"]]
            if dest and Path(dest).parent.name != folder:
                name = dest
            details = ""
            if row.get("similar"):
                details = '<details><summary class="alert">Similar library files</summary>'
                for match in row["similar"]:
                    diff = match["difference_seconds"]
                    delta = f" · Δ {diff:g} s" if diff is not None else ""
                    details += f'<small>{escape(match["path"])}{delta}</small>'
                details += "</details>"
            parts.append(f'<article><div><small>{escape(row["path"])}</small></div>'
                         f'<div><b>{escape(name)}</b>{details}</div>'
                         f'<div><strong>{status}</strong><small>{row["selection"].upper()}</small></div></article>')
        parts.append("</section>")
    if report.get("available_styles"):
        parts.append("<p>Available style folders</p>" + " · ".join(map(escape, report["available_styles"])))
    if report["skipped"]:
        parts.append("<details><summary>Excluded tracks</summary>")
        parts.extend(f'<p>{escape(x["path"])} · {x["status"].replace("_"," ")}</p>' for x in report["skipped"])
        parts.append("</details>")
    return "".join(parts) + "</main></html>"
