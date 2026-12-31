"""Batch-local playback, saved listening position and guarded DJ edits."""
import hashlib
import json
import os
import re
import shutil
import tempfile
from collections import Counter
from datetime import date
from pathlib import Path

from mutagen.id3 import ID3, TBPM, TCOM

from duplicates import MAX_COMPARISON_SECONDS, read_decisions, review_audio_hash, save_review
from library import CATALOG, CONFIG, ROOT, load_config, write_json
from name_hints import flat_name
from prepare import require, version
from processed import DECISIONS, PICKS, REVIEW, WORK_FILE, is_review_folder, metadata_folder
from review_html import render


def stamp(path):
    return version(path) if path.is_file() else None


def inside(root, rel):
    path = root / rel
    require(not Path(rel).is_absolute() and path.resolve() == path and path.is_relative_to(root)
            and path.is_file(), f"Missing or linked file: {rel}")
    return path


def choice(track):
    if re.fullmatch(r"wow_\d{2}", track.get("composer") or ""):
        return "wow"
    return track.get("decision", "undecided")


def guarded(root):
    require((is_review_folder(root) or root.name == PICKS) and root.resolve() == root, "Choose a local review folder.")
    config = load_config()
    for field in ("archive", "library"):
        if config.get(field):
            other = Path(config[field]).resolve()
            require(not (root.is_relative_to(other) or other.is_relative_to(root)),
                    "Keep the review folder separate from the archive and library.")
    require(not (ROOT / "reports").is_symlink() and not (ROOT / "reports").is_relative_to(root),
            "Keep reports outside the music folder.")


