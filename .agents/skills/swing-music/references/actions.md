# Preview and apply one audio action

Create a fresh JSON plan outside the music folders. Use absolute source and destination paths. Choose a new destination outside the source with an existing parent. Keep each input relative to the source and each output relative to the destination. Include every file covered by this card.

```json
{
  "action": "convert",
  "source": "/music/incoming",
  "destination": "/music/converted",
  "files": [
    {"input": "Album/01.flac", "output": "Album/01.mp3"}
  ]
}
```

- `fix_extension` copies actual MP3 bytes to a .mp3 filename.
- `convert` encodes with libmp3lame at 320 kbps, or V0 for M4A. Disclose lossy sources.
- `split` needs numeric `start` and `end` in seconds per output. Use CUE INDEX 01 minutes, seconds and frames at 75 frames per second, or inspect embedded chapters using ffprobe. Check each file's timeline, gaps, overlaps, pregaps and last end against duration. Include a track list with times. Ask about missing or conflicting boundaries. MP3 stream copying cuts at frame precision. Other sources encode once as above.
- `tag` copies MP3s into the final reviewed folder structure. Every entry needs a `tags` object with exactly seven strings, e.g. `{"artist":"Harry James","title":"Ain't She Sweet","album":"1945 - Session","year":"1945","track":"1/12","disc":"","comment":"Harry James And His Orchestra"}`. Empty album, year, track or disc clears that field. Comment adds the credit to existing notes. Show the current pack value for both Genre and Composer, BPM removal and all cleared fields. Use a separate destination for each card.

Conversion and splitting take the first audio stream and copy compatible metadata. Flag multiple streams, embedded cover art and sidecar files for review. These operations do not transfer images. Include artwork preservation in the proposed filing or archive step. Keep the original media available.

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
