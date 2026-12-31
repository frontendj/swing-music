# After listening

Keep review, collection and library copying separate. Resolve the skill symlink and use the checkout as `repo`. Use the requested `_TO_REVIEW` folder as `review` and its sibling `_TO_LIBRARY` as `picks`. Legacy folders ending in `-to-review` collect in place, so use the same path for both. These operations use current files and saved decisions. Never infer acceptance from a file still being present.

## Collect accepted tracks

For instructions on moving files directly in the listening report, use **Preview moves**, select the review folder if needed, choose its parent when prompted, check the filenames and use the move button and confirmation dialog. Leave the browser action to the user. For an agent-run flatten request, use the command and confirmation card below.

Run `"$repo/swing" flatten "$review"`. Lead with the returned `html_report`, count the moves and collisions, and give an example source and destination. If `cleanup` contains files, disclose the count and paths for permanent deletion, including any artwork or audio in other formats. Only the listed extras in the review folder are eligible. This preview checks the whole batch. For pending tracks, stale decisions or incomplete review, stop before moving anything and help the user finish the listening pass. Do not mark tracks yourself. WOW and BPM save immediately. Rejection alone does not delete anything. Deleting rejected copies is an independent action the user can take via the red banner.

For a request to perform the moves, follow the [confirmation steps](../SKILL.md#open-a-confirmation-card-before-each-action) with the returned confirmation. A preview-only request ends with the plan. Only after approval run `"$repo/swing" flatten "$review" --approve "$token"`. Report the verified move and cleanup counts, link the move receipt and the folder, and stop. For `_TO_REVIEW`, resolve remaining rejects before collection. Collection moves accepted and WOW tracks to `_TO_LIBRARY`, moves the launcher and both JSON records to the parent and removes the empty review tree. Keep originals and the archive unchanged.

## Copy into the library

Only on a separate migration request run `"$repo/swing" migrate "$picks"`. If the report is blocked because the picks are still in albums, return to the move preview. Never use a move approval to copy files.

Show proposed destinations and the catalogue evidence behind non-exact artist matches. If a folder is unresolved, offer the actual existing style folders in `available_styles` and ask which to use. Never assume a style from tempo. Pass repeated `--route "Artist=Folder"` or `--route "Relative filename.mp3=Folder"` options and preview again. File choices take precedence. Link the HTML and JSON. Explain all suffix changes, possible matches and byte-identical skips. If nothing is new, stop.

On an actionable copy request use the returned confirmation card and keep the token private. Only after approval repeat that exact command including the same routes with `--approve "$token"`. Report the copy count and receipt. Keep the staged picks. Refresh the library catalogue only on explicit request. For a changed plan or interrupted action, preview again and obtain fresh approval before continuing.
