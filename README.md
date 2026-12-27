# Swing music

A workflow for turning a folder of recordings into a complete archive and a smaller set of DJ picks.

## Catalogue a folder

With Python and the dependencies in `requirements.txt` installed, run

```sh
python3 catalog_mp3.py "/path/to/music"
```

The scanner reads MP3s in the folder and its subfolders. It writes tags, durations, relative paths and any read errors to `catalog.json` in that folder. Use `.` for the current folder or add `--out "/path/to/catalog.json"` to save the catalogue elsewhere. Running again refreshes the output file. The audio files stay untouched.

## From recordings to DJ picks

The scanner handles the MP3 inventory in the first step. The remaining steps describe the workflow.

1. **Inspect the collection.** Review the catalogue for missing tags, unreadable files and possible duplicates. Identify whole albums stored as a single file and tracks that need conversion.
2. **Split whole albums.** Use cue sheets or chapter markers to find track boundaries. Listen to uncertain cuts before encoding.
3. **Convert to MP3.** Encode only tracks that need conversion. Check the audio, tags and artwork against the originals.
4. **Organise releases.** Group recordings by artist, album and disc. Keep compilations and loose tracks separate.
5. **Tag and rename.** Choose the primary artist, preserve full band credits in Comment and use the original recording year when known. Name tracks `01 - Artist - Title.mp3`. Omit the number for loose tracks or when it is unknown.
6. **Archive the full release.** Copy all tracks and artwork to the archive and verify the copy before making selections.
7. **Listen and select.** Choose which performances to keep in the DJ library.
8. **Collect the picks.** Bring the selections into one folder. Check for filename collisions so different performances of the same tune survive.
