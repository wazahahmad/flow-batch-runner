# Flow Batch Runner 1.3 — User guide

## Failures no longer stop the remaining queue

**Continue after failed batches** is on by default under Settings. A batch-level failure is saved, then the queue advances to the next eligible batch/profile. This includes Flow/Agent setup errors, failed generations, and failed exports. Missing/ambiguous image batches are recorded without submission and skipped; they do not consume a browser profile. Disable the option to stop at the first failed batch instead.

Finished, exactly named clips are exported independently after the 150-second minimum. A failed clip or failed export does not prevent the other finished clips from being saved. Per-clip results distinguish downloaded, generation error, download error, not generated/ready before monitoring ended, not started, and unknown. The runner never retries generation automatically. It continues watching partial jobs for up to 15 minutes; if the Agent reports an error it gives in-flight clips a further 60 seconds (and at least 150 seconds overall) before saving the available results. Late-finishing videos remain recoverable from the saved Flow project.

A batch is COMPLETE only after every expected clip is downloaded and verified. PARTIAL means some verified files were saved and others need attention. ERROR means the batch failed without verified files. REVIEW may indicate downloaded files are safe but profile closure needs checking. Failed/partial batches are skipped on subsequent queue runs until you explicitly restart them. A batch limit counts attempted browser batches, including failures; restarting a batch still sets the limit to one.

Open **History & recovery**, tick **Needs attention only**, and select a batch. The details show each clip's status/reason, saved file paths, profile, and project URL. **Save review report** exports the saved history as JSON. **Recover selected** opens the correct profile and prefills that batch’s clip names; open the saved project URL before clicking Download. Manual recovery also keeps successful downloads when another clip is missing. Recover existing videos and import them when possible; use Restart selected batch only when you intend a fresh generation attempt. Failed profiles remain open for manual inspection; successfully completed profiles close according to your setting.

User-requested Pause/Stop and exhausted profiles still stop the queue. A bridge-wide connection failure also stops it because the runner cannot safely control any batch without the bridge. Submitted jobs may continue remotely even after monitoring stops; inspect Flow before restarting.

## Smaller windows

The batch list keeps its scroll position and selection when background progress refreshes its status labels. It does not jump back to the first batch while you browse later batches.

The Prompts & folders and Settings pages have vertical scrollbars and mouse-wheel scrolling. The prompt editor and match lists scroll independently. Queue controls remain in a fixed footer and wrap into two rows at narrow widths. Fullscreen remains supported. The main window can shrink to 720×520; the history window has its own scrollable clip details.

## Start with pasted prompts

1. Open **Start Desktop App.bat** and choose **Prompts & folders**.
2. Paste your complete batches into the editor (Ctrl+V or **Paste clipboard**). Keep BATCH headings and scene headings on their own lines. Your draft saves automatically.
3. Choose the images folder and video output folder, then click **Check prompts & images**. The app opens **Batches & matches** so you can review every image before running.
4. In **Settings**, choose a start batch/profile if needed. Leave batch limit at **0** for the whole remaining queue. The current run scope is always displayed above the action buttons.
5. Click **Run automated queue** and approve. Run, Continue, Pause, and Stop after batch remain visible on every tab.

**Import file…** still accepts HTML and text exports. An unchanged imported HTML file retains its existing file-based progress. Editing its text switches to pasted-text mode and creates a separate queue when you check it. The source label shows which mode is in use. New pasted queues use content-based saved text files under `.runtime/prompts`; identical pasted text and the same output folder restore the same history. Different text creates separate progress and does not erase older history. Do not edit a submitted queue's text merely to resume it; use its unchanged source and Continue. Batch positions follow the order you paste them.

Example text:

```text
BATCH 1
scene 01 [REF: R2]
Video prompt: Your full scene prompt here.

scene 02 [REF: none]
Video prompt: Your next scene prompt here.

BATCH 2
scene 03 [REF: L7]
Video prompt: Your next batch begins here.
```

Mars-style `[N01]` headings and `ATTACH IN ORDER` lists are also supported, including multiple stills. Missing headings and duplicate scene IDs produce a clear error. The text editor is locked while a queue runs. Changed drafts invalidate the old match report until you check them again.

**Where controls moved:** restart and recovery are on **Batches & matches**; history/import downloads are under **History & recovery**; profile setup, skip lists, browser behavior, limits, run modes, staging, and reset are in **Settings**. No existing history is reset by the layout update.

