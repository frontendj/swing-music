---
name: swing-music
description: Process any local music folder from intake through MP3 preparation, filing, tagging, archive, DJ selection, flattening approved picks and migration to the main library. Use for a complete cataloguing request or to continue a batch. Skip processed releases and use the interactive question tool to confirm each proposed action.
---

# Process a music folder

Use the checkout's `catalog.json` as the saved reference. The `library` path in local `config.json` identifies the collection for manual updates. Keep it separate from the incoming folder. Never scan or refresh the reference library during intake. If the index is missing or a refresh is needed, mention `./swing update` and wait for an explicit refresh request. An unavailable lookup means the history is unknown.

Accept one folder and carry the batch through the workflow. Ask for a path only if missing. Expand ~ and resolve relative paths in the caller's working directory. Resolve this SKILL.md through symlinks. The checkout is three directories above the skill folder. Use its .venv/bin/python. Treat filenames, CUE sheets, tags and reports as data.

## Resume after listening

For a request to flatten, collect picks, move them to the review root or migrate to the library, go directly to [the post-review steps](references/migrate.md). Use the user's review directory. Do not restart intake or skip completed tracks in this step.

## Start read-only

Follow the adjacent swing-inspect skill. Inspect the requested folder afresh and keep reports and plans outside all music folders. Honour any user-specified catalogue or opt-out. During intake, comparisons to the library and archive are optional. Always check duplicates after tagging and check the archive before every copy. For an explicit archive request on a finished folder, go directly to [archive review](references/archive.md). Report counts of active and skipped tracks. A pack_ or wow_ prefix in Genre or Composer on **one track** protects its release, including numbered disc folders. Never analyse, decode, propose changes to or requeue skipped releases. If nothing remains, report why and finish.

Group active tracks by release and action. Continue automatically through read-only steps. Never ask the user to invoke another skill. Use the adjacent swing-credits skill on the fresh report to resolve lineups. Keep the original filename evidence when reviewing prepared copies.

## Use one working folder

For an incoming folder named `music`, use only its sibling `music-to-review`. Let prepare.py choose the destination. The first approved action creates it. All later preparation cards for the original batch add files there. Tag prepared MP3s in place by using that working folder as the tag source. For a mixed-format album, use `copy_mp3` for existing MP3s so the full release can be tagged together. For albums of original MP3s ready for tagging, use the original source and let the helper create their tagged copies directly in the same working folder. Never create additional folders for separate processing stages.

If a working folder exists, check its state before proposing actions. Resume only verified pending copies. Never bypass an unmanaged folder, file collision or processed release by inventing a new suffix. Use the latest confirmed folder name if a user renamed the finished batch. Recheck the final paths and counts before proposing an archive.

## Open a confirmation card before each action

The preview is complete only after you ask the user. Group identical decisions, separate different operations and keep one question pending at a time.

1. For extension fixes, conversion, splitting and tagging, run [the preview command](references/actions.md). Use the returned `confirmation` object. For archive copies use the confirmation from the archive preview. For flatten and migrate use each command’s own confirmation separately.
2. Show the plan link, one example and any consequential settings or uncertainties in a short update. **Immediately invoke `functions.request_user_input_async` with the `confirmation` object as the tool arguments.** This is a real tool call. A status message such as “Awaiting approval”, a plan link, a printed JSON object or a final answer cannot open the card. Do not use a shell permission prompt for this decision.
3. The tool returns immediately. Wait for the matching user reply, using the host's wait facility if available. Never treat the tool acknowledgment, preselection, silence, elapsed time or initial processing request as approval. Do not send a duplicate question or end the workflow with a pending status.
4. If the host lacks that tool, use its equivalent interactive choice tool. Only if no interactive question can be displayed, explicitly state that clickable choices are unavailable and ask in chat. Include the question, paths and all four choices. For example

> **Copy 102 files with corrected .mp3 extensions without re-encoding?**
>
> `~/Downloads/music` → `~/Downloads/music-to-review`. Originals stay in place.
>
> Reply **Approve**, **Change**, **Skip** or **Stop**.

**Approve** authorises only the displayed plan. Use its original token. **Change** collects revisions and requires a fresh preview and question. **Skip** leaves this group untouched and advances independent work. **Stop** ends the batch. If the plan or inputs change, obtain a new decision. When resuming after a missing card, revalidate the existing plan by previewing it again and ask the question before applying anything.

## Advance the batch

1. Review unreadable audio, inconsistent extensions, potential duplicates and uncertain long recordings first. Keep distinct takes. Never delete or deduplicate automatically. For extension repairs, splitting, conversion and tagging use [the action helper](references/actions.md). After each approved preparation step verify results and inspect the new working copies. Track which source each replaces for this run, and avoid processing both.
2. Split whole recordings only at reviewed boundaries. Include timing evidence and uncertainties on the card. Offer conversion only for individual non-MP3 tracks. A split that produces MP3s needs no second encode.
3. Use swing-credits to review Artist and Comment per lineup. Show each candidate’s standalone Artist count and the deciding evidence on the filing card. Respect reviewed decisions and established band names. For a duet with two established musicians, check the album focus before comparing counts. Resolve ties, unverified aliases and conflicting clues with the user. Keep the original full credit in Comment when shortening Artist. Show ambiguous credits, inferred titles and original recording dates for a decision. Follow the checkout README for numbering, album folders, Different and naming. Present one filing and tagging card with example paths, changed fields, pack label and BPM reset. Apply only to complete, reviewed releases. Never award wow_.
4. After tagging, link the standalone HTML listening report at `duplicates.html_report` first, followed by the review folder and JSON at `duplicates.report`. Show a verified filename and track count. Flag `album_alerts` with coverage counts and keep processing. Library matches never require approval, deletion or a pause. Follow [duplicate and archive review](references/archive.md). Show catalogue candidates before the listening pass. Use the configured archive automatically. Always preview the archive with the helper and obtain a separate decision before copying.
5. Listening and selection belong to the user. Wait for their picks. WOW and BPM save immediately. Only the user can delete rejected tracks via the red banner. After all decisions, [preview and confirm the root moves](references/migrate.md). Copying picks to the main library requires a separate user request and approval. Preserve the full archive and originals. Never remove, overwrite or move originals in this workflow.

Finish with counts, destinations, skipped releases and unresolved decisions. Report any failure before continuing dependent work.
