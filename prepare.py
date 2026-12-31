"""Preview one card of audio work, then update one working folder on explicit approval."""

import argparse
import hashlib
import json
import math
import re
import shutil
import subprocess
import tempfile
import unicodedata
from datetime import date
from pathlib import Path

from mutagen import MutagenError
from mutagen.id3 import COMM, Frames
from mutagen.mp3 import MP3

from duplicates import save_review
from processed import AUDIO, PICKS, WORK_FILE, inventory, is_review_folder, original_folder, release_dir, review_folder
from swing import normal, read_track


def require(condition, message):
    if not condition:
        raise ValueError(message)


def relative(name):
    path = Path(name)
    require(path.parts and not path.is_absolute() and ".." not in path.parts,
            f"Expected a relative path within the selected folder: {name}")
    return path


TAG_FIELDS = {"artist": "TPE1", "title": "TIT2", "album": "TALB", "year": "TDRC",
              "track": "TRCK", "disc": "TPOS"}


def validate_tags(fields):
    require(isinstance(fields, dict) and set(fields) == set(TAG_FIELDS) | {"comment"}
            and all(isinstance(v, str) and "\x00" not in v for v in fields.values()),
            "Supply reviewed artist, title, album, year, track, disc and comment strings")
    require(fields["artist"].strip() and fields["title"].strip(), "Review artist and title")
    require(not fields["year"] or re.fullmatch(r"[0-9]{4}", fields["year"]), "Check year")
    for field in ("track", "disc"):
        require(not fields[field] or re.fullmatch(r"\d+(/\d+)?", fields[field]), f"Check {field}")


def tag_copy(out, fields, pack):
    audio = MP3(out)
    if audio.tags is None:
        audio.add_tags()
    tags = audio.tags
    for name, frame in TAG_FIELDS.items():
        tags.delall(frame)
        if fields[name]:
            tags.add(Frames[frame](encoding=3, text=fields[name]))
    if credit := fields["comment"].strip():
        old = next((f for f in tags.getall("COMM") if not f.desc), None)
        if old is None:
            tags.add(COMM(encoding=3, lang="eng", desc="", text=credit))
        elif credit not in str(old):
            old.text = [credit + " — " + str(old)]
            old.encoding = 3
    for key in ("TCON", "TCOM"):
        tags.add(Frames[key](encoding=3, text=pack))
    tags.delall("TBPM")
    for frame in tags.getall("TXXX"):
        if frame.desc.upper() in {"BPM", "FBPM", "FBPM2", "DATE", "WM/COMPOSER"}:
            del tags[frame.HashKey]
    audio.save()
    saved = MP3(out).tags
    for name, frame in TAG_FIELDS.items():
        require(str(saved.get(frame, "")) == fields[name], f"Check saved {name} in {out}")
    require(str(saved["TCON"]) == str(saved["TCOM"]) == pack and "TBPM" not in saved,
            f"Check DJ tags in {out}")


def version(path):
    stat = path.stat()
    return [stat.st_ino, stat.st_size, stat.st_mtime_ns]


def workspace(plan, source):
    in_place = is_review_folder(source)
    target = source if in_place else review_folder(source)
    require(source.name != PICKS and not (target.parent / PICKS).exists(),
            "This batch already has _TO_LIBRARY. Open it for migration.")
    requested = Path(plan.get("destination", target)).expanduser().absolute()
    require(requested.resolve() == target and not requested.is_symlink() and not target.is_symlink(),
            f"Use the batch working folder: {target}")
    require(not in_place or plan["action"] == "tag", "Prepare tracks from the original folder")
    state = {"original": source.name, "pending": {}}
    if target.exists():
        marker = target / WORK_FILE
        require(marker.is_file() and not marker.is_symlink(),
                f"Existing folder is not managed by swing-music: {target}")
        state = json.loads(marker.read_text(encoding="utf-8"))
        require(isinstance(state, dict) and state.get("original") == original_folder(target).name
                and isinstance(state.get("pending"), dict), "Invalid working folder record")
    return target, state