class Listening:
    @staticmethod
    def session_id(root):
        return hashlib.sha256(os.fsencode(root)).hexdigest()[:16]

    def __init__(self, root):
        guarded(root)
        self.root = root
        self.decisions = metadata_folder(root) / DECISIONS
        suffix = self.session_id(root)
        directory = ROOT / "reports"
        directory.mkdir(exist_ok=True)
        self.cache = directory / f"session-{suffix}.json"
        self.history = directory / f"history-{suffix}.json"
        self.bookmark = directory / f"position-{suffix}.json"
        self.tracks = {}
        self.report = {}
        self.media = {}
        self.signature = None

    def position(self):
        if self.bookmark.is_file() and not self.bookmark.is_symlink():
            return json.loads(self.bookmark.read_text())
        return {}

    def signature_now(self):
        return {"files": {str(p.relative_to(self.root)): version(p) for p in self.root.rglob("*")
                          if p.suffix.lower() == ".mp3" and p.is_file() and not p.is_symlink()},
                "comparison_seconds": MAX_COMPARISON_SECONDS,
                "settings": [stamp(CONFIG), stamp(CATALOG), stamp(metadata_folder(self.root) / WORK_FILE)],
                "decisions": stamp(self.decisions)}

    def remember(self):
        write_json(self.cache, {"signature": self.signature, "report": self.report})

    def refresh(self, force=False):
        guarded(self.root)
        sig = self.signature_now()
        if not force and sig == self.signature:
            return
        cached = {}
        if not force and self.cache.exists() and not self.cache.is_symlink():
            cached = json.loads(self.cache.read_text())
        if sig == cached.get("signature"):
            self.report = cached["report"]
        else:
            result = save_review(self.root)
            self.report = json.loads(Path(result["report"]).read_text())
            require(self.signature_now() == sig, "Batch changed during inspection. Refresh again.")
        self.signature = sig
        self.tracks = {t["path"]: t for t in self.report["tracks"]}
        self.remember()

    def summary(self):
        counts = Counter(choice(t) for t in self.tracks.values())
        total = len(self.tracks)
        issue = self.report.get("decision_warning") or self.report.get("read_errors")
        if len(self.signature["files"]) != total or any(not t.get("audio_hash") for t in self.tracks.values()):
            issue = issue or "Unprepared or unsupported MP3s remain. Check the batch before collecting picks."
        picks = [t for t in self.tracks.values() if choice(t) in ("accepted", "wow")]
        recent = {}
        if self.history.is_file() and not self.history.is_symlink():
            recent = json.loads(self.history.read_text())
        return dict(history=recent, counts=counts, total=total, picks=len(picks), complete=bool(total and not issue and
                    not counts["undecided"]), flat=bool(self.root.name != REVIEW and picks and all(t["path"] == flat_name(t) for t in picks)),
                    songs=[{"path":t["path"],"artist":t["artist"],"title":t["title"],
                            "choice":choice(t),"matches":len(t["library_matches"])} for t in self.tracks.values()],
                    matches=self.report["matched_tracks"], issue=str(issue) if issue else None,
                    position=self.position(), pending=self.report["pending_tracks"])

    def audio_url(self, root, rel):
        if not root:
            return ""
        path = Path(root) / rel
        if (Path(rel).is_absolute() or ".." in Path(rel).parts or
                path.suffix.lower() not in {".mp3", ".ogg", ".flac", ".wav", ".m4a", ".aac", ".aif", ".aiff", ".opus"}):
            return ""
        key = hashlib.sha256(os.fsencode(path)).hexdigest()
        self.media[key] = path
        return "audio/" + key

    def html(self):
        self.refresh()
        return render(self.report, audio_url=self.audio_url)

    def verify(self, rel):
        guarded(self.root)
        require(self.root.name != PICKS, "Collected tracks are read-only.")
        track = self.tracks[rel]
        path = inside(self.root, rel)
        require(version(path) == self.signature["files"][rel] and
                self.signature["decisions"] == stamp(self.decisions) and not self.decisions.is_symlink(),
                "Track or decisions changed elsewhere. Reload before editing.")
        require(track.get("audio_hash") and review_audio_hash(self.root, track) == track["audio_hash"],
                "Recording changed. Refresh before editing.")
        tags = ID3(path)
        require(str(tags.get("TCON")) == track["genre"] and str(tags.get("TCOM")) == track["composer"]
                and (track["composer"] == track["genre"] or re.fullmatch(r"wow_\d{2}", track["composer"] or "")),
                "Review the pack and composer tags first.")
        return track, path, tags

    def edit(self, data):
        rel = data["path"]
        track, path, tags = self.verify(rel)
        require(data["audio"] == track["audio_hash"] and data["before"] == choice(track)
                and str(track.get("bpm") or "") == data["previousBpm"], "Stale track. Reload this page.")
        updates = {}
        decisions = None
        if "bpm" in data:
            value = data["bpm"]
            require(value == "" or re.fullmatch(r"[1-9][0-9]{0,2}", value), "Use a BPM from 1 to 999.")
            tags.delall("TBPM")
            if value:
                tags.add(TBPM(encoding=3, text=value))
            updates["bpm"] = value
        else:
            action = data["choice"]
            require(action in {"wow", "accepted", "rejected", "undecided"}, "Invalid choice.")
            composer = date.today().strftime("wow_%y") if action == "wow" else track["genre"]
            changed = composer != track["composer"]
            if changed:
                tags.add(TCOM(encoding=3, text=composer))
                updates["composer"] = composer
            selected = "accepted" if action == "wow" else action
            decisions = read_decisions(self.root)
            decisions[rel] = dict(decisions.get(rel, {}), audio_hash=track["audio_hash"],
                                  decision=selected, wow=action == "wow")
        if updates:
            with tempfile.TemporaryDirectory(dir=path.parent, prefix=".swing-edit-") as directory:
                tmp = Path(directory) / path.name
                shutil.copy2(path, tmp)
                tags.save(tmp)
                check = ID3(tmp)
                require(review_audio_hash(self.root, dict(track, path=str(tmp.relative_to(self.root))))
                        == track["audio_hash"] and str(check["TCOM"]) == updates.get("composer", track["composer"])
                        and str(check.get("TBPM", "")) == str(updates.get("bpm", track.get("bpm")) or ""),
                        "Tag verification failed.")
                self.verify(rel)
                # Keep the previous inode available until both writes succeed.
                backup = Path(directory) / "previous"
                os.link(path, backup)
                os.replace(tmp, path)
                try:
                    if decisions is not None:
                        write_json(self.decisions, {"version": 1, "tracks": decisions})
                except BaseException:
                    os.replace(backup, path)
                    raise
            updates["size_bytes"] = path.stat().st_size
        elif decisions is not None:
            write_json(self.decisions, {"version": 1, "tracks": decisions})
        if decisions is not None:
            updates["decision"] = selected
        track.update(updates)
        self.signature["files"][rel] = version(path)
        self.signature["decisions"] = stamp(self.decisions)
        self.remember()
        return {"composer": track["composer"], "bpm": str(track.get("bpm") or "")}

    def purge(self, data):
        require(self.signature_now() == self.signature and self.summary()["complete"],
                "Batch changed or incomplete. Refresh before deleting.")
        choices = read_decisions(self.root)
        targets = {p: t["audio_hash"] for p, t in self.tracks.items() if choice(t) == "rejected"}
        require(targets and targets == data["targets"], "Rejected list changed. Refresh before deleting.")
        for rel, audio in targets.items():
            self.verify(rel)
            entry = choices[rel]
            require(entry["decision"] == "rejected" and entry["audio_hash"] == audio and entry["wow"] is False,
                    "Rejected track changed.")
        try:
            for rel in targets:
                _, path, _ = self.verify(rel)
                path.unlink()
                del choices[rel]
        finally:
            write_json(self.decisions, {"version": 1, "tracks": choices})
            self.refresh(True)
        return {"deleted": len(targets)}
