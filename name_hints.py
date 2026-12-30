"""Read candidate tags from paths without altering embedded metadata."""

import re
import unicodedata
from pathlib import Path


DISC = re.compile(r"(?:cd|disc|disk)[ _-]*0*(\d+)", re.I)
DATE_PREFIX = re.compile(r"^(?:19|20)\d{2}\s+-\s+")
GENERIC = {"various artists", "va", "various", "different", "unknown artist", "music"}


def folder_hints(root_name, path):
    hints = {}
    folder = path.parent
    if disc := DISC.fullmatch(folder.name):
        hints["disc"] = disc[1]
        folder = folder.parent
    name = folder.name or root_name
    if name.startswith("_") or name.casefold() in GENERIC or DISC.fullmatch(name):
        return hints
    # A folder year can describe a reissue. Keep the original path as evidence.
    album = DATE_PREFIX.sub("", name)
    artist = folder.parent.name
    if not artist and " - " in album:
        artist, album = album.split(" - ", 1)
    elif not folder.parts and album == name:
        return hints  # The selected root may just be an inbox.
    if artist and artist.casefold() not in GENERIC and not artist.startswith("_"):
        hints["artist"] = artist
        credit, sep, remainder = album.partition(" - ")
        if sep and re.match(re.escape(artist) + r"(?:$|,|\s+(?:&|and\b|jazz band\b|orchestra\b))", credit, re.I):
            album = remainder
            if credit.casefold() != artist.casefold():
                hints["comment"] = credit
    hints["album"] = album
    return hints


def candidate(track, key):
    return track.get(key) or track.get("suggestions", {}).get(key, {}).get("value", "")


def agrees(key, tag, name):
    if key == "track":
        return tag.partition("/")[0].lstrip("0") == name.lstrip("0")
    def comparable(text):
        safe = re.sub(r'[\\/:*?"<>|]', "_", text)
        return " ".join(unicodedata.normalize("NFC", safe).casefold().split())
    return comparable(tag) == comparable(name)


def suggest_tags(root_name, path, item):
    stem = path.stem.strip()
    number = re.fullmatch(r"(\d{1,3})(?:\s+-\s+|[.)]\s*|\s+)(.+)", stem)
    hints = {}
    if number:
        hints["track"] = str(int(number[1]))
        stem = number[2]
    artist, sep, title = stem.partition(" - ")
    if sep:
        hints["artist"] = artist
        if not number and (reverse := re.fullmatch(r"(\d{1,3})\s+-\s+(.+)", title)):
            hints["track"], title = str(int(reverse[1])), reverse[2]
    if hints.get("artist", "").casefold() in GENERIC:
        hints.pop("artist", None)
    title = (title if sep else stem).strip()
    if placeholder := re.fullmatch(r"(?:track[ _-]*)?(\d{1,3})", title, re.I):
        hints.setdefault("track", str(int(placeholder[1])))
    elif title.casefold() not in {"unknown title", "untitled", "unknown"}:
        hints["title"] = title
    if number or sep:
        for key, name in hints.items():
            if item.get(key) and not agrees(key, item[key], name):
                item.setdefault("name_conflicts", {})[key] = name
    folders = folder_hints(root_name, path)
    evidence = {
        "tag": item.get("artist"), "filename": hints.get("artist"),
        "folder": folders.get("artist"), "folder_credit": folders.get("comment"),
        "comment": item.get("comment"),
    }
    item["artist_evidence"] = {k: v for k, v in evidence.items() if v}
    for key, value in (folders | hints).items():
        if key == "comment" and path.suffix.lower() != ".mp3":
            continue
        if value and not item.get(key):
            source = "filename" if key in hints else "folder"
            item.setdefault("suggestions", {})[key] = {"value": value, "source": source}


def flat_name(track):
    stem = Path(track["path"]).stem
    stem = re.sub(r"^\s*\d{1,3}(?:\s+-\s+|[.)]\s*)", "", stem)
    if " - " not in stem and track.get("artist") and track.get("title"):
        stem = re.sub(r'[\\/:*?"<>|]', "_", f'{track["artist"]} - {track["title"]}')
    return stem.strip() + ".mp3"
