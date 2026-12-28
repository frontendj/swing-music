# Swing music

Turn **any folder of uncategorised music** into a complete archive of releases and a smaller collection of DJ picks.

The input is music you already have on disk. A batch might contain a ripped CD, a downloaded album, a live recording, loose tracks or a mix of all four. Point the scanner at the folder as it is. Keep any CUE sheets, artwork and disc folders alongside the audio. Filenames can help even when tags are empty.

**Available today** — scan a batch, build a reference catalogue and review artist credits. The tools leave the music untouched. The rest of the workflow describes how to prepare, archive and select tracks manually or with other tools.

[Set up the tools](#set-up-the-tools) · [Example prompts](#example-prompts) · [Command line](#run-the-scanner-directly)

## How a batch moves through the collection

```mermaid
flowchart TD
    input["Any folder of uncategorised music"] --> inspect["Inspect files, tags and duplicates"]
    inspect -->|Whole disc| split["Split into tracks"]
    inspect -->|Other formats| convert["Convert to MP3"]
    split -->|If needed| convert
    split -->|MP3| organise["Review credits and organise releases"]
    inspect -->|MP3 tracks| organise
    convert --> organise
    organise --> tag["Tag and rename tracks"]
    tag --> archive["Copy and verify the full release"]
    archive --> listen["Listen to working copies"]
    inspect -->|Already archived| listen
    listen -->|Keep| picks["Collect DJ picks in one folder"]
    listen -->|Pass| retained["Keep the archive copy"]
```

A single MP3 can go straight to credit review. A whole-disc FLAC with a CUE sheet needs splitting first so each track is encoded only once. If you discover a non-swing release, set it aside for the same basic cataloguing process outside the swing collection.

### 1. Inspect the batch

Run [`$swing-inspect`](.agents/skills/swing-inspect/SKILL.md) or the [command-line scanner](#run-the-scanner-directly). The scanner suggests a route for each file. It also groups releases, checks numbering within discs and lists accompanying files.

| Route | What to do next |
| --- | --- |
| `split` | Check the CUE sheet or embedded chapters. Listen across uncertain boundaries before cutting. |
| `convert` | Convert the individual non-MP3 track. Verify duration, audio, tags and artwork before setting the source aside. |
| `update` | Review the MP3’s identity, folder and filename. |
| `review` | Check extension mismatches, read or decode problems, or recordings of at least 30 minutes without clear track markers. A long live performance may be one track. |
| `archived` | A track with a pack label in Genre matches the archive byte for byte at the same relative path. Check whether it still needs a listen. |

### 2. Decide how to file each performance

The scanner collects evidence. [`$swing-credits`](.agents/skills/swing-credits/SKILL.md) compares that evidence with earlier filing choices and proposes an Artist and Comment. Review uncertain decisions once per lineup. A compilation or concert tape can contain several.

These swing-era recordings illustrate three ways to choose the name you’ll search for.

| Recording | Artist | Filing decision |
| --- | --- | --- |
| *Algiers Stomp* (1936) | **Mills Blue Rhythm Band** | Keep the band’s collective name. |
| *Rose Room* (1937) | **Dicky Wells & Bill Coleman** | Keep both musicians together in Artist. |
| *Ain't She Sweet* (1945) | **Harry James** | File under the bandleader and keep `Harry James And His Orchestra` in Comment. |

Use the approved names to organise the working copies. These are example destinations. The input folder can have any layout.

```text
Artist/
  YYYY - Album/
    cover.jpg
    CD1/
      01 - Artist - Title.mp3
    CD2/
      01 - Artist - Title.mp3
Various Artists/
  Album/
    01 - Performing Artist - Title.mp3
Different/
  Artist - Title.mp3
```

For a single disc, put the tracks directly in the album folder. Keep loose tracks in `Different/` and omit their filename numbers even when the tags contain numbers. Elsewhere, omit the number only when it is unknown.

### 3. Tag and rename

| Field | Convention for new imports |
| --- | --- |
| Artist and Comment | Use the primary search name in Artist and the fuller credit in Comment. Preserve unrelated notes. |
| Title | Keep take numbers, live versions and other details that distinguish performances. |
| Year and Album | Use the original recording year when known. Use `YYYY - Album` only if that year applies to the whole release. Omit reissue dates. |
| Track and Disc | Keep reliable numbers and totals. Track `1/24` becomes `01` in the filename. Restart numbering on each disc. |
| Genre and Composer | Set both to the tagging month, for example `pack_04.26` for April 2026. Only the DJ awards `wow_26` in Composer for an exceptional track. |
| BPM | Clear incoming BPM on first import. Preserve subsequent DJ analysis, ratings and manual labels. |

Build filenames from the reviewed tags. Replace path-sensitive characters such as `/` and `?` with `_` in filenames while keeping the original punctuation in the tags.

### 4. Archive, listen and collect picks

1. **Archive the complete release.** Copy every tagged track and its artwork. Verify the file count and contents before removing anything from the working set.
2. **Listen to the working copies.** Choose the performances you want for DJ use. Keep selections grouped by release until the listening pass is complete. The archive retains every track.
3. **Collect the picks.** Preview the filenames in one flat folder. Check collisions against both existing picks and the new batch. Two takes can share a title, artist and track number. Preserve distinct performances and check playlist paths before moving files.

## Set up the tools

From the repository root, create a Python environment and install the dependencies. FFmpeg is optional for full audio checks.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

To use the skills in an agent, run `python scripts/install_skills.py`. This links the repository’s [skills](.agents/skills/) into `~/.agents/skills/`. Keep the checkout in place. Edits take effect through the links. Rerun the installer when adding skills.

## Example prompts

Give either skill any readable music folder, including a single album or a directory of loose tracks. Relative paths start in your current working directory. Archive and library comparisons are optional.

**First look at a mixed folder**

> $swing-inspect Scan "~/Music/Incoming" and group the results by release. Which albums need splitting, which tracks need conversion, and which files are ready for tagging?

**Recover clues from filenames**

> $swing-inspect Look at "~/Music/Incoming/Loose tracks". Show missing tags beside suggestions from filenames and folders. Flag conflicts and leave uncertain recording years blank.

**Review credits straight from a folder**

> $swing-credits Review "~/Downloads/music" using only the files in that folder. Group tracks by lineup and show which credits come from filenames rather than tags.

**Review a collaboration**

> $swing-credits Review the 1937 recording of “Rose Room” in the last inspection report. How have I filed Dicky Wells and Bill Coleman together before? Suggest Artist and Comment values and flag any conflicting credits.

**Check a batch against an existing collection**

> $swing-inspect Compare "~/Music/Incoming" with "~/Music/Archive" and the library catalogue at "catalog.json". Run a full decode check. Separate identical archive copies from possible library matches that need listening.

## Run the scanner directly

The command line works independently of the skills. With the virtual environment active, run

```sh
python -m swing inspect "/path/to/incoming" --out reports/inspection.json
```

Replace the paths in these commands with your own. Choose a fresh report filename outside the input and archive folders. Without `--out`, the JSON goes to standard output. A summary goes to standard error.

For an existing DJ library, build a reference catalogue of its MP3s, then compare an incoming batch. You can use `--catalog`, `--archive` and `--decode` independently.

```sh
python catalog_mp3.py "/path/to/dj-library" --out catalog.json

python -m swing inspect "/path/to/incoming" \
  --catalog catalog.json \
  --archive "/path/to/archive" \
  --decode \
  --out reports/comparison.json
```

The catalogue stores relative paths, tags, durations and read errors. Rebuilding it refreshes the output file. Without `--out`, the catalogue builder writes `catalog.json` in the scanned folder. The repository ignores its root `catalog.json` and the `reports/` directory.

## Read the inspection report

| Question | Where to look |
| --- | --- |
| What needs work? | Start with `summary`, `warnings` and `releases`. Check each track’s `route` and any numbering gaps. |
| Does the extension match? | `formats` counts extensions. A file containing MP3 audio under another suffix is flagged as `extension_mismatch`. Review the name before considering conversion. |
| Which values came from names? | `missing` describes absent embedded fields. `suggestions` identifies filename or folder evidence. `name_conflicts` preserves disagreements. Embedded values take priority. |
| Who should I file this under? | `artist_review` groups ambiguous credits. With `--catalog`, `library_artists` counts previous uses of the same full credit in Comment or Original Artist. |
| Is this another copy? | `batch_matches` and `library_matches` compare artist and title, ignoring case, extra whitespace and Unicode composition. A duration within two seconds counts as close. Check `suggested_fields` for inferred names. Listen before treating candidates as duplicates. |
| Is it backed up? | `--archive` compares audio files byte for byte at matching relative paths. A missing path can still mean the archive uses another name. Verify artwork separately. |
| Does it play through? | The default scan checks metadata. `--decode` uses FFmpeg to read the full stream. `requires_mp3_hint` means an explicit MP3 retry succeeded. Check playback in the DJ app. `failed` means decoding still failed. |
