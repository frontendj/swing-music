# Swing music

Turn **any folder of uncategorised music** into a complete archive of releases and a smaller collection of DJ picks.

The input is music you already have on disk. A batch might contain a ripped CD, a downloaded album, a live recording, loose tracks or a mix of all four. Point the scanner at the folder as it is. Keep any CUE sheets, artwork and disc folders alongside the audio. Filenames can help even when tags are empty.

## Set up once

Clone [swing-music](https://github.com/frontendj/swing-music) and run this command from the checkout root. Choose the folder that holds your existing collection. You can process incoming batches from any other folder.

```sh
./setup --library "/path/to/your/music" --archive "/path/to/archive"
```

Use separate existing folders for DJ selections and complete releases. Running `./setup` without paths prompts for both on first interactive use. Press Enter to skip either. Update one setting later with `./swing configure --archive "/path/to/archive"` or `./swing configure --library "/path/to/music"`. The other setting stays intact.

On macOS, setup uses [Homebrew](https://brew.sh/) to install missing Python or [FFmpeg](https://formulae.brew.sh/formula/ffmpeg) tools. If you manage packages yourself, install Python 3.10+ and FFmpeg with `ffprobe` and the `libmp3lame` encoder first. Conversion, splitting and playback checks use FFmpeg. A metadata-only scan needs just Python and Mutagen.

Setup creates `.venv`, installs dependencies and links the [skills](.agents/skills/) into `~/.agents/skills/`. Keep the checkout in place. Git ignores both local files below.

| File in the checkout | Purpose |
| --- | --- |
| `config.json` | Stores the local `library` and `archive` paths. |
| `catalog.json` | Stores the reference tracks, relative paths, tags, durations and update time. |

## Open the local app

### Dock launcher on macOS

After setup, run `./macos/install` with the Apple command line tools installed. In Finder, open `~/Applications` and drag **Swing Music** to the applications section of the Dock. Click the icon to choose a folder, or drop a folder onto it. The app opens the batch in your browser without a Terminal window. Each folder has its own session. The launcher uses the local checkout and its Python environment. If you move the checkout, move the old app aside and install it again.

### Finder and Terminal

On macOS, double-click [Choose Music Folder.command](Choose%20Music%20Folder.command) in the checkout. Select a new music folder or an existing review folder. You can keep a Finder alias to this launcher on your Desktop. The command `./swing open` opens the same picker.

Choosing a new folder opens **Scan folder**. Once picks are collected, opening the batch or its `_TO_LIBRARY` folder takes you to **Main library**. Scanning creates no folders in the batch. Approved preparation uses `_TO_REVIEW` inside the selected folder. **Archive and review** keeps a separate local copy in `_TO_ARCHIVE`. After copying, you can move the source material into `_ORIGINAL`. Future scans skip all four reserved folders, including `_TO_LIBRARY`. Open `_TO_REVIEW` directly to resume listening. Older batches keep their existing folder names and listening progress.

You can also pass the path directly from the checkout.

```sh
./swing open ~/Downloads/music
./swing open ~/Downloads/music/_TO_REVIEW
```

The app opens in your browser. Keep the Terminal window open while using it. Each session listens only on this computer at a temporary loopback address. Press Ctrl-C in Terminal to stop it. Sessions expire after an hour of inactivity. Use `--no-browser` to print the URL without opening a tab.

On macOS, double-click **Open Swing.command** in `_TO_REVIEW` while listening. After collecting picks, the same launcher is in the batch root. The app installs it after preparing a batch. For an existing review folder, install it once with the command below. Keep the checkout at its current location.

```sh
./swing open ~/Downloads/music/_TO_REVIEW --install-only
```

### Working through a batch

1. **Scan folder** shows filenames that need work, loose tracks, mixed albums, missing tags and possible split points. Expand a finding to see the affected paths and suggested corrections. Releases with existing DJ labels appear separately and stay untouched.
2. **Split recordings** appears only when there are candidates. Preview CUE or chapter boundaries, or listen and enter cut times in seconds, such as `178.2, 351.7`. In the split preview, play the full recording or click a time range to listen from that track’s start. Playback continues across the proposed cuts. Approve the cuts or continue with other releases. Unresolved recordings stay in the source folder. Playback of source formats depends on your browser.
3. **Tag & rename** lets you check and edit proposed tags before previewing filenames. Convert other formats first if needed. Approve one release or several ready releases together. The app copies original MP3s into the working folder and tags already prepared copies there. For ambiguous credits or timings, copy the investigation prompt into Codex. Click **Refresh** after Codex writes its suggestions. Review them before approving. The app makes no AI calls.
4. **Archive and review** creates two independent local copies. Fully labelled albums can go straight here from the scan. Check missing album years and click **Preview archive and review** to see the proposed paths. Enter a recording year only when known. A year entered here prefixes the copied album folders and leaves the MP3 tags untouched. Approving copies the complete batch to the local archive and prepares the listening folder. Tracks already prepared there need only the archive copy. The app verifies new copies, skips identical files and stops on conflicts. The configured archive remains a separate destination for the `./swing archive` command.
   Before listening, click **Preview original moves** to put away the original folders and loose files. This separate confirmation verifies the archive and listening copies against their saved checksums and lists the items to move into `_ORIGINAL`. Original names, subfolders and file contents stay intact. Hidden root files and app controls stay in place. If a destination exists or a source track is unprepared, resolve the conflict and preview again. Do this before changing review tags or removing tracks.
5. **Listening review** opens the same comparison player as the offline report. Decisions, WOW and BPM save immediately. Reopening restores the search, filters and auto-advance setting. Resume an unfinished track at its saved time or continue with the next unreviewed track. **Show all tracks** bypasses the saved filters. Reject keeps the file until you confirm deletion in the red banner.
6. **Collect picks** previews moves, suffixes and extra non-MP3 files for deletion. On approval, accepted and WOW tracks go to `_TO_LIBRARY`. Swing moves the launcher and batch records to the parent folder and removes the empty `_TO_REVIEW` tree.
7. **Main library** has its own preview and approval. Choose an existing destination for unresolved artists and review possible matches. Updating the library catalogue remains a separate manual command.

During review, the working folder holds the music and decisions. The checkout's ignored `reports/` directory holds playback position, app history, investigation files and a cached snapshot per batch path. Reopening checks file versions before reusing a snapshot. Use **Refresh** for a fresh comparison. If another tool edits the batch, reload before continuing. Use the launcher again if the session has expired. Standalone HTML reports remain available separately and can be regenerated with `./swing review`.

## Refresh the library catalogue

Run this command to build the catalogue or refresh it after adding, editing, moving or removing songs.

```sh
./swing update
```

Updates are **manual only**. Setup preserves an existing catalogue. Inspections and credit reviews read the saved JSON, even if the library is offline. After switching libraries, run the command before using the new library for artist decisions.

An update lists supported audio files in the configured library, including previously processed releases. The first update reads the tags for all tracks. Later updates reuse entries with unchanged paths, sizes and modification times. Use `./swing update --full` to reread every track. If a file cannot be read, the previous catalogue stays intact. The command writes only in the checkout and leaves the music untouched.

## Process a folder with an agent

Use one prompt in your agent. Replace the path with any music folder.

```text
$swing-music Process ~/Downloads/music
```

[The workflow skill](.agents/skills/swing-music/SKILL.md) inspects the folder, reviews credits and shows one card per action. You can **Approve**, **Change**, **Skip** or **Stop**. In clients without interactive questions, the skill lists the four choices and asks for a typed reply. One decision can cover a whole batch of similar files. Approval applies only to the displayed action. Each new action needs a new decision.

> **Correct extensions · 102 files across 3 albums**
>
> All 102 files contain MP3 audio. Copy them from `~/Downloads/music` to `~/Downloads/music/_TO_REVIEW` without re-encoding. Keep the originals in place.
>
> `01. Ambrose - Embassy Stomp.flac` → `01. Ambrose - Embassy Stomp.mp3`
>
> **Approve** · **Change** · **Skip** · **Stop**

**One working folder per batch.** The first approved action creates the `_TO_REVIEW` subfolder. All preparation, tagging and renaming happens there. The original files stay untouched. Review means the listening pass is still ahead.

| Folder | Contents |
| --- | --- |
| `music/` | Incoming files, then `Open Swing.command`, `swing-decisions.json` and `.swing-work.json` after collection |
| `music/_ORIGINAL/` | Source material in its original folder structure after a separate move approval |
| `music/_TO_REVIEW/` | Working copies for tagging, listening and selection until collection |
| `music/_TO_LIBRARY/` | Accepted and WOW MP3s together, ready for a separate library copy |
| `music/_TO_ARCHIVE/` | Independent copies of complete releases before listening and selection |

The [preparation helper](prepare.py) checks the approved plan again, stages the changes temporarily, verifies duration and decodes each output. A hidden `.swing-work.json` inside the working folder identifies the copies eligible for in-place tagging. Keep it out of the archive. The helper refuses to overwrite unrelated files or merge into an unmanaged folder. Conversion and splitting leave artwork with the source. The skill handles artwork and archive copies separately. You decide which performances to keep.

## How a batch moves through the collection

```mermaid
flowchart TD
    input["Any folder of uncategorised music"] --> marked{"pack_ or wow_ in Genre or Composer?"}
    marked -->|Yes| skip["Skip tag changes and check album folder years"]
    skip -->|Fully labelled MP3s| check
    marked -->|No| inspect["Scan names, folder layout and tags"]
    inspect -->|Uncertain format or timing| review["Review evidence and confirm any repairs"]
    review -->|Prepared tracks| organise
    inspect -->|Split candidates| split["Review cuts and split into MP3 tracks"]
    inspect -->|Other formats| convert["Convert to MP3"]
    split -->|MP3| organise["Review credits and organise releases"]
    inspect -->|MP3 tracks| organise
    convert --> organise
    organise --> tag["Tag and rename copies inside the _TO_REVIEW folder"]
    tag --> compare["Save track and album matches in a JSON report"]
    compare --> check["Preview local archive and review copies"]
    check -->|Conflict| resolve["Review existing versions"]
    resolve --> check
    check -->|Approved| archive["Copy and verify missing files"]
    check -->|Already archived| listen
    archive --> originals{"Put away originals?"}
    originals -->|Approved| store["Move source folders and loose files into _ORIGINAL"]
    originals -->|Skip| listen
    store --> listen["Listen to working copies"]
    listen --> decided{"Every track marked?"}
    decided -->|No| listen
    decided -->|Yes| rejects{"Rejected files still present?"}
    rejects -->|Yes| resolve["Change decisions or confirm deletion in the red banner"]
    resolve --> decided
    rejects -->|No| flat["Preview moves to _TO_LIBRARY"]
    flat -->|Approved| picks["Collect picks, move batch records to the parent and remove empty _TO_REVIEW"]
    picks --> plan["Preview library folders and resolve name collisions"]
    plan -->|Approved separately| library["Copy picks and verify each file"]
```

A single MP3 can go straight to credit review. A whole-disc FLAC with a CUE sheet needs splitting first so each track is encoded only once. If you discover a non-swing release, set it aside for the same basic cataloguing process outside the swing collection.

### 1. Inspect the batch

**One marked track protects its whole release.** The scanner checks Genre and Composer for a `pack_` or `wow_` prefix, ignoring case. A release is the containing folder together with its numbered disc folders. A flat folder counts as one release, even if some tracks have no tags. Other albums in the same batch remain eligible. During intake these releases skip credit review, decoding and tagging. The app checks the folder names of fully labelled MP3 releases and offers a separate copy preview. The listening report compares the copies with the saved catalogue.

The workflow uses the [inspection skill](.agents/skills/swing-inspect/SKILL.md) and the [command-line scanner](#run-the-scanner-directly). The scanner suggests a route for each file. It also groups releases, checks numbering within discs and lists accompanying files.

| Route | What to do next |
| --- | --- |
| `split` | Check the CUE sheet or embedded chapters. Listen across uncertain boundaries before cutting. |
| `convert` | Convert the individual non-MP3 track. Verify duration, audio, tags and artwork before setting the source aside. |
| `update` | Review the MP3’s identity, folder and filename. |
| `review` | Check extension mismatches, read or decode problems, or recordings of at least 30 minutes without clear track markers. A long live performance may be one track. |

### 2. Decide how to file each performance

The main **Artist** is the name you search for. Keep the full performance credit in **Comment** when it differs. The scanner counts tracks filed under each complete Artist value in the checkout’s `catalog.json`. A mention in a joint credit, Comment or Original Artist adds nothing to a musician’s individual count.

The [credit review skill](.agents/skills/swing-credits/SKILL.md) checks the proposed lineup against tags, filenames and album context. It shows the evidence on the filing card before any tags change.

| Situation | Proposed Artist |
| --- | --- |
| An existing decision covers this recording | Use the reviewed choice. |
| One musician or an established band | Use the catalogue spelling. Keep a band’s name intact. |
| A and B, only one filed individually | Use that musician. |
| A and B, neither filed individually | Keep the complete credit together. Review possible spelling variants first. |
| A and B, both filed individually | Choose the musician the album centres on. If there’s no such evidence, use the one with more tracks in Artist. |
| Counts tie, clues conflict or the catalogue is unavailable | Ask for a decision when the choice matters. |

For example, an Ella Fitzgerald retrospective files her duets with Louis Armstrong under **Ella Fitzgerald**, even if Armstrong has more tracks in the library. When the same album and joint credit already appear in the catalogue, the scanner also checks which performer’s folder holds those tracks. On a compilation, check each lineup separately. The first name on a track is never a tie-breaker.

[Artist rules](artist_rules.json) store reviewed spellings and recording-specific choices. For this collection, `Dickie Wells` and `Dicky Wells` count together under **Dicky Wells**. Existing tags are left untouched during review.

These swing-era recordings illustrate three ways to choose the name you’ll search for.

| Recording | Artist | Filing decision |
| --- | --- | --- |
| *Algiers Stomp* (1936) | **Mills Blue Rhythm Band** | Keep the band’s collective name. |
| *Rose Room* (1937) | **Dicky Wells** | Keep `Dicky Wells & Bill Coleman` in Comment. The reviewed choice takes priority over counts. |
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
| Year and Album | Use the original recording year when known. For an album recorded over multiple sessions use the last confirmed recording year for its `YYYY - Album` folder. Keep individual track years accurate when known. Omit reissue dates. |
| Track and Disc | Keep reliable numbers and totals. Track `1/24` becomes `01` in the filename. Restart numbering on each disc. |
| Genre and Composer | Set both to the tagging month, for example `pack_04.26` for April 2026. Only the DJ awards `wow_26` in Composer for an exceptional track. |
| BPM | Clear incoming BPM on first import. Preserve subsequent DJ analysis, ratings and manual labels. |

Build filenames from the reviewed tags. Replace path-sensitive characters such as `/` and `?` with `_` in filenames while keeping the original punctuation in the tags.

### 4. Check for duplicates and archive

After each approved tagging step, the helper updates a **standalone HTML listening report** and the corresponding JSON in `reports/`. Both cover all tagged tracks in the review folder, including earlier cards. Pending copies are excluded. The skill links the reports and highlights possible album matches without pausing the batch. No tracks are removed or skipped because of a library match.

Open the HTML file directly in your browser. It contains the results and controls and works offline without a server or separate JSON file. Filter by album or match type, search the batch and expand a track to compare library recordings.

- Choose **Review** or any numbered **Library** copy to listen. Switching copies keeps the playback position. Select the same copy again to restart it. Drag the timeline to seek or use the arrow keys while it has focus.
- **Compare 10s** plays the same ten-second passage from the review track and each available library copy. Use the audio timeline to pick a starting point first. A shorter copy starts at zero if the selected position is past its end.
- **Play in order** plays the full review track followed by every available library copy. Stop playback with **Stop**, by closing the row or by filtering it out.

Opening a track shows all library matches to the right of the review copy, or below it on narrow screens. All cards stay visible during playback. Shading marks the active recording. Each recording shows its own BPM tag, with a dash for missing values.

Audio plays from local files on this computer. The report includes private paths and no embedded music. If your browser blocks local playback, open a recording via its title link or open the report directly in Chrome.

#### Choose tracks and measure tempo

In desktop Chrome, click **Enable editing** and select the named `_TO_REVIEW` folder. Expand a track to read its current tags. The controls on the review copy always edit that copy, even when you play a library match.

Use the **WOW / Accept / Reject** button group on each review copy. Click the selected action again to return to **Unreviewed**.

After enabling editing, turn on **Auto-advance** to start the next visible review copy from the beginning as soon as **WOW**, **Accept** or **Reject** saves. It follows your filters and stops at the end of the list. Combine it with **Unreviewed only** to skip previous decisions. Undo, BPM edits and failed saves leave you on the same track. Auto-advance starts off each time you open the report.

**Unreviewed only** shows tracks with no WOW, Accept or Reject decision. Its count follows the search, album and match filters. Once you save a decision the track leaves this view. Editing BPM alone keeps it in the list. Click the button again to see all decisions.

| Action | Effect |
| --- | --- |
| **★ WOW** | Accept the track and set Composer to `wow_YY` for the current year. |
| **Accept** | Include the track in your picks. |
| **Reject** | Leave the track out of your picks. The file stays in place. |

Once all tracks have decisions, the red banner at the bottom lists the number of rejected review files across all filters. Click it to review the paths, then confirm permanent deletion or cancel. Only confirmed review MP3s are removed. The editor rechecks saved decisions, audio hashes and pack tags, and removes deleted paths from the decisions file. A failure stops the batch and shows how many files were deleted. After deletion, click **Preview moves** beside the result to inspect the remaining picks. Moving files requires separate confirmation. Re-enable editing after reopening an old report to hide missing tracks. Regenerate the report to refresh snapshot totals.

Leaving WOW restores the exact `pack_MM.YY` from Genre. The **Accepted** filter includes WOW tracks. Use **WOW** to see just those favourites. The first decision creates `swing-decisions.json` in the review folder. The file records each choice by relative path and audio hash. It stays out of the archive. After reopening the HTML, enable editing to load your latest choices. Regenerating the report also updates the JSON snapshot, where both WOW and Accept have `decision` set to `accepted`.

To measure tempo, use the BPM field on the review copy.
- Type a whole number in **BPM** or clear the field to remove the BPM tag. Press Enter or leave the field to save. Escape cancels the pending edit.
- With the BPM field focused, tap Space or any arrow key once per beat. The estimate uses the elapsed time across all intervals. Only the display and saved value are rounded. Pause for 1.5 seconds to save and start a new count.

Wait for **Saved** before closing the report. The editor checks the recording and tags before writing, then verifies the saved file. It supports the ID3v2.4 format produced by the tagging helper. Unsupported tags and configured library or archive folders stay read-only. The HTML and JSON are snapshots. Re-enable editing to read live values as you open tracks, or regenerate both snapshots.

To regenerate both reports for an existing tagged folder, run

```sh
./swing review "/path/to/music/_TO_REVIEW"
```

This checks final MP3s with pack or wow labels. It leaves the music, archive and library catalogue untouched. The command prints the counts and both paths, `html_report` for reading and `report` for JSON. The filename includes a short identifier so different folders with the same name have separate reports.

- **Tracks** — `tracks` includes unmatched files. Each `library_matches` entry shows the library path, evidence, duration difference and available sizes. The helper compares Artist and Title, or filenames after removing a leading track number. It excludes library recordings more than 20 seconds shorter or longer, even when the names match. Exactly 20 seconds qualifies. A missing duration leaves the name or tag match available for listening. An equal byte count with duration within two seconds can flag a weak candidate. Equal size alone proves nothing. Older catalogues lack sizes, so the helper can check the size of an individual name or tag match in the configured library without scanning it.
- **Albums** — `albums` groups discs by release. It compares artist and album names ignoring year prefixes, using folder evidence when tags are missing. `album_alerts` lists releases with matching album names. `all_tracks_matched` means each incoming track has a distinct same-album candidate. `partial` means some do. `album_name_only` calls for a closer look. The same song on an unrelated compilation counts only as a track match.
- **Limitations** — Listen to confirm performances. `checked: false` means the catalogue comparison was unavailable. Check `warning` and `read_errors` before interpreting missing matches.

To copy to the separately configured archive, preview the archive for a completed review folder. This also checks the whole batch for duplicate candidates, including tracks tagged on separate cards.

```sh
./swing archive "/path/to/music/_TO_REVIEW"
```

The preview shows existing releases, file paths, album artwork and other supported sidecars. It skips byte-identical files and detects identical MP3s even under other filenames. It blocks copies when the same path holds different content or another album folder differs only by a year prefix or spelling case. The skill presents the findings before asking for approval. The command rechecks the plan, creates missing files exclusively and verifies each copy against its source checksum. It leaves the review folder intact.

### 5. Collect picks in `_TO_LIBRARY`

**Stage 1 · Listening review.** WOW and BPM save immediately. Accept and Reject record your choices. Nothing moves automatically. Finish all decisions across the whole batch. Filters only change what you see. Resolve remaining rejects by changing your decisions or confirming deletion of the rejected copies in the separate red banner.

**Stage 2 · Move preview.** Click **Preview moves** to check the entire batch, including tracks hidden by filters. Confirm the filenames in **Collect picks**. If `_TO_LIBRARY` or a destination record already exists, resolve the conflict before trying again.

In a standalone Chrome report, select `_TO_REVIEW` to enable editing, then choose its parent folder when prompted to collect the picks. If the browser cannot move the launcher or work record, use **Collect picks** in Swing Music.

The move takes `_TO_REVIEW/Artist/Album/01 - Artist - Title.mp3` to `_TO_LIBRARY/Artist - Title.mp3`. Conflicting names receive `[2]`, `[3]` and so on. The browser writes each accepted or WOW track to its new path, verifies the audio and all ID3 bytes, updates the saved paths and then removes the old copies. Keep the page open, allow enough space for a second copy of your picks and avoid other edits during the move. If interrupted, check for partial copies before retrying. After collection, reopen the batch from the root launcher.

**Cleanup.** The confirmation lists any extra non-MP3 files in the review folder, including artwork and CUE sheets. Check the list before approving permanent deletion. The launcher, `swing-decisions.json` and `.swing-work.json` move to the batch root. Swing removes empty album directories and `_TO_REVIEW`. Originals, archive and main library stay unchanged. Older folders ending in `-to-review` still collect picks in place.

You can also ask your agent to preview and confirm the same operation. The command updates the reports after moving the files.

```text
$swing-music Flatten ~/Downloads/music/_TO_REVIEW
```

### 6. Copy picks to the main library

Once you have checked the flat folder in Finder, ask for a separate library preview.

```text
$swing-music Migrate ~/Downloads/music/_TO_LIBRARY
```

The helper uses the main Artist tag and an existing library folder. If the names differ it suggests a dedicated folder containing more than half the artist's catalogue entries and shows its evidence. For example, Les Brown may be filed under `Les Brown & Doris Day`. If there is no clear match, choose a folder for the artist or individual track from the existing destinations. The helper never guesses a dance style from BPM.

The preview checks current filenames and names reserved by this batch. A conflicting `Song [3].mp3` becomes `Song [6].mp3` when the first five names are occupied. Matching names or Artist and Title flag possible duplicates. The helper skips verified byte-identical candidates and preserves distinct versions. Approval copies the picks, verifies each copy and keeps every existing library file. Run `./swing update` separately when you want to refresh the catalogue.

For direct CLI use, each command below generates a standalone HTML preview and JSON plan under `reports/`. Repeat the chosen command with `--approve TOKEN` only after reviewing its current plan. A changed plan requires fresh approval. The CLI move step uses hard links within the batch to reserve names without overwriting files. It requires a filesystem that supports hard links.

```sh
./swing flatten "/path/to/music/_TO_REVIEW"
./swing migrate "/path/to/music/_TO_LIBRARY"
./swing migrate "/path/to/music/_TO_LIBRARY" --route "Artist=Different Lindy"
./swing migrate "/path/to/music/_TO_LIBRARY" --route "Artist - Title.mp3=Different Swing"
```

## Run the scanner directly

The command line works independently of the skills. From the checkout root run

```sh
./swing inspect "/path/to/incoming" --out reports/inspection.json
```

Replace the paths in these commands with your own. Choose a fresh report filename outside the input and archive folders. Without `--out`, the JSON goes to standard output. A summary goes to standard error.

Scans use the checkout’s `catalog.json` for artist decisions by default. Use `--catalog` to choose a reference and also compare tracks for duplicates. Use `--no-catalog` to disable the lookup. You can use `--catalog`, `--archive` and `--decode` independently.

```sh
./swing inspect "/path/to/incoming" \
  --catalog catalog.json \
  --archive "/path/to/archive" \
  --decode \
  --out reports/comparison.json
```

The reference catalogue includes tagged music for historical comparisons. Incoming releases marked with `pack_` or `wow_` are still skipped. The report’s `catalog_generated_at` shows which saved snapshot supplied the artist evidence.

## Read the inspection report

| Question | Where to look |
| --- | --- |
| What did the scanner skip? | `skipped` lists each release, its first marker and its audio file count. `summary.skipped_files` and `summary.skipped_releases` are separate from the active `summary.files` count. |
| What needs work? | Start with `summary`, `warnings` and `releases`. Check each track’s `route` and any numbering gaps. |
| Does the extension match? | `formats` counts extensions. A file containing MP3 audio under another suffix is flagged as `extension_mismatch`. Review the name before considering conversion. |
| Which values came from names? | `missing` describes absent embedded fields. `suggestions` identifies filename or folder evidence. `name_conflicts` preserves disagreements. Embedded values take priority. |
| Who should I file this under? | `artist_review` groups lineups by release and decision. Check `proposed_artist`, `proposed_comment`, `reason`, `context` and `main_artist_counts`. A null count map means no catalogue was checked. `related_artists` suggests names to review. `library_artists` shows how the full credit was previously filed via Comment or Original Artist. |
| Is this another copy? | `batch_matches` and `library_matches` compare artist and title, ignoring case, extra whitespace and Unicode composition. Library matches with a known duration difference over 20 seconds are excluded. A duration within two seconds counts as close. Check `suggested_fields` for inferred names. Listen before treating candidates as duplicates. |
| Is it backed up? | `--archive` compares audio files byte for byte at matching relative paths. A missing path can still mean the archive uses another name. Verify artwork separately. |
| Does it play through? | The default scan checks metadata. `--decode` uses FFmpeg to read the full stream. `requires_mp3_hint` means an explicit MP3 retry succeeded. Check playback in the DJ app. `failed` means decoding still failed. |
