# Preview and apply one audio action

Create a fresh JSON plan outside the music folders. Set `source` to the absolute original folder for conversion, splitting, extension fixes or direct tagging of original MP3s. Omit `destination`. The helper derives `<source>/_TO_REVIEW` inside the selected folder and reuses it for the batch. Each input is relative to the source and each output is relative to that one review folder. Include every file covered by this card.

```json
{
  "action": "convert",
  "source": "/music/incoming",
  "files": [
    {"input": "Album/01.flac", "output": "Album/01.mp3"}
  ]
}
```

- `fix_extension` copies actual MP3 bytes to a .mp3 filename.
- `copy_mp3` copies original MP3s unchanged into the review folder for a mixed-format release. Finish preparing all tracks in that release before tagging them together.
- `convert` encodes with libmp3lame at 320 kbps, or V0 for M4A. Disclose lossy sources.
- `split` needs numeric `start` and `end` in seconds per output. Use CUE INDEX 01 minutes, seconds and frames at 75 frames per second, or inspect embedded chapters using ffprobe. Check each file's timeline, gaps, overlaps, pregaps and last end against duration. Include a track list with times. Ask about missing or conflicting boundaries. MP3 stream copying cuts at frame precision. Other sources encode once as above.
- `tag` files the MP3s under their final reviewed names. For tracks already prepared by the helper, set `source` to the working folder itself, such as `/music/incoming/_TO_REVIEW`. Check `in_place` is true in the preview. The helper replaces only the listed, unchanged working copies and removes any emptied input directories. For mixed sources, group by source and keep each release together. Every entry needs a `tags` object with exactly seven strings, e.g. `{"artist":"Harry James","title":"Ain't She Sweet","album":"1945 - Session","year":"1945","track":"1/12","disc":"","comment":"Harry James And His Orchestra"}`. Empty album, year, track or disc clears that field. Comment adds the credit to existing notes. Show the current pack value for both Genre and Composer, BPM removal and all cleared fields.

Conversion and splitting take the first audio stream and copy compatible metadata. Flag multiple streams, embedded cover art and sidecar files for review. These operations do not transfer images. Include artwork preservation in the proposed filing or archive step. Keep the original media available.

For example, after preparing `Album/01.mp3` above, the tagging plan uses that same file in the review folder.

```json
{
  "action": "tag",
  "source": "/music/incoming/_TO_REVIEW",
  "files": [{
    "input": "Album/01.mp3",
    "output": "Harry James/1945 - Session/01 - Harry James - Ain't She Sweet.mp3",
    "tags": {"artist":"Harry James","title":"Ain't She Sweet","album":"1945 - Session","year":"1945","track":"1/12","disc":"","comment":"Harry James And His Orchestra"}
  }]
}
```

Preserve the helper’s hidden `.swing-work.json` in the working folder. It tracks pending files and is excluded from the music inventory. Do not create, edit or copy this record manually. Keep artwork with its release and check for leftover sidecars after renaming directories.

Run the preview with the checkout and plan paths set.

```sh
"$repo/.venv/bin/python" "$repo/prepare.py" "$plan"
```

When `applied` is false, link the plan, give an example and explain any settings that need review. Keep `token` private. **Call `functions.request_user_input_async` now with the preview’s `confirmation` value** following the [confirmation steps](../SKILL.md#open-a-confirmation-card-before-each-action). Printing the preview cannot open the interactive question. Wait for the answer.

**Only after the user approves this card** run

```sh
"$repo/.venv/bin/python" "$repo/prepare.py" "$plan" --approve "$token"
```

The helper rechecks markers and the preview, stages copies, checks duration and decodes each output before publishing. If it rejects the token or fails, inspect the cause. Never retry with a new token without a fresh approval. Verify the published files against the plan. Confirm audio around cuts with the user when needed.

After a tag action, read the returned `duplicates` report. Follow [duplicate and archive review](archive.md) for the whole batch before archiving. Never tag the files again to retry an unavailable catalogue check.
