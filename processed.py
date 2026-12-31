"""Detect completed releases from DJ labels before inspecting their contents."""

import os
import re
from pathlib import Path

from mutagen import File, MutagenError
from mutagen.id3 import ID3

from name_hints import DISC

AUDIO = set("mp3 flac wav wave aif aiff m4a m4b mp4 aac ogg oga opus wma ape wv mpc alac tta dsf dff ac3".split())
WORK_FILE = ".swing-work.json"
MARKER = re.compile(r"^(pack_|wow_)", re.I)


def release_dir(path):
    folder = Path(path).parent
    return folder.parent if DISC.fullmatch(folder.name) else folder


def marker(path):
    """Read only enough metadata to find a pack or wow label."""
    try:
        with path.open("rb") as stream:
            id3 = stream.read(3) == b"ID3"
        if id3:
            tags = ID3(path, load_v1=False)
        elif path.suffix.lower() == ".mp3":
            return None
        else:
            tags = getattr(File(path, easy=True), "tags", None)
        if tags:
            for key in ("TCON", "TCOM", "genre", "composer", "WM/Genre", "WM/Composer",
                        "TXXX:WM/Composer", "TXXX:WM/COMPOSER"):
                value = tags.get(key)
                values = getattr(value, "text", value)
                for label in values if isinstance(values, (tuple, list)) else [values]:
                    text = str(label).strip()
                    if MARKER.match(text):
                        return text
    except (MutagenError, OSError, ValueError):
        # A malformed file in an unmarked folder belongs in the read-error report.
        pass
    return None


ORIGINAL = "_ORIGINAL"
REVIEW = "_TO_REVIEW"
PICKS = "_TO_LIBRARY"
DECISIONS = "swing-decisions.json"
LAUNCHER = "Open Swing.command"
ARCHIVE = "_TO_ARCHIVE"
LEGACY_REVIEW = "-to-review"
LEGACY_ARCHIVE = "-to-archive"


def metadata_folder(root):
    """Batch records move out of the review tree when the picks are collected."""
    return root.parent if root.name == PICKS else root


def is_review_folder(folder):
    return folder.name == REVIEW or folder.name.endswith(LEGACY_REVIEW)


def original_folder(review):
    if review.name == REVIEW or review.name == review.parent.name + LEGACY_REVIEW:
        return review.parent
    return review.with_name(review.name.removesuffix(LEGACY_REVIEW))


def _output(source, name, suffix):
    """Resume the previous layout when a batch already has that output."""
    target = source / name
    legacy = source / (source.name + suffix)
    if not target.exists() and not target.is_symlink() and legacy.is_dir():
        return legacy
    return target


def review_folder(source):
    return _output(source, REVIEW, LEGACY_REVIEW)


def archive_folder(source):
    return _output(source, ARCHIVE, LEGACY_ARCHIVE)


def source_files(root):
    """Prune the working subtree before reading any release markers or CUE files."""
    def fail(error):
        raise error
    for base, dirs, files in os.walk(root, onerror=fail):
        parent = Path(base)
        # Expose directory links for the intake safety check, without following them.
        for name in dirs:
            if (parent / name).is_symlink():
                yield parent / name
        reserved = {ORIGINAL, REVIEW, PICKS, ARCHIVE, parent.name + LEGACY_REVIEW, parent.name + LEGACY_ARCHIVE}
        dirs[:] = [name for name in dirs if name not in reserved and not (parent / name).is_symlink()
                   and not name.startswith(".swing-")
                   and not (name.endswith(LEGACY_REVIEW) and (parent / name / WORK_FILE).is_file())]
        for name in files:
            yield parent / name


def inventory(root):
    """Group direct siblings and numbered disc folders without skipping other albums."""
    files, skipped = [], {}
    for path in sorted(source_files(root)):
        if path.name == WORK_FILE or not path.is_file() or path.name.startswith(("._", ".DS_Store")):
            continue
        rel = path.relative_to(root)
        folder = release_dir(rel)
        files.append((path, folder))
        if folder in skipped or path.suffix.lower()[1:] not in AUDIO:
            continue
        if label := marker(path):
            skipped[folder] = {"path": folder.as_posix(), "marker": label, "files": 0}
    active = []
    for path, folder in files:
        if folder not in skipped:
            active.append(path)
        elif path.suffix.lower()[1:] in AUDIO:
            skipped[folder]["files"] += 1
    return active, list(skipped.values())