## Your daily workflow

1. Open Start Desktop App.bat. The app restores the selected prompt file, folders, options and saved progress. Opening it never starts generation.
2. Leave Run mode on Automated queue and Batches on 0 (all remaining).
3. Click Run automated queue and approve the run summary. The runner starts at the first eligible unfinished batch and profile.
4. It processes one batch per eligible profile. Each batch is prepared, submitted once, monitored for at least 150 seconds, exported and verified before its profile closes.
5. When the available profiles in the round are exhausted, the runner saves the next batch and stops. You do not need to add profiles just because the prompt file contains more batches.
6. On a later day, reopen the app and click Continue saved queue. Confirm that your Flow credits have reset, then approve the run summary. The next round starts from profile 1 and the saved unfinished batch. Nothing starts merely because the date changed.

Example: with profiles 1–25, no skips, and 30 batches, round 1 processes batches 1–25 and stops with batch 26 saved. A later-day Continue uses profile 1 for batch 26, profile 2 for batch 27, and so on. Your already verified Batch 1 remains complete; it will not be generated again.

The date gate uses Asia/Karachi time (UTC+05:00). It does not query or guarantee Google's credit-reset time or balance: confirm the account credits have actually reset before continuing. A quota/error response is saved for review; the next batch/profile is attempted when failure continuation is enabled.

## Files and folders

| Option | What it does |
|---|---|
| Prompt editor / Import file | Paste complete batches directly or import an existing HTML/text export. Original prompt wording and scene order are preserved. |
| All images folder | Holds the scene stills and references. Every required match must be unique. |

**Reset selections** clears the selected HTML file, image/download folders, skip lists, batch/profile selections and run options, then saves the blank setup for the next app launch. It asks for confirmation and is blocked while a queue is active. Downloaded videos and saved batch/profile history are preserved; selecting and scanning the same HTML file and output folder restores their progress. Resetting selections does not restart generation or replenish daily profiles.

**Restart selected batch** is available on Batches & matches and in History & recovery. Select a batch, choose its Chrome profile number, and confirm. Previously submitted batches warn about duplicate generation and additional credits; used profiles warn to check remaining credits. The previous batch record (including project and download details) is archived under `attempts` in the same history JSON, and existing videos stay on disk. The selected batch becomes pending, is removed from the skip list, and its chosen profile is removed from the profile skip list. Start batch/profile are set accordingly and the batch limit becomes 1. Click Run or Continue and give the normal generation approval to execute it. Nothing starts merely by requesting a restart. Set the batch limit back to 0 when you later want the remaining queue. Only the explicitly chosen retry can reuse that profile; later batches still honor used-profile tracking. Pause/stop the queue and inspect any ongoing Flow jobs before restarting. This action does not cancel existing Flow jobs or reset daily credits.

The HTML reader also supports one `pre.batch-text` copy box per batch, as in the Mars prompts export. Bracketed clip headings such as `[N01]` split the clips; `ATTACH IN ORDER` lines identify references. Original batch text is preserved. Clip names such as `N01` are used for monitoring and MP4 downloads, while scene numbers match still filenames such as `STILL-M01`. A final batch may contain fewer than four clips. Reference suffixes remain distinct (`M-01` versus `M-01P`).

Card-based exports such as Case File 006 are also supported: each `div.card` contains its own `pre` with an ID such as `batch-0`. Actual `scene 01 [REF: ...]` headings split scene blocks; instructions and summary lines mentioning scene names are not treated as extra scenes. Batch boundaries, complete copy-box text, reference IDs, and output scene names are preserved.

When a clip has an `ATTACH IN ORDER` list, every explicitly named still is required, even if its number differs from the clip number or the clip needs multiple stills. For example, `N54` with `STILL-M55 · STILL-M56` requires both files. The match report shows a separate row for each clip/still pair. Explicit still letter prefixes are preserved; `STILL-T55` cannot replace `STILL-M55`. Clip names remain `N54` for output monitoring and recovery. The scene-number fallback applies only to older prompts without explicit still lists.

If any clip in a batch uses `ATTACH IN ORDER`, every clip in that batch must have a readable explicit still list. Missing lists block the batch rather than falling back to its clip number. Missing or duplicate image matches also block generation.

