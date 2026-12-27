# Swing music library

Scripts and catalogues for organising the DJ library in Dropbox `swing/All`.

Vault project: `obsidian/frontendj/1-Projects/Organising swing music.md`.

Do not move or rename files in `swing/` from here. Playlists store absolute paths.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

## Catalogue

Scan every MP3 under `swing/All` and write song tags to `catalog.json`:

```bash
python catalog_mp3.py
```

Optional flags: `--root` (library folder), `--out` (JSON path).