def preview(plan):
    source = Path(plan["source"]).expanduser().resolve(strict=True)
    require(source.is_dir() and source.name, "Choose a music folder")
    target, state = workspace(plan, source)
    in_place = source == target
    action = plan["action"]
    require(action in {"convert", "split", "fix_extension", "copy_mp3", "tag"}, "Unknown preparation action")
    require(isinstance(plan["files"], list) and plan["files"], "Empty file list")

    active, skipped = inventory(source)
    if not in_place:
        skipped = inventory(target)[1] if target.exists() else []
    protected = {normal(row["path"]) for row in skipped}
    allowed = set(active)
    inputs, outputs, jobs = {}, set(), []
    for entry in plan["files"]:
        src = source / relative(entry["input"])
        out = relative(entry["output"])
        require(src in allowed and src.resolve() == src and src.suffix.lower()[1:] in AUDIO,
                f"Missing, linked or already processed input: {src}")
        key = unicodedata.normalize("NFC", out.as_posix()).casefold()
        require(key not in outputs and out.suffix.lower() == ".mp3", f"Invalid or duplicate output: {out}")
        outputs.add(key)
        require(normal(out.parts[0]) not in {WORK_FILE, ".previous"}, f"Reserved output path: {out}")
        dest = target / out
        require(dest.resolve() == dest and not dest.is_symlink(), f"Linked output: {out}")
        require(normal(release_dir(out).as_posix()) not in protected, f"Already processed: {out}")
        require(not dest.exists() or (in_place and dest == src), f"Output already exists: {out}")
        if in_place:
            rel = src.relative_to(target).as_posix()
            require(src not in inputs and state["pending"].get(rel) == version(src),
                    f"Expected an unchanged working copy: {rel}")
        if src not in inputs:
            inputs[src] = read_track(src, source)
        meta = inputs[src]
        mp3 = meta.get("detected_format") == "mp3"
        require(action == "split" or meta.get("chapters", 0) <= 1, "Review the chapters first")
        start, duration = 0, meta["duration_seconds"]
        if action == "convert":
            require(not mp3, "Already MP3. Do not re-encode.")
        elif action == "fix_extension":
            require(mp3 and src.suffix.lower() != ".mp3", "Expected MP3 audio under another suffix")
        elif action in {"tag", "copy_mp3"}:
            require(mp3 and src.suffix.lower() == ".mp3", "Expected an individual MP3 track")
            if action == "tag":
                validate_tags(entry["tags"])
        else:
            start, end = float(entry["start"]), float(entry["end"])
            require(math.isfinite(end) and 0 <= start < end <= duration + .1,
                    f"Invalid segment boundaries for {src}")
            duration = end - start
        jobs.append((src, out, mp3, start, duration, entry.get("tags")))

    if action == "tag":
        # A pack label would make any other pending tracks in the output release invisible.
        remaining = set(state["pending"])
        if in_place:
            remaining.difference_update(p.relative_to(target).as_posix() for p in inputs)
        unfinished = {normal(release_dir(p).as_posix()) for p in remaining}
        require(not any(normal(release_dir(out).as_posix()) in unfinished for _, out, *_ in jobs),
                "Finish the entire release together before setting pack labels")

    # Bind the preview to the paths, operation, filenames, boundaries and source versions.
    versions = [(str(p), version(p)) for p in inputs]
    pack = date.today().strftime("pack_%m.%y") if action == "tag" else None
    receipt = version(target / WORK_FILE) if target.exists() else None
    signature = json.dumps([plan, str(target), versions, pack, receipt], sort_keys=True).encode()
    card = {"action": action, "source": str(source), "destination": str(target),
            "inputs": len(inputs), "outputs": len(jobs), "example": plan["files"][0],
            "token": hashlib.sha256(signature).hexdigest()[:24]}
    card["in_place"] = in_place
    if pack:
        card["pack"] = pack
    return card, jobs


def confirmation(card):
    """Build the choice prompt for the host. Only the host can display it."""
    n, m = card["inputs"], card["outputs"]
    inputs = f"{n} file" if n == 1 else f"{n} files"
    outputs = f"{m} MP3" if m == 1 else f"{m} MP3s"
    action = card["action"]
    if action == "fix_extension":
        question = f"Copy {inputs} with corrected .mp3 extensions without re-encoding?"
    elif action == "copy_mp3":
        question = f"Copy {inputs} to the review folder without re-encoding?"
    elif action == "convert":
        question = f"Convert {inputs} to {outputs}?"
    elif action == "split":
        question = f"Split {inputs} into {outputs} at the reviewed times?"
    else:
        question = f"File and tag {outputs} with {card['pack']} and clear BPM on the copies?"
    if card["in_place"]:
        question = f"Tag and rename {outputs} in place with {card['pack']} and clear BPM?"
        location = card["destination"]
    else:
        location = f"{card['source']} → {card['destination']}"
    title = f"{question}\n{location}\nOriginals stay in place."
    return {"questions": [{"title": title, "options": ["Approve", "Change", "Skip", "Stop"]}]}