For manually downloaded videos, put the MP4 files in the output folder's `Batch_001` (or corresponding batch) subfolder. History → select the batch → Import verified downloads accepts both `N01.mp4` and suffixed names such as `N01_ca9ba756.mp4`. Exactly one file must match each expected clip; duplicate candidates or missing files stop the import. History selection remains selected during automatic refresh.

If Chrome starts but stays on “Connecting Flow Batch Runner,” the connection now uses the sending document's URL (Chrome's tab URL may still be stale during startup). The launch page retries delivery only and waits for the bridge to acknowledge the run; it never retries generation. After a connection failure with nothing submitted, reload the extension in that profile and Continue the same saved batch/profile.

Keep Chrome at a normal window size during runs. The runner opens a full-size Flow window because Flow can hide Agent mode in a compact window. Sign-in and unexpected dialogs require your attention.

Image filenames are matched without case sensitivity. Scene/still images support `STILL-M01`, `STILL-T01`, `STILL R01`, `scene-01`, `scene 01`, `scene_01`, `still-01`, and `still-M01` (plus the image extension). The number selects the scene; letters after `STILL` or `scene` may vary. Leading zeros and spaces, hyphens, or underscores are accepted. Descriptions after a separator are allowed, such as `STILL-M01_final.png`.

Reference IDs retain their letter prefix: prompt `R-01` matches `R01.png`, `R-01.png`, or `R_001.png`; `T02` matches `T-02.png`. `R01` never matches `T01`, and scene 1 never matches scene 10. If two files match the same required image, the app blocks generation until you remove the ambiguity. Use Scan/check before running after changing images.
| Video download folder | Existing parent folder for Batch_001, Batch_002, etc. Use a separate folder for a different generation file. |
| Browse | Selects the corresponding file/folder. Pause before changing input files. |
| Check all batches / Check prompts & images | Parses prompts and reports missing or ambiguous images. It does not generate videos. |
| Save settings | Persists the selected paths, run mode, start numbers, batch limit, skip lists, step delay and close/skip options. |

Progress is tied to the absolute prompt-file path, its content hash and output folder. Reopen the same file and output folder to restore its history. Editing/moving the prompt file or choosing another output folder creates separate history, so check the selection before starting.

## Queue options

| Option | What it does |
|---|---|
| Chrome profile number | Starting numbered profile for a new run. The number comes from Chrome's display name, not its internal folder. Main Account is unnumbered and is not selected by the queue. |
| Start batch | First batch considered by a new run. Completed/skipped batches are still excluded. Continue restores the saved checkpoint instead. |
| Automated queue | One credit-spending confirmation at run start, then automatic preparation, submission and downloads for each eligible batch. |
| Generate queue | Same queue, but requires Approve generation for each prepared batch. |
| Prepare only | Creates/prepares one project and stops before submitting. |
| Batches (0 = all) | Maximum attempted browser batches during this run, including failures. 0 removes the batch-count limit. |
| Step delay | Delay between preparation actions, from 0 to 10 seconds. It does not change the minimum 150-second generation wait. |
| Skip batches | Comma-separated numbers/ranges, e.g. 2,5,8-10. These batches are left ungenerated. Skipping a batch does not consume a profile. |
| Skip profiles | Same syntax for profile numbers. They are excluded from the round. The next eligible numbered profile is selected. |
| Skip verified completed batches | Skips completed batches whose saved MP4 sizes/hashes still match. Previously submitted batches are protected against automatic resubmission even if this is unchecked. |
| Close completed profile windows | Closes normal/popup windows in that completed profile only after every required video is saved. Other profiles are not targeted. Keep unrelated work out of queue profiles. |

Profiles are used once per round. They do not wrap automatically. The former Allow previously used profiles option has been replaced with the explicit later-day Continue workflow. New profiles can be added to the setup later.

## Buttons and stopping

