PHASE 2B SAFE STAGING — NO VIDEO GENERATION
1. Extract ZIP. Your original app is at FlowBatchRunner/app.py with only an added Prepare button.
2. Stop the old Phase 2A local bridge (Ctrl+C). Run start_bridge.bat from this package.
3. Run FlowBatchRunner/run_windows.bat. Scan your HTML and image folder.
4. Select Batch 1 and click Prepare selected batch for Flow.
5. In Chrome, go to chrome://extensions, remove/disable the old Phase 2A extension.
6. Enable Developer mode > Load unpacked > select this package's chrome_extension folder.
7. Open exactly one Flow tab at https://flow.google.com/.
8. In extension popup: Check staged batch > Create new project.
   If creation cannot be identified, click New project manually on Flow homepage.
9. Enable Agent mode manually if necessary. In Agent settings choose Confirm before generating: Always.
10. Upload the listed images manually through Agent + > Upload media. The app match report identifies filenames.
11. Click Paste batch into Agent (no send). Verify text, attachments and settings before any manual submission.

This test DOES NOT upload files, send the Agent prompt, generate videos, rename projects or download clips.
Prompt insertion uses cautious DOM detection; if the Flow UI changes it will refuse and report why.
The extension reads only flow.google.com and localhost bridge.
IMPORTANT: The localhost bridge is a prototype without authentication; use only on your trusted PC, stop it after testing, and do not expose the port beyond localhost.

PATCH 2B.1: Agent paste no longer relies on the literal session title "Untitled session".
If paste is refused, send the visibleFields diagnostics shown in the extension popup.
