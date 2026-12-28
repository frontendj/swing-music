"""Local library configuration and explicit catalogue refreshes."""
import json
import os
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path

from catalog_mp3 import catalogue
from processed import AUDIO

ROOT = Path(__file__).resolve().parent
CONFIG = ROOT / "config.json"
CATALOG = ROOT / "catalog.json"


@contextmanager
def atomic_writer(target):
    if target.is_symlink():
        raise ValueError(f"Refusing to replace a symbolic link: {target}")
    stream = tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=target.parent,
                                         prefix=f".{target.name}.", delete=False)
    temp = Path(stream.name)
    try:
        with stream:
            yield stream
            stream.flush()
            os.fsync(stream.fileno())
        temp.replace(target)
    finally:
        temp.unlink(missing_ok=True)


def write_json(target, data):
    with atomic_writer(target) as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
        stream.write("\n")


def load_config():
    if not CONFIG.exists():
        return {}
    data = json.loads(CONFIG.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Invalid config.json")
    for key in ("library", "archive"):
        if key in data and (not isinstance(data[key], str) or not Path(data[key]).is_absolute()):
            raise ValueError(f"Invalid {key} path in config.json")
    return data


def configure(folder=None, archive=None):
    if not folder and not archive:
        raise ValueError("Choose --library or --archive")
    settings = load_config()
    for key, path in (("library", folder), ("archive", archive)):
        if path is None:
            continue
        path = path.expanduser().resolve()
        if not path.is_dir():
            raise ValueError(f"{key.capitalize()} folder not found: {path}")
        if key == "library" and settings.get(key) not in (None, str(path)):
            settings["catalog_pending"] = True
        settings[key] = str(path)
    if "library" in settings and "archive" in settings:
        library, backup = Path(settings["library"]), Path(settings["archive"])
        if library.is_relative_to(backup) or backup.is_relative_to(library):
            raise ValueError("Choose separate library and archive folders")
    write_json(CONFIG, settings)
    for key in ("library", "archive"):
        if key in settings:
            print(f"{key.capitalize()}: {settings[key]}")
    if folder:
        print("Run ./swing update to build or refresh catalog.json.")


def default_catalog():
    settings = load_config()
    if CATALOG.is_file() and not settings.get("catalog_pending"):
        return CATALOG
    if settings:
        print("Library catalogue unavailable. Run ./swing update to create it.", file=sys.stderr)
    return None


def update(full=False):
    settings = load_config()
    if "library" not in settings:
        raise ValueError('Choose your library first with ./setup --library "/path/to/music"')
    folder = Path(settings["library"]).expanduser()
    if not folder.is_absolute() or not folder.is_dir():
        raise ValueError(f"Library unavailable: {folder}")
    target = CATALOG
    previous = {}
    if target.exists():
        old = json.loads(target.read_text(encoding="utf-8"))
        if (not isinstance(old, dict) or not isinstance(old.get("tracks"), list)
                or not all(isinstance(t, dict) and t.get("path") for t in old["tracks"])):
            raise ValueError(f"Unrecognised catalogue. Leaving {target} unchanged.")
        if not full and not settings.get("catalog_pending"):
            previous = {r["path"]: r for r in old["tracks"]}
    data = catalogue(folder, extensions=AUDIO, previous=previous)
    if data["errors"]:
        for error in data["errors"][:10]:
            print(f'{error["path"]}: {error["error"]}', file=sys.stderr)
        raise ValueError(f'{data["error_count"]} files could not be read. Catalogue unchanged.')
    write_json(target, data)
    if settings.pop("catalog_pending", False):
        write_json(CONFIG, settings)
    print(f'{data["track_count"]} tracks, {data["reused"]} reused, '
          f'{data["track_count"] - data["reused"]} read → {target}')
