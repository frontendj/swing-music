# Swing music

A workflow for turning a folder of recordings into a complete archive and a smaller set of DJ picks.

## Local Codex skills

Run `python3 scripts/install_skills.py` from the checkout to link the skills into `$CODEX_HOME/skills` (default `~/.codex/skills`). Keep this checkout in place. Edit the files in `skills/` and rerun the installer when adding a skill. It leaves existing links alone and stops if another installation occupies a destination.

- [`$swing-inspect`](skills/swing-inspect/SKILL.md) runs the scanner and summarises the batch.
- [`$swing-credits`](skills/swing-credits/SKILL.md) uses the report and library history to review ambiguous artist credits.

Both skills leave music files untouched. The scanner also runs directly from the command line.

## Inspect a batch

Install the dependencies with `python3 -m pip install -r requirements.txt` in a virtual environment. From the repository root, run

```sh
python3 -m swing inspect "/path/to/incoming" --out reports/inspection.json
```

The command reads the folder recursively and leaves the files in place. It prints a summary to stderr and writes JSON to stdout unless you specify a new report file outside the source and archive. Add either or both comparisons as needed.

```sh
python3 -m swing inspect "/path/to/incoming" \
  --catalog "/path/to/library/catalog.json" \
  --archive "/path/to/archive" \
  --out reports/comparison.json
```

| Suggested route | Evidence |
| --- | --- |
| `split` | A CUE sheet references the same file for multiple tracks, or the file has multiple recognised chapters. Check boundaries before splitting. |
| `convert` | Readable audio in a recognised non-MP3 format. |
| `update` | An MP3 ready for metadata review. |
| `review` | Metadata could not be read, or a recording of at least 30 minutes lacks clear track markers. |
| `archived` | An otherwise update-ready MP3 has a pack label in Genre and a byte-identical file at the same relative archive path. Listening decisions remain independent. |

The report groups tracks by folder, combines numbered disc folders and highlights gaps and repeated numbers. It recognises `Various Artists` and `Different` as compilation and loose-track folders. Missing years are counted separately. Sidecar files, including artwork and CUE sheets, are listed. Formats are identified by file extension and checked with Mutagen. The default scan reads headers and tags. Add `--decode` for a slower, full-stream check using FFmpeg. When automatic format detection fails on an MP3, the scanner retries with an explicit MP3 input format. A successful retry is marked `requires_mp3_hint` for compatibility review. A failed retry is marked `failed`.

`batch_matches` groups repeated artist and title pairs. With `--catalog`, each track also lists matching library paths and duration differences. Matching ignores case, Unicode composition and extra whitespace. A difference of at most two seconds counts as close. These are candidates for listening, including alternate performances. With `--archive`, an absent path can still have a match under a different name.

### Review names and credits

`missing` always describes the embedded fields. For individual tracks, `suggestions` records possible values with their source, including `01 - Artist - Title`, `Artist - 01 - Title`, `Artist - Title` and `01. Title` inside an artist and album folder. A year prefix is removed from proposed album names because it can be a reissue year. Check abbreviated names and punctuation against the original release.

`name_conflicts` highlights differences between structured filenames and tags. Embedded tags take priority. Provisional names can help find possible library matches and gaps in numbering. The `suggested_fields` on a match flags when it relied on inferred names.

`artist_review` groups possible ensembles, collaborations and conflicting credits by folder. It includes tag, filename and folder evidence where available. With a library catalogue it counts how previous tracks with the same Comment or Original Artist credit were filed, ignoring case. The shortlist skips tracks marked archived. Decide whether to keep the band name or file under a leader for each distinct credit. The scanner never selects a leader or writes tags.

## Catalogue a folder

With Python and the dependencies in `requirements.txt` installed, run

```sh
python3 catalog_mp3.py "/path/to/music"
```

The scanner reads MP3s in the folder and its subfolders. It writes tags, durations, relative paths and any read errors to `catalog.json` in that folder. Use `.` for the current folder or add `--out "/path/to/catalog.json"` to save the catalogue elsewhere. Running again refreshes the output file. The audio files stay untouched.

## From recordings to DJ picks

The inspection command implements step 1. Steps 2–8 describe the rest of the workflow.

1. **Inspect the collection.** Review the catalogue for missing tags, unreadable files and possible duplicates. Identify whole albums stored as a single file and tracks that need conversion.
2. **Split whole albums.** Use cue sheets or chapter markers to find track boundaries. Listen to uncertain cuts before encoding.
3. **Convert to MP3.** Encode only tracks that need conversion. Check the audio, tags and artwork against the originals.
4. **Organise releases.** Group recordings by artist, album and disc. Keep compilations and loose tracks separate.
5. **Tag and rename.** Choose the primary artist, preserve full band credits in Comment and use the original recording year when known. Name tracks `01 - Artist - Title.mp3`. Omit the number for loose tracks or when it is unknown.
6. **Archive the full release.** Copy all tracks and artwork to the archive and verify the copy before making selections.
7. **Listen and select.** Choose which performances to keep in the DJ library.
8. **Collect the picks.** Bring the selections into one folder. Check for filename collisions so different performances of the same tune survive.