def render(card, src, out, mp3, start, duration, tags):
    action = card["action"]
    out.parent.mkdir(parents=True, exist_ok=True)
    if action in {"fix_extension", "copy_mp3", "tag"}:
        shutil.copyfile(src, out)
        if action == "tag":
            tag_copy(out, tags, card["pack"])
    else:
        cmd = ["ffmpeg", "-v", "error", "-nostdin", "-xerror", "-n", "-protocol_whitelist", "file"]
        if action == "split":
            cmd += ["-ss", str(start)]
        cmd += ["-i", str(src), "-map", "0:a:0", "-map_metadata", "0", "-map_chapters", "-1"]
        if action == "split":
            cmd += ["-t", str(duration)]
        if mp3:
            cmd += ["-c:a", "copy"]
        else:
            cmd += ["-c:a", "libmp3lame"]
            cmd += ["-q:a", "0"] if src.suffix.lower() == ".m4a" else ["-b:a", "320k"]
        subprocess.run([*cmd, str(out)], check=True)
    require(abs(MP3(out).info.length - duration) < .35, f"Check output duration for {src}")
    subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-xerror", "-f", "mp3",
                    "-i", str(out), "-map", "0:a:0", "-f", "null", "-"], check=True)


def publish(target, stage, jobs, in_place):
    # Only planned working files can be replaced. Leave unrelated files and artwork alone.
    backup = stage / ".previous"
    moved, added = [], []
    try:
        if in_place:
            backup.mkdir()
            for src, *_ in jobs:
                saved = backup / str(len(moved))
                src.rename(saved)
                moved.append((src, saved))
        for _, rel, *_ in jobs:
            out = target / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            require(out.resolve() == out, f"Linked output: {out}")
            # The stage and working folder share a filesystem. link() never overwrites.
            out.hardlink_to(stage / rel)
            added.append(out)
        (stage / WORK_FILE).replace(target / WORK_FILE)
    except BaseException:
        for out in reversed(added):
            out.unlink()
        for src, saved in reversed(moved):
            saved.rename(src)
        raise
    for src, _ in moved:
        folder = src.parent
        while folder != target:
            try:
                folder.rmdir()
            except OSError:
                break  # Other tracks or artwork remain here.
            folder = folder.parent


def apply(plan, card, jobs):
    source = Path(card["source"])
    target = Path(card["destination"])
    with tempfile.TemporaryDirectory(dir=target.parent, prefix=".swing-") as tmp:
        stage = Path(tmp)
        for src, rel, *details in jobs:
            render(card, src, stage / rel, *details)
        # Recheck source versions, pending files and collisions after rendering.
        require(preview(plan)[0]["token"] == card["token"], "Batch changed during processing")
        _, state = workspace(plan, source)
        if source == target:
            for src, *_ in jobs:
                del state["pending"][src.relative_to(target).as_posix()]
        elif card["action"] != "tag":
            for _, rel, *_ in jobs:
                state["pending"][rel.as_posix()] = version(stage / rel)
        if not card["in_place"]:
            prepared = state.setdefault("prepared", {})
            for src, *_ in jobs:
                prepared[src.relative_to(source).as_posix()] = version(src)
        (stage / WORK_FILE).write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
        if target.exists():
            publish(target, stage, jobs, source == target)
        else:
            target.mkdir()
            stage.rename(target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--approve", help="Preview token for the exact user-approved operation")
    args = parser.parse_args()
    try:
        plan = json.loads(args.plan.read_text(encoding="utf-8"))
        card, jobs = preview(plan)
        if args.approve is not None:
            require(args.approve == card["token"], "Preview has changed. Review the new card.")
            apply(plan, card, jobs)
            if card["action"] == "tag":
                # The files are already published. A failed lookup must not prompt a repeat tag.
                try:
                    card["duplicates"] = save_review(Path(card["destination"]))
                except Exception as exc:
                    card["duplicates"] = {"checked": False, "warning": f"Report unavailable: {exc}"}
        else:
            card["confirmation"] = confirmation(card)
        print(json.dumps(dict(card, applied=args.approve is not None), ensure_ascii=False))
    except (ValueError, KeyError, TypeError, OSError, MutagenError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
