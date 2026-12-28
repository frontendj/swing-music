#!/usr/bin/env python3
"""Scan a swing MP3 library and write a JSON catalogue of song tags."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from mutagen import File as MutagenFile

FRAME_TO_FIELD = {
    "TIT2": "title",
    "TPE1": "artist",
    "TPE2": "album_artist",
    "TALB": "album",
    "TOPE": "original_artist",
    "TRCK": "track",
    "TPOS": "disc",
    "TDRC": "year",
    "TYER": "year",
    "TDRL": "release_date",
    "TDOR": "original_date",
    "TORY": "original_date",
    "TCON": "genre",
    "TCOM": "composer",
    "TIT1": "grouping",
    "TIT3": "subtitle",
    "TBPM": "bpm",
    "TKEY": "key",
    "TMOO": "mood",
    "TPUB": "publisher",
    "TCOP": "copyright",
    "TCMP": "compilation",
    "TLAN": "language",
    "TEXT": "lyricist",
    "TPE3": "conductor",
    "TPE4": "remixer",
    "TSRC": "isrc",
    "TSOA": "album_sort",
    "TSOP": "artist_sort",
    "TSOT": "title_sort",
}

TXXX_TO_FIELD = {
    "TRACKTOTAL": "track_total",
    "TOTALTRACKS": "track_total",
    "DISCTOTAL": "disc_total",
    "TOTALDISCS": "disc_total",
    "ALBUM ARTIST": "album_artist",
    "ALBUMARTIST": "album_artist",
    "ENSEMBLE": "ensemble",
    "MUSICBRAINZ ALBUM ID": "musicbrainz_album_id",
    "MUSICBRAINZ ARTIST ID": "musicbrainz_artist_id",
    "#HELIUM COMMENT": "helium_comment",
    "#HELIUM FEATURED ARTIST": "featured_artist",
    "COMMENT": "comment",
    "DATE": "year",
    "LABEL": "publisher",
    "ISRC": "isrc",
    "FBPM": "bpm",
    "MOOD": "mood",
    "STYLE": "style",
    "NOTES": "notes",
    "DESCRIPTION": "description",
    "ENGINEER": "engineer",
    "RATING": "rating_text",
    "SERATO_PLAYCOUNT": "play_count",
    "TCMP": "compilation",
    "FBPM2": "bpm",
    "TOLY": "lyricist",
    "WM/COMPOSER": "composer",
    "WM/PUBLISHER": "publisher",
    "WM/ALBUMARTIST": "album_artist",
    "WM/PROVIDERSTYLE": "style",
}

# Substrings matched case-insensitively against TXXX descriptions and leftover frame ids.
TECHNICAL_MARKERS = (
    "replaygain",
    "mp3gain",
    "beaTunes",
    "analysisdate",
    "bitrate",
    "filesize",
    "duration",
    "peakvalue",
    "averagelevel",
    "encoded",
    "encoder",
    "wmfsdk",
    "accuraterip",
    "ripping",
    "rip date",
    "itunes",
    "soundjam",
    "discid",
    "fingerprint",
    "quality",
    "isvbr",
    "seekable",
    "stridable",
    "broadcast",
    "is_protected",
    "is_trusted",
    "hasaudio",
    "hasimage",
    "hasscript",
    "hasvideo",
    "currentbitrate",
    "optimalbitrate",
    "hasattached",
    "can_skip",
    "hasarbitrary",
    "hasfiletransfer",
    "containerformat",
    "deviceconformance",
    "ct_gapless",
    "gsst",
    "gstd",
    "segments",
    "similarities",
    "danceability",
    "bpmalgorithm",
    "traktorpeak",
    "traktorperceived",
    "traktorid",
    "pz tageditor",
    "major_brand",
    "minor_version",
    "compatible_brands",
    "buycdurl",
    "tool name",
    "tool version",
    "wm/tool",
    "wm/encoding",
    "wm/mediaprimary",
    "wm/uniquefile",
    "wm/container",
    "wm/tracknumber",
    "ovi/",
    "musicmagic",
    "umg download",
    "cover",
    "temp8",
    "fbpmquality",
    "tofn",
    "tdtg",
    "link",
    "post date",
    "tmed",
    "itun",
    "pztageditor",
    "wm/provider",
    "wxxx",
    "wcom",
    "woar",
    "woaf",
    "wcop",
    "wpub",
    "wpay",
    "wors",
    "woas",
)

SKIP_COMM = {
    "iTunNORM",
    "iTunSMPB",
    "iTunPGAP",
    "iTunes_CDDB_IDs",
    "iTunes_CDDB_1",
    "iTunes_CDDB_TrackNumber",
    "SoundJam_CDDB_1",
    "SoundJam_CDDB_TrackNumber",
    "CDDB Disc ID",
    "Media Jukebox: Replay Gain",
    "Media Jukebox: Peak Level",
    "Media Jukebox: Tool Version",
    "Media Jukebox: Tool Name",
    "MusicMatch_Path",
    "MusicMatch_Serial",
    "MusicMatch_Bio",
}

CUSTOM_COMM = {
    "Songs-DB_Custom1": "custom1",
    "Songs-DB_Custom2": "custom2",
    "Songs-DB_Custom3": "custom3",
    "Songs-DB_Custom4": "custom4",
    "Songs-DB_Occasion": "occasion",
    "Songs-DB_Preference": "preference",
    "MusicMatch_Preference": "preference",
    "MusicMatch_Mood": "mood",
    "MusicMatch_Situation": "situation",
    "Media Jukebox: Album Artist": "album_artist",
    "Media Jukebox: Rating": "media_jukebox_rating",
    "Media Jukebox: Intensity": "intensity",
    "Media Jukebox: Provider": "provider",
}

PRIMARY_COMMENT_DESCS = {"", None, "ID3v1 Comment"}


def is_technical(name: str) -> bool:
    lowered = name.lower()
    return any(marker.lower() in lowered for marker in TECHNICAL_MARKERS)


def text_of(frame) -> str | None:
    if hasattr(frame, "text"):
        parts = [str(t).strip() for t in frame.text if str(t).strip()]
        return " / ".join(parts) if parts else None
    if hasattr(frame, "url"):
        url = str(frame.url).strip()
        return url or None
    return None


def popm_stars(rating: int) -> int | None:
    if rating <= 0:
        return 0
    # ID3 POPM 0–255 → 1–5 stars (Windows/MediaMonkey-style bands).
    bands = (1, 64, 128, 196, 255)
    for stars, ceiling in enumerate(bands, start=1):
        if rating <= ceiling:
            return stars
    return 5


def audio_files(root, extensions):
    def fail(error):
        raise error  # An inaccessible subdirectory must not look like deleted tracks.

    files = []
    for directory, _, names in os.walk(root, onerror=fail):
        for name in names:
            if name.startswith("._") or Path(name).suffix.lower()[1:] not in extensions:
                continue
            path = Path(directory) / name
            if not path.is_symlink():
                files.append(path)
    return sorted(files, key=lambda p: str(p).casefold())


def basic_tags(audio):
    tags = audio.tags or {}
    track = {"duration_seconds": round(audio.info.length, 3)}
    chapters = getattr(audio, "chapters", None)
    if chapters:
        track["chapters"] = len(chapters)
    for key, aliases in {
        "artist": ("artist", "TPE1", "Author"), "title": ("title", "TIT2", "Title"),
        "album": ("album", "TALB", "WM/AlbumTitle"),
        "album_artist": ("albumartist", "TPE2", "WM/AlbumArtist"),
        "track": ("tracknumber", "TRCK", "WM/TrackNumber"),
        "genre": ("genre", "TCON", "WM/Genre"),
        "composer": ("composer", "TCOM", "WM/Composer"),
        "comment": ("comment", "description"), "bpm": ("bpm", "TBPM"),
        "disc": ("discnumber", "TPOS"), "year": ("date", "TDRC"),
    }.items():
        for alias in aliases:
            value = tags.get(alias)
            if value:
                track[key] = str(value[0] if isinstance(value, list) else value).strip()
                break
    return track


def extract_track(path: Path, root: Path, *, audio=None) -> dict:
    rel = path.relative_to(root).as_posix()
    record: dict = {
        "path": rel,
        "filename": path.name,
        "folder": path.parent.relative_to(root).as_posix() if path.parent != root else "",
    }

    if audio is None:
        easy = path.suffix.lower() != ".mp3"
        audio = MutagenFile(path, easy=easy)
        if audio is None:
            raise RuntimeError("unrecognised file")
        if easy:
            return {**record, **basic_tags(audio)}

    info = getattr(audio, "info", None)
    if info is not None and getattr(info, "length", None):
        record["duration_seconds"] = round(float(info.length), 3)

    tags = audio.tags
    if tags is None:
        return record

    if hasattr(tags, "getall") and (chapters := tags.getall("CHAP")):
        record["chapters"] = len(chapters)

    comments: dict[str, str] = {}
    extra: dict[str, str] = {}

    for frame in tags.values():
        frame_id = getattr(frame, "FrameID", None) or type(frame).__name__[:4]
        desc = getattr(frame, "desc", None)

        if frame_id in {"APIC", "GEOB", "PRIV", "MCDI", "UFID", "TLEN", "TSSE", "TENC", "TFLT", "USER"}:
            continue

        if frame_id == "TXXX":
            label = (desc or "").strip()
            if not label or is_technical(label):
                continue
            value = text_of(frame)
            if not value:
                continue
            field = TXXX_TO_FIELD.get(label.upper())
            if field and field not in record:
                record[field] = value
            else:
                extra[label] = value
            continue

        if frame_id == "COMM":
            label = desc if desc is not None else ""
            if label in SKIP_COMM:
                continue
            value = text_of(frame)
            if not value:
                continue
            custom_field = CUSTOM_COMM.get(label)
            if custom_field:
                if custom_field not in record:
                    record[custom_field] = value
                continue
            if label in PRIMARY_COMMENT_DESCS:
                existing = record.get("comment")
                if not existing or (label == "" and len(value) > len(str(existing))):
                    record["comment"] = value
                elif existing and value != existing:
                    comments["ID3v1 Comment" if label == "ID3v1 Comment" else "comment_alt"] = value
            else:
                comments[label] = value
            continue

        if frame_id == "USLT":
            value = text_of(frame)
            if value:
                record["lyrics"] = value
            continue

        if frame_id == "POPM":
            rating = getattr(frame, "rating", None)
            if rating is not None:
                record["rating"] = int(rating)
                record["rating_stars"] = popm_stars(int(rating))
            count = getattr(frame, "count", None)
            if count:
                record["play_count"] = int(count)
            continue

        if frame_id == "PCNT":
            count = getattr(frame, "count", None)
            if count is not None:
                record["play_count"] = int(count)
            continue

        field = FRAME_TO_FIELD.get(frame_id)
        if field:
            value = text_of(frame)
            if value and field not in record:
                record[field] = value
            continue

        value = text_of(frame)
        leftover = frame_id if not desc else f"{frame_id}:{desc}"
        if value and not is_technical(leftover):
            extra[leftover] = value

    if comments:
        record["comments"] = comments
    if extra:
        record["extra"] = extra
    return record


def catalogue(root: Path, *, extensions=("mp3",), previous=None) -> dict:
    files = audio_files(root, extensions)
    previous = previous or {}
    reused = 0
    tracks = []
    errors = []
    total = len(files)

    for i, path in enumerate(files, start=1):
        if i % 500 == 0 or i == total:
            print(f"  {i}/{total}", file=sys.stderr)
        rel = path.relative_to(root).as_posix()
        stat = path.stat()
        old = previous.get(rel)
        if old and old.get("size_bytes") == stat.st_size and old.get("mtime_ns") == stat.st_mtime_ns:
            tracks.append(old)
            reused += 1
            continue
        try:
            track = extract_track(path, root)
            track.update(size_bytes=stat.st_size, mtime_ns=stat.st_mtime_ns)
            tracks.append(track)
        except Exception as exc:
            errors.append({"path": rel, "error": f"{type(exc).__name__}: {exc}"})

    def filled(field: str) -> int:
        return sum(1 for t in tracks if t.get(field))

    return {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": root.resolve().name or root.anchor,
        "track_count": len(tracks),
        "reused": reused,
        "error_count": len(errors),
        "stats": {
            "with_title": filled("title"),
            "with_artist": filled("artist"),
            "with_album": filled("album"),
            "with_year": filled("year"),
            "with_genre": filled("genre"),
            "with_bpm": filled("bpm"),
            "with_comment": filled("comment"),
            "with_grouping": filled("grouping"),
            "with_original_artist": filled("original_artist"),
        },
        "tracks": tracks,
        "errors": errors,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("folder", nargs="?", type=Path, help="Folder to scan recursively")
    source.add_argument("--root", type=Path, help="Alternative to the folder argument")
    parser.add_argument("--out", type=Path, help="JSON output (default: FOLDER/catalog.json)")
    args = parser.parse_args()

    root = (args.folder or args.root).expanduser().resolve()
    if not root.is_dir():
        sys.exit(f"Library folder not found: {root}")

    out = args.out.expanduser().resolve() if args.out else root / "catalog.json"
    if out.suffix.lower() == ".mp3" or out.is_dir():
        parser.error("Choose a catalogue output file, not an MP3 or directory.")

    print(f"Scanning {root}", file=sys.stderr)
    data = catalogue(root)

    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(
        f"Wrote {data['track_count']} tracks, {data['error_count']} errors → {out}",
        file=sys.stderr,
    )
    print("Stats:", json.dumps(data["stats"]), file=sys.stderr)


if __name__ == "__main__":
    main()
