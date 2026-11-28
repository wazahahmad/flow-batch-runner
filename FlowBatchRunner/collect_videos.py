"""Build a flat editing folder without changing download history."""
import re
import shutil
from pathlib import Path

try:
    from .run_history import file_digest
except ImportError:
    from run_history import file_digest


def collect_videos(history, batches, destination):
    destination = Path(destination).resolve()
    destination.mkdir(parents=True, exist_ok=True)
    copied = existing = 0
    errors = []
    for number, titles in enumerate(batches, 1):
        row = history.record(number)
        for item in row.get('downloads', []):
            title = item.get('title')
            if title not in titles:
                errors.append(f'Batch {number}: unrecognized clip {title!r}')
                continue
            try:
                source = Path(item['path']).resolve(strict=True)
                if not source.is_relative_to(Path(history.output).resolve()):
                    raise ValueError('File is outside the video download folder')
                digest = file_digest(source)
                if source.stat().st_size != item['bytes'] or digest != item['sha256']:
                    raise ValueError('File changed since download verification')
                safe = re.sub(r'[^\w -]', '_', title)
                target = destination / f'{number:03d}_{safe}.mp4'
                if target.exists():
                    if file_digest(target) == digest:
                        existing += 1
                        continue
                    raise ValueError(f'{target.name} already exists with different contents; choose another folder')
                # Exclusive creation prevents accidental replacement of an existing file.
                created = False
                try:
                    with target.open('xb') as output:
                        created = True
                        with source.open('rb') as stream:
                            shutil.copyfileobj(stream, output)
                    if file_digest(target) != digest:
                        raise ValueError('Copy verification failed')
                except Exception:
                    if created:
                        target.unlink(missing_ok=True)
                    raise
                copied += 1
            except (OSError, ValueError, KeyError) as error:
                errors.append(f'Batch {number}, {title}: {error}')
    return copied, existing, errors
