"""Package the active app without local settings, prompts, history, or logs."""
import hashlib
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

root = Path(__file__).resolve().parent
release = root / 'releases'
release.mkdir(exist_ok=True)
archive = release / 'FlowBatchRunner-1.3.zip'
files = [root/name for name in ('README.md', 'USER_GUIDE.md', 'Start Desktop App.bat', 'start_bridge.bat', 'local_bridge.py')]
files.extend(path for path in [root / 'LICENSE'] if path.is_file())
files.extend(root.glob('test_*.py'))
for folder in ('FlowBatchRunner', 'chrome_extension'):
    files.extend(path for path in (root/folder).iterdir()
                 if path.is_file() and not path.name.startswith('diagnostics.'))
with ZipFile(archive, 'w', ZIP_DEFLATED) as output:
    for path in sorted(set(files)):
        output.write(path, 'FlowBatchRunner-1.3/'+path.relative_to(root).as_posix())
    output.writestr('FlowBatchRunner-1.3/RELEASE-NOTES.txt',
        'Flow Batch Runner 1.3 - 2026-11-01\n'
        'Automated queue, independent skip lists, persistent per-file progress and profile assignments,\n'
        '150-second minimum, verified MP4 export, profile closure acknowledgement,\n'
        'setup checks, duplicate-run guard, pause/stop controls and download-only recovery.\n'
        '86 automated checks passed. Four-scene export recovery was previously live-tested.\n'
        'Flexible scene/still prefixes and reference separators/zero-padding are supported.\n'
        'Daily round exhaustion saves the next batch. Later-day Continue resets profiles to 1.\n'
        'Multi-profile generation still requires extension setup and subsequent live validation.\n'
        'Start with Start Desktop App.bat. Requires Python 3 with Tkinter and Chrome.\n'
        'Reload profile 1 extension and load chrome_extension once in every other intended profile.\n'
        'Preserve all of .runtime during updates, including prompt sources and history.\n'
        'New three-tab UI, pasted prompts, draft autosave, stable text-source history and HTML import.\n'
        'Continue after batch failures, verified partial exports, per-clip recovery reports and scrollable pages.\n'
        'Restart the bridge and app, then use the included extension for the configurable Flow video model.\n')
with ZipFile(archive) as check:
    if check.testzip():raise RuntimeError('Archive verification failed')
    required=['FlowBatchRunner-1.3/FlowBatchRunner/prompt_text.py','FlowBatchRunner-1.3/FlowBatchRunner/run_history.py',
              'FlowBatchRunner-1.3/chrome_extension/video_export.js',
              'FlowBatchRunner-1.3/Start Desktop App.bat', 'FlowBatchRunner-1.3/USER_GUIDE.md']
    if any(name not in check.namelist() for name in required):raise RuntimeError('Release missing required files')
digest=hashlib.sha256(archive.read_bytes()).hexdigest()
(release/'FlowBatchRunner-1.3.sha256').write_text(digest+'  '+archive.name+'\n', encoding='utf-8')
print(json.dumps(dict(archive=str(archive),bytes=archive.stat().st_size,sha256=digest,files=len(files)),indent=2))





