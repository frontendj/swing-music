# Review duplicates and preview the archive

After each approved tag action, read `duplicates` from its result. Lead with a link to `duplicates.html_report`, the self-contained listening report for the entire batch. Include `duplicates.report` as its JSON companion. The HTML file opens directly from disk. No server is needed. Recording links need local music files. If missing or resuming a finished folder, run `"$repo/swing" review "$review"` to regenerate both reports. Use the returned `html_report` and `report` paths. If `html_warning` is present, surface it and link the saved JSON. Keep both reports outside the music folders. If the comparison fails, surface the warning and continue without retagging.

Summarise each album alert with its path, status and same-album track count out of total tracks. Separate matches in unrelated albums from possible repeat releases. Report which signals agree, including filename, artist and title, size and duration. Size plus duration alone is weak evidence. Do not call a match an identical recording or ask the user to decide before continuing. Always keep the full review batch available.

A pack marker protects completed tracks from intake. It does not prevent a final comparison or an explicit archive review. If the user is resuming archiving a finished folder, start here and preserve its tags.

Use the checkout's `config.json` setting `archive`. If missing, ask once for the destination and offer to save it with `"$repo/swing" configure --archive "$folder"`. Never infer it from the library. If configured but unavailable, explain the issue before changing the setting.

Verify the review folder contains the intended complete releases and artwork. Preview the entire current batch, including matches across earlier cards. This command writes nothing.

```sh
"$repo/swing" archive "$review"
```

- Show counts per release and link the generated HTML listening report. Use the nearest catalogue match for each track and retain other candidates in the detailed report. Separate matches within two seconds from other versions. Include library paths and duration differences. Highlight repeated Artist and Title within the batch.
- If `duplicates.checked` is false, show the warning. Never call an unchecked catalogue clean. Do not refresh the user's catalogue automatically.
- A catalogue match alone never removes a song from the full archive. The user decides what to keep for DJ use after listening.
- Report the configured destination, existing album folders, identical files and their locations, conflicts and excluded files. Check if an existing release contains other versions. If blocked, stop and show the conflicts. Never silently create a renamed album or overwrite an existing file. If nothing needs copying, report that and continue to listening.
- For an actionable preview, follow the [confirmation steps](../SKILL.md#open-a-confirmation-card-before-each-action) using the returned `confirmation` object. Keep the token private. Only after Approve, run the same command with the approved token.

```sh
"$repo/swing" archive "$review" --approve "$token"
```

Verify the reported copied count. If the preview changed or copying failed, preview again and review any files already copied. Never retry with a new token without a fresh decision. Keep all working files intact.