| Button | What it does |
|---|---|
| Run automated queue | Checks eligible profiles/extensions/images and starts only after the run confirmation. It accepts a file larger than the available profile count. |
| Approve generation (spends credits) | Sends a separately approved batch in Generate queue mode. Automated queue handles this after its startup approval. |
| Pause queue | Requests a pause at the next safe checkpoint. Already submitted work can continue in Flow. A pause during downloads may leave partial downloads for recovery. |
| Stop after current batch | Completes that batch's downloads, then stops before another profile opens. |
| Continue saved queue | Resumes the saved position. After profile exhaustion, it is available on a later day and restarts profiles at 1 only after you confirm reset credits and approve the run. After an ordinary stop it continues at the saved next batch/profile. |
| Prepare selected batch for Flow | Stages the selected batch for the extension's manual preparation controls; it does not submit generation. |
| Profile setup | Lists numbered names/internal folders and extension installation metadata, and can open the selected profile's extensions page. |
| Progress / profile history | Shows each batch's status, profile assignment, current step and Flow project URL for this prompt file. Assignments from earlier rounds remain visible. |
| Recover downloads | Opens the existing-video recovery page in the chosen numbered profile. Open the correct existing Flow project first. No generation is submitted. |

The history window also offers Import verified downloads for selected batch. After recovery, select the batch and import its exact named MP4 files from its Batch_NNN folder. Confirm only when they belong to the selected generation file. This records hashes and marks the batch complete.

## What is saved

- Selected settings and paths: .runtime/settings.json (with the existing home-folder configuration retained for compatibility).
- Per-file batch/profile assignments, project URLs, generated/downloaded status and file hashes: .runtime/history/*.json.
- Round number, most recent profile-use date, next batch/profile and stop reason: the same history file.
- Local diagnostic logs: .runtime/app-error.log and bridge logs.

Keep .runtime/history when updating the application. Do not delete it to retry a failed submission: that removes duplicate-submission protection. The app saves progress as it runs, not only when you click Save settings.

## Errors, interrupted runs and recovery

A submitted batch is never automatically generated a second time. If the app closes, the network fails, Flow reports an error or results are uncertain, inspect the saved project. Recover the existing videos, then import verified downloads. If you deliberately want to leave that batch behind, add it to Skip batches and start a new run. Continue does not silently discard a failed/submitted batch.

If a completed file is missing or changed, it is no longer verified. Recover it rather than regenerating the prompt automatically. Identical downloads are reused; different existing files are preserved with a suffix. Automatic outputs are original 720p MP4s, named scene_01.mp4, etc., in Batch_001, etc.

## Extension setup

Every intended Chrome profile needs the current extension and a signed-in Flow account. Main Account must remain excluded. Install only the chrome_extension folder from this installation; do not also load archive copies. Reload after extension changes. Profile setup reads installation metadata; actual connection and required Flow controls/settings are checked when a run opens the profile. Authentication and unexpected permission dialogs require the user.

The runner does not verify or bypass authentication, purchase credits or change account security settings. Leave the computer awake and online. Flow interface/account/model changes can require an app update. Multi-profile unattended generation should be live-verified after profile installation; development checks do not spend credits.

## Update the app and extension

Let any active batch finish. Keep the existing runtime folder, replace the app files, restart the app and bridge, and reload the included extension in every intended profile.

In **Settings → Flow video model**, enter the full model name shown in Flow. A blank field uses **Omni 1.1 Flash**. The runner saves the field and uses the same choice throughout a queue run. It selects and verifies the saved model for each batch. If a profile lacks the requested option, the batch fails before generation and follows your existing queue failure setting.
# Collect videos into one folder for CapCut

After the queue finishes or pauses, open **Batches & matches → Collect videos for CapCut…** and choose a destination folder. The button copies verified downloads belonging to the currently checked prompt project, including successful downloads from partially failed batches. Files use names such as `001_N01.mp4` or `002_scene 05.mp4`, keeping batches in order in a flat folder.

Original batch files stay in place so progress verification and recovery continue to work. Repeating collection skips identical files. Different files with the same destination name are never overwritten; choose a separate folder for each project or regenerated version. Missing or changed files are listed for attention. Manually downloaded clips must first be imported and verified through **History & recovery**. Collection does not generate videos or spend credits.

Prompt parsing supports bracketed clip headings such as `[N01]` and `[scene 01]`, and scene headings such as `scene 01 [REF: R1]`. Both `ATTACH IN ORDER:` and `ATTACH (in this order):` accept explicit still lists, including multiple `scene 01` or `STILL-M01` assets per clip. Explicit still requirements override clip numbering; comma-separated reference IDs are included. Review the matches before running. Unrecognized formats require a parser update; the app cannot safely infer arbitrary prompt structures.

