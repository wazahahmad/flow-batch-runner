"""Persistent progress for one prompt file and output folder; never retry uncertain submissions."""
import hashlib
import copy
import json
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path


def local_day():
    return datetime.now(timezone(timedelta(hours=5))).date().isoformat()


class ProfilesExhausted(ValueError):
    def __init__(self,batch):
        self.batch=batch
        super().__init__(f'Available profiles for this round are finished. Saved at batch {batch}; click Continue on a later day to restart with profile 1.')


def parse_numbers(value):
    result = set()
    for part in str(value).split(','):
        part = part.strip()
        if not part:
            continue
        fields = part.split('-')
        if len(fields) > 2 or any(not x.strip().isdigit() for x in fields):
            raise ValueError('Use numbers or ranges, for example 2,5,8-10')
        first, last = int(fields[0]), int(fields[-1])
        if not 1 <= first <= last <= 9999:
            raise ValueError('Skip numbers must be between 1 and 9999, in ascending ranges')
        result.update(range(first, last+1))
    return result


def file_digest(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as source:
        for block in iter(lambda: source.read(1024*1024), b''):
            digest.update(block)
    return digest.hexdigest()


def existing_downloads(folder, titles):
    """Resolve exact clip titles or Flow's suffixed manual downloads, never guess duplicates."""
    folder = Path(folder)
    files = list(folder.glob('*.mp4'))
    result = []
    for title in titles:
        stem = title.replace(' ', '_')
        pattern = re.compile(re.escape(stem) + r'(?=$|[_. -])', re.I)
        matches = [p for p in files if pattern.match(p.stem)]
        if len(matches) != 1:
            raise ValueError(f'{title}: found {len(matches)} MP4 files in {folder}. Keep exactly one matching download.')
        path = matches[0]
        result.append(dict(path=str(path.resolve()), bytes=path.stat().st_size, title=title))
    return result


class History:
    def __init__(self, source, output, root=None):
        self.lock = threading.RLock()
        self.source = str(Path(source).resolve())
        self.output = str(Path(output).resolve())
        content = file_digest(source)
        self.key = hashlib.sha256((self.source+'\0'+content+'\0'+self.output).encode()).hexdigest()
        folder = Path(root) if root else Path(__file__).resolve().parent.parent / '.runtime' / 'history'
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / (self.key + '.json')
        self.data = dict(version=1, source=self.source, source_sha256=content, output=self.output, batches={})
        if self.path.exists():
            self.data = json.loads(self.path.read_text(encoding='utf-8'))
            if self.data.get('version') != 1 or self.data.get('source_sha256') != content:
                raise ValueError('History version or source fingerprint does not match')
        self.data.setdefault('cycle',0)
        self.data.setdefault('cycle_date',local_day())
        self.data.setdefault('queue_state',{})
        self.save()

    def save(self):
        with self.lock:
            temporary=self.path.with_suffix('.tmp')
            temporary.write_text(json.dumps(self.data,indent=2),encoding='utf-8')
            temporary.replace(self.path)

    def checkpoint(self,**values):
        with self.lock:
            self.data['queue_state'].update(values)
            self.save()

    def queue_state(self):
        with self.lock:return dict(self.data.get('queue_state',{}))

    def begin_next_day(self,today=None):
        today=today or local_day()
        with self.lock:
            if today<=self.data['cycle_date']:
                raise ValueError('This profile round was used today. Continue is available on a later day. Confirm your Flow credits have reset before continuing.')
            self.data['cycle']+=1
            self.data['cycle_date']=today
            self.data['queue_state'].update(reason='resuming',profile=1)
            self.save()

    def record(self, number):
        with self.lock:
            return dict(self.data['batches'].get(str(number), {}))

    def update(self, number, **values):
        with self.lock:
            row = self.data['batches'].setdefault(str(number), {})
            row.setdefault('cycle',self.data['cycle'])
            if values.get('submitted') and not row.get('submitted'):
                self.data['cycle_date']=local_day()
            row.update(values, updated=time.time())
            self.save()

    def used_profiles(self,all_cycles=False):
        with self.lock:
            rows=list(self.data['batches'].values())+[row for attempts in self.data.get('attempts',{}).values() for row in attempts]
            return {int(row['profile']) for row in rows
                    if row.get('profile') and (all_cycles or row.get('cycle',0)==self.data['cycle'])
                    and (row.get('submitted') or row.get('status') == 'complete')}

    def restart_batch(self,number,profile):
        """Explicit user-authorized retry; retain earlier submissions and files."""
        if int(number)<1 or int(profile)<1:raise ValueError('Choose a positive batch and profile number')
        with self.lock:
            previous=self.record(number)
            if previous:
                self.data.setdefault('attempts',{}).setdefault(str(number),[]).append(copy.deepcopy(previous))
            self.data['batches'][str(number)]=dict(status='pending',submitted=False,cycle=self.data['cycle'],
                restart_authorized=True,restart_profile=int(profile),step='Explicit restart requested; waiting for Run approval',updated=time.time())
            self.checkpoint(reason='paused',batch=int(number),profile=int(profile))

    def verified(self, number):
        row = self.record(number)
        if row.get('status') != 'complete' or not row.get('downloads'):
            return False
        try:
            return all(Path(item['path']).resolve().is_relative_to(Path(self.output))
                       and Path(item['path']).stat().st_size == item['bytes']
                       and file_digest(item['path']) == item['sha256'] for item in row['downloads'])
        except (OSError, KeyError):
            return False

    def check_downloads(self, downloads):
        if not downloads:
            raise ValueError('Cannot mark a batch complete without downloaded files')
        checked = []
        for item in downloads:
            path = Path(item['path']).resolve(strict=True)
            if not path.is_relative_to(Path(self.output)) or path.stat().st_size != item['bytes']:
                raise ValueError('Downloaded file is missing or outside the selected output folder')
            with path.open('rb') as source:
                if source.read(12)[4:8] != b'ftyp':
                    raise ValueError('Downloaded file is not an MP4')
            checked.append(dict(item, sha256=file_digest(path)))
        return checked

    def complete(self, number, downloads, **values):
        checked=self.check_downloads(downloads)
        clips=dict(values.pop('clips',self.record(number).get('clips',{})))
        for item in checked:
            if item.get('title'):clips[item['title']]=dict(status='downloaded',path=item['path'])
        self.update(number, status='complete', submitted=True, downloads=checked,clips=clips,failed_run=False,error='', **values)

    def failure(self,number,reason,downloads=(),clips=None,**values):
        checked=self.check_downloads(downloads) if downloads else []
        self.update(number,status='partial' if checked else 'error',step=reason,error=reason,
                    downloads=checked,clips=clips or {},failed_run=True,**values)


def select_next(total, batch_start, profile_start, available, history,
                skip_batches=(), skip_profiles=(), skip_completed=True, reuse_profiles=False,skip_failed=False):
    batch = batch_start
    while batch <= total:
        if skip_failed and history.record(batch).get('status') in ('error','partial','review'):
            batch+=1
            continue
        if batch in skip_batches or (skip_completed and history.verified(batch)):
            batch += 1
            continue
        row = history.record(batch)
        if row.get('submitted') or row.get('status') == 'complete':
            raise ValueError(f'Batch {batch} was submitted previously. Recover its downloads or explicitly skip it; it will not be regenerated.')
        break
    if batch > total:
        return None
    used = set() if reuse_profiles else history.used_profiles()
    retry=history.record(batch)
    if retry.get('restart_authorized') and retry.get('restart_profile')==profile_start and profile_start in available and profile_start not in skip_profiles:
        return batch,profile_start
    profiles = sorted(n for n in available if n >= profile_start and n not in skip_profiles and n not in used)
    if not profiles:
        raise ProfilesExhausted(batch)
    return batch, profiles[0]
