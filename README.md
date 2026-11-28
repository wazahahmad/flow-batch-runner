# Flow Batch Runner

Flow Batch Runner is a Windows desktop tool for producing batches of video clips in Google Flow. Paste scene prompts or import a text or HTML prompt export, match each scene to its local reference images, and run the checked queue through Flow Agent. The runner names and verifies your MP4 downloads and saves progress so you can recover clips or continue a queue later.

## What it does

- Checks scene names, reference IDs, and image attachment order before submitting a batch. Missing or ambiguous image matches are flagged for review.
- Offers three run modes. **Prepare only** stages one batch, **Generate queue** asks for approval before each submission, and **Automated queue** asks once before running eligible batches.
- Processes one batch at a time using configured, signed-in, numbered Chrome profiles. When the available profiles are exhausted, the runner saves the next batch for a later approved run.
- Saves verified clips in numbered folders such as `Batch_001`. Finished clips can be saved even when other clips in the same batch fail. History records the Flow project URL and each clip’s result.
- Recovers existing videos without spending generation credits and can collect verified clips into one ordered folder for editing in CapCut.

## Quick start

1. Install Python 3 with Tkinter and the Windows Python launcher (`py`), and install Google Chrome. The desktop app and bridge use the Python standard library.
2. In each numbered Chrome profile you plan to use, sign in to Google Flow. Open `chrome://extensions`, enable **Developer mode**, select **Load unpacked**, and choose the repository’s `chrome_extension` folder.
3. Double-click **Start Desktop App.bat**. The desktop app can start the local bridge when needed. **start_bridge.bat** starts it separately for troubleshooting.
4. Paste your batches or import a supported prompt file. Select your reference image and video output folders, then click **Check prompts & images**.
5. Review the matches, choose a run mode in **Settings**, and start the queue. The model defaults to **Omni 1.1 Flash**. To use another model, enter its exact Flow display name.

```text
BATCH 1
scene 01 [REF: R2]
Video prompt: A slow push toward a research vessel at dawn.

scene 02 [REF: none]
Video prompt: A wide view of waves breaking off the bow.
```

See the [user guide](USER_GUIDE.md) for naming rules, supported HTML layouts, explicit attachment order, minimized browsing, and queue recovery.

## How it works

| Component | Role |
| --- | --- |
| [Windows desktop app](FlowBatchRunner/) | Parses prompts, matches files, plans batches and saves queue history. |
| [Local bridge](local_bridge.py) | Coordinates the desktop app and Chrome extension over `127.0.0.1:8765`. |
| [Chrome extension](chrome_extension/) | Prepares Flow Agent, submits approved batches, monitors clips and exports videos. |

Flow performs generation under the signed-in Google account and applies its available models, credits, and limits. The extension depends on the Flow interface, so interface changes can interrupt automation. A stopped local queue can leave a submitted job running in Flow. Check **History & recovery** before restarting a submitted batch. The app keeps saved settings, prompt drafts, and history in `.runtime/`. Preserve that folder locally when updating.

## Development

From the project root, run the automated checks in PowerShell:

```powershell
py -3 -m unittest discover -p "test_*.py"
node --test (Get-ChildItem chrome_extension -Filter "*.test.cjs" | Select-Object -ExpandProperty FullName)
```

These checks use local data and mocks. Validating a live generation requires a signed-in Flow profile and an approved run.

Flow Batch Runner is an independent project for use with Google Flow.
