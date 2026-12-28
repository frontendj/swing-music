"""Preview one card of audio work, then create new copies on explicit approval."""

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

from processed import AUDIO, inventory
from swing import read_track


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


def preview(plan):
    source = Path(plan["source"]).expanduser().resolve(strict=True)
    target = Path(plan["destination"]).expanduser().absolute()
    require(not target.is_symlink(), "Destination cannot be a symlink")
    target = target.resolve()
    require(source.is_dir() and target.parent.is_dir() and not target.exists()
            and not target.is_relative_to(source), "Choose a new folder outside the source")
    action = plan["action"]
    require(action in {"convert", "split", "fix_extension", "tag"}, "Unknown preparation action")
    require(isinstance(plan["files"], list) and plan["files"], "Empty file list")

    active, _ = inventory(source)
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
        elif action == "tag":
            require(mp3 and src.suffix.lower() == ".mp3", "Prepare MP3 tracks before tagging")
            validate_tags(entry["tags"])
        else:
            start, end = float(entry["start"]), float(entry["end"])
            require(math.isfinite(end) and 0 <= start < end <= duration + .1,
                    f"Invalid segment boundaries for {src}")
            duration = end - start
        jobs.append((src, out, mp3, start, duration, entry.get("tags")))

    # Bind the preview to the paths, operation, filenames, boundaries and source versions.
    versions = [(str(p), p.stat().st_size, p.stat().st_mtime_ns) for p in inputs]
    pack = date.today().strftime("pack_%m.%y") if action == "tag" else None
    signature = json.dumps([plan, str(target), versions, pack], sort_keys=True).encode()
    card = {"action": action, "source": str(source), "destination": str(target),
            "inputs": len(inputs), "outputs": len(jobs), "example": plan["files"][0],
            "token": hashlib.sha256(signature).hexdigest()[:24]}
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
    elif action == "convert":
        question = f"Convert {inputs} to {outputs}?"
    elif action == "split":
        question = f"Split {inputs} into {outputs} at the reviewed times?"
    else:
        question = f"File and tag {outputs} with {card['pack']} and clear BPM on the copies?"
    title = f"{question}\n{card['source']} → {card['destination']}\nOriginals stay in place."
    return {"questions": [{"title": title, "options": ["Approve", "Change", "Skip", "Stop"]}]}


def render(card, src, out, mp3, start, duration, tags):
    action = card["action"]
    out.parent.mkdir(parents=True, exist_ok=True)
    if action in {"fix_extension", "tag"}:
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


def apply(card, jobs):
    target = Path(card["destination"])
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        stage = Path(tmp)
        for src, rel, *details in jobs:
            render(card, src, stage / rel, *details)
        # Reserve an entirely new directory only after every output has passed.
        target.mkdir()
        # The staging directory shares the same filesystem. Publish the full set at once.
        stage.rename(target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan", type=Path)
    parser.add_argument("--approve", help="Preview token for the exact user-approved operation")
    args = parser.parse_args()
    try:
        card, jobs = preview(json.loads(args.plan.read_text(encoding="utf-8")))
        if args.approve is not None:
            require(args.approve == card["token"], "Preview has changed. Review the new card.")
            apply(card, jobs)
        else:
            card["confirmation"] = confirmation(card)
        print(json.dumps(dict(card, applied=args.approve is not None), ensure_ascii=False))
    except (ValueError, KeyError, TypeError, OSError, MutagenError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
