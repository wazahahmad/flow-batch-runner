from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path
import base64
import hashlib
import json
import mimetypes
import secrets
import threading
import time
import re
import socket
import urllib.request
from urllib.parse import urlsplit, parse_qs

BATCH = None
ASSETS = []
LOCK = threading.RLock()
RUN = None
DOWNLOAD_SESSIONS = {}
MAX_IMAGE_BYTES = 25 * 1024 * 1024
MAX_BATCH_BYTES = 150 * 1024 * 1024
IMAGE_EXTS = {'.png', '.jpg', '.jpeg', '.webp', '.bmp', '.gif'}


def record_run():
    """Local diagnostics without approval tokens, prompts, or signed media URLs."""
    if not RUN:
        return
    diagnostic = {key: RUN.get(key) for key in
                  ('id', 'status', 'step', 'batch_number', 'profile_number',
                   'mode', 'command', 'submission_approved', 'updated')}
    try:
        folder = Path(__file__).resolve().parent / '.runtime'
        folder.mkdir(exist_ok=True)
        (folder / 'run-status.json').write_text(json.dumps(diagnostic, indent=2), encoding='utf-8')
    except OSError:
        pass


def active_run():
    if RUN and RUN['status'] == 'queued' and time.time() - RUN['created'] > 60:
        RUN.update(status='error', step='Chrome extension did not connect. Reload the extension in the chosen profile and run again.')
    if RUN and RUN['status'] in ('running', 'awaiting_approval') and time.time() - RUN['updated'] > 240:
        RUN.update(status='error', step='Extension stopped reporting progress. Inspect Flow before starting a new run.')
    return RUN and RUN['status'] in ('queued', 'running', 'awaiting_approval')


def start_run(obj):
    global RUN, BATCH, ASSETS
    with LOCK:
        if active_run():
            raise ValueError('A batch is already being prepared. Wait for it to finish.')
        if not re_profile(obj.get('profile_directory', '')):
            raise ValueError('Invalid Chrome profile directory')
        batch, paths = prepare_batch(obj['batch'])
        if obj.get('mode','prepare') not in ('prepare','generate'):raise ValueError('Unknown run mode')
        if obj.get('mode')=='generate':
            if not isinstance(batch.get('scenes'),list) or not batch['scenes']:raise ValueError('Scene list is required for generation monitoring')
            output=Path(batch.get('output_folder','')).resolve(strict=True)
            if not batch.get('output_folder') or not output.is_dir():raise ValueError('Select an existing video output folder')
        BATCH, ASSETS = batch, paths
        now = time.time()
        RUN = dict(id=secrets.token_urlsafe(18), token=secrets.token_urlsafe(24), status='queued',
                   step='Opening Chrome profile ' + str(obj['profile_number']), created=now, updated=now,
                   profile_number=str(obj['profile_number']), profile_directory=obj['profile_directory'],
                   batch_id=batch['batch_id'], batch_number=batch['batch_number'])
        RUN.update(mode=obj.get('mode', 'prepare'), delay_seconds=max(0,min(10,float(obj.get('delay_seconds',2)))),
                   downloads={}, command=None, submission_approved=False,
                   close_profile=obj.get('close_profile') is True, cleanup_done=False)
        RUN['browser_minimized']=obj.get('browser_minimized') is True
        RUN['video_model']=str(obj.get('video_model') or 'Omni 1.1 Flash').strip() or 'Omni 1.1 Flash'
        record_run()
        return dict(RUN, connect_url='http://127.0.0.1:8765/runner/connect?token=' + RUN['token'])


def re_profile(value):
    import re
    return isinstance(value, str) and re.fullmatch(r'Default|Profile \d+', value)


EXTENSION_VERSION = json.loads((Path(__file__).resolve().parent / 'chrome_extension' / 'manifest.json').read_text(encoding='utf-8'))['version']


def claim_run(token, version=None, can_reload=False, loaded_build=None):
    global EXTENSION_VERSION
    with LOCK:
        EXTENSION_VERSION = json.loads((Path(__file__).resolve().parent / 'chrome_extension' / 'manifest.json').read_text(encoding='utf-8'))['version']
        active_run()
        if not RUN or not secrets.compare_digest(token, RUN['token']) or RUN['status'] != 'queued':
            raise ValueError('Run is no longer waiting for this Chrome profile.')
        if version != EXTENSION_VERSION or loaded_build != EXTENSION_VERSION:
            if can_reload is True and RUN['profile_directory'] != 'Default' and not RUN.get('extension_reload_attempted') and not RUN.get('command'):
                RUN.update(extension_reload_attempted=True, step=f'Updating Chrome extension to {EXTENSION_VERSION}', updated=time.time())
                record_run()
                return {'reload_extension': True}
            RUN.update(status='error',step=f'Reload the Flow Batch Runner extension in this profile to load version {EXTENSION_VERSION}.',updated=time.time())
            record_run()
            raise ValueError(RUN['step'])
        RUN.update(status='running', step='Connected to the chosen Chrome profile', updated=time.time())
        return dict(RUN, batch=BATCH)


def run_event(obj):
    with LOCK:
        if not RUN or not secrets.compare_digest(str(obj.get('token', '')), RUN['token']):
            raise ValueError('Unknown run')
        if RUN['status'] not in ('queued', 'running', 'awaiting_approval'):
            raise ValueError('This run has already stopped')
        if obj.get('status') not in ('running', 'awaiting_approval', 'ready', 'complete', 'paused', 'error'):
            raise ValueError('Invalid run status')
        RUN.update(status=obj['status'], step=str(obj.get('step', ''))[:2000], updated=time.time())
        if 'result' in obj:
            RUN['result'] = obj['result']
        record_run()
        return dict(ok=True)


def runner_command(obj, take=False):
    with LOCK:
        if not RUN or not secrets.compare_digest(str(obj.get('token','')),RUN['token']):
            raise ValueError('Unknown run')
        if take:
            command=RUN.get('command')
            RUN['command']=None
            if command=='generate':
                RUN.update(submission_approved=True,status='running',updated=time.time())
            record_run()
            return dict(command=command)
        command=obj.get('command')
        if command=='generate':
            if RUN['status']!='awaiting_approval' or RUN['submission_approved'] or RUN['command']:
                raise ValueError('This batch is not waiting for a fresh generation approval.')
        elif command=='pause':
            if RUN['status'] not in ('queued','running','awaiting_approval'):
                raise ValueError('No active queue step to pause')
        else: raise ValueError('Unknown command')
        RUN['command']=command
        record_run()
        return dict(ok=True)


def finish_cleanup(obj):
    with LOCK:
        if not RUN or not secrets.compare_digest(str(obj.get('token','')),RUN['token']) or RUN['status']!='complete':
            raise ValueError('Only a completed run may report profile cleanup')
        RUN['cleanup_done']=True
        return dict(ok=True)


def abandon_run(obj):
    """Release only this token's failed monitor; this never cancels remote Flow jobs."""
    with LOCK:
        if not RUN or not secrets.compare_digest(str(obj.get('token','')),RUN['token']):
            raise ValueError('Unknown run')
        if RUN['status']=='complete':return dict(ok=True)
        RUN.update(status='error',command=None,step=str(obj.get('reason','Desktop monitor ended'))[:2000],updated=time.time())
        record_run()
        return dict(ok=True)


def save_video(obj):
    with LOCK:
        if not RUN or obj.get('token')!=RUN['token'] or not RUN.get('submission_approved'):
            raise ValueError('Video download is not attached to an approved generation run')
        batch_number=RUN['batch_number']
        root=Path(BATCH['output_folder']).resolve(strict=True)
        if not root.is_dir():raise ValueError('Selected output folder is unavailable')
        media_id=str(obj.get('mediaId',''))
        if not re.fullmatch(r'[A-Za-z0-9_-]{8,100}',media_id):raise ValueError('Invalid video media ID')
        existing=RUN['downloads'].get(media_id)
        if existing and Path(existing['path']).is_file():return existing
    url=str(obj.get('url',''))
    parsed=urlsplit(url)
    if parsed.scheme!='https' or parsed.hostname!='flow-content.google' or parsed.username or parsed.password:
        raise ValueError('Only HTTPS Flow content video URLs may be downloaded')
    if not parsed.path.startswith('/video/'):
        raise ValueError('Flow did not expose a direct finished-video URL')
    folder=root/f'Batch_{batch_number:03d}'
    folder.mkdir(exist_ok=True)
    if not folder.resolve().is_relative_to(root):raise ValueError('Output subfolder points outside the selected folder')
    final=folder/f'clip_{media_id}.mp4'
    temporary=folder/f'.{media_id}_{secrets.token_hex(6)}.part'
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs):raise ValueError('Unexpected video download redirect')
    total=0
    try:
        with urllib.request.build_opener(NoRedirect()).open(url,timeout=90) as response, temporary.open('xb') as output:
            expected_length=int(response.headers.get('Content-Length','0'))
            first=response.read(1024*1024)
            if len(first)<12 or first[4:8]!=b'ftyp':raise ValueError('Downloaded response is not an MP4 video')
            output.write(first);total=len(first)
            while True:
                chunk=response.read(1024*1024)
                if not chunk:break
                total+=len(chunk)
                if total>250*1024*1024:raise ValueError('Video exceeds 250 MB download limit')
                output.write(chunk)
        if expected_length and total!=expected_length:raise ValueError('Video download was incomplete')
        if final.exists():final=folder/f'clip_{media_id}_{secrets.token_hex(3)}.mp4'
        temporary.rename(final)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise
    result=dict(path=str(final),bytes=total,mediaId=media_id,title=str(obj.get('title',''))[:200])
    with LOCK:
        if RUN and obj.get('token')==RUN['token']:RUN['downloads'][media_id]=result
    return result


def start_downloads(obj):
    project = str(obj.get('projectUrl', ''))
    if not re.fullmatch(r'https://flow\.google\.com/project/[A-Za-z0-9-]+', project):
        raise ValueError('Open the existing Flow project library first')
    titles = obj.get('titles')
    if not isinstance(titles, list) or not 1 <= len(titles) <= 50 or len(set(titles)) != len(titles):
        raise ValueError('Provide distinct scene names')
    if any(not isinstance(t, str) or not re.fullmatch(r'(?:scene \d{2,4}|[A-Z]+\d{2,4})', t) for t in titles):
        raise ValueError('Use exact scene names, for example scene 01')
    number = int(obj.get('batch_number', 0))
    if not 1 <= number <= 9999:
        raise ValueError('Invalid batch number')
    if BATCH and BATCH.get('output_folder'):
        output = BATCH['output_folder']
    else:
        local = Path(__file__).resolve().parent / '.runtime' / 'settings.json'
        config = local if local.exists() else Path.home() / '.flow_batch_runner_config.json'
        output = json.loads(config.read_text(encoding='utf-8'))['output_folder']
    root = Path(output).resolve(strict=True)
    if not root.is_dir():
        raise ValueError('Configured output folder is unavailable')
    token = secrets.token_urlsafe(24)
    with LOCK:
        for expired in [key for key, value in DOWNLOAD_SESSIONS.items() if value['expires'] < time.time()]:
            del DOWNLOAD_SESSIONS[expired]
        DOWNLOAD_SESSIONS[token] = dict(projectUrl=project, titles=titles, root=root,
                                       batch_number=number, saved={}, expires=time.time()+3600)
    return dict(token=token, output_folder=str(root), download_only=True)


def save_export(obj):
    with LOCK:
        session = DOWNLOAD_SESSIONS.get(str(obj.get('token', '')))
        if not session or time.time() > session['expires']:
            raise ValueError('Download session expired')
        title = obj.get('title')
        if obj.get('projectUrl') != session['projectUrl'] or title not in session['titles']:
            raise ValueError('Export does not match the selected project and scenes')
        if title in session['saved']:
            return session['saved'][title]
        data = base64.b64decode(obj.get('data', ''), validate=True)
        if not 12 <= len(data) <= 250*1024*1024 or data[4:8] != b'ftyp' or len(data) != obj.get('bytes'):
            raise ValueError('Export is not a complete MP4 video')
        folder = session['root'] / f"Batch_{session['batch_number']:03d}"
        folder.mkdir(exist_ok=True)
        if not folder.resolve().is_relative_to(session['root']):
            raise ValueError('Output subfolder points outside selected folder')
        path = folder / (title.replace(' ', '_') + '.mp4')
        if path.exists():
            if path.stat().st_size == len(data) and hashlib.sha256(path.read_bytes()).digest() == hashlib.sha256(data).digest():
                result = dict(path=str(path), bytes=len(data), title=title, reused=True)
                session['saved'][title] = result
                return result
            path = folder / (title.replace(' ', '_') + '_' + secrets.token_hex(3) + '.mp4')
        temporary = folder / ('.' + secrets.token_hex(12) + '.part')
        try:
            with temporary.open('xb') as target:
                target.write(data)
            temporary.rename(path)
        finally:
            temporary.unlink(missing_ok=True)
        result = dict(path=str(path), bytes=len(data), title=title)
        session['saved'][title] = result
        return result


def prepare_batch(obj):
    if not isinstance(obj, dict) or not isinstance(obj.get('prompt'), str) or not obj['prompt'].strip():
        raise ValueError('A nonempty prompt is required')
    images = obj.get('images')
    if not isinstance(images, list) or not images or len(images) > 50:
        raise ValueError('Stage between 1 and 50 matched images')
    paths, records, names = [], [], set()
    total = 0
    root = Path(obj['image_folder']).resolve(strict=True) if obj.get('image_folder') else None
    for raw in images:
        if not isinstance(raw, str) or not Path(raw).is_absolute():
            raise ValueError('Image paths must be absolute')
        path = Path(raw).resolve(strict=True)
        if path in paths:
            continue
        if root and not path.is_relative_to(root):
            raise ValueError('Matched image is outside the selected folder')
        if not path.is_file() or path.suffix.lower() not in IMAGE_EXTS:
            raise ValueError('Unsupported image: ' + path.name)
        if path.name.casefold() in names:
            raise ValueError('Duplicate image filename: ' + path.name)
        size = path.stat().st_size
        if size <= 0 or size > MAX_IMAGE_BYTES:
            raise ValueError('Image must be between 1 byte and 25 MB: ' + path.name)
        total += size
        if total > MAX_BATCH_BYTES:
            raise ValueError('Batch image data exceeds 150 MB')
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        paths.append(path)
        names.add(path.name.casefold())
        records.append(dict(index=len(records), name=path.name, size=size,
                            mime=mimetypes.guess_type(path.name)[0] or 'application/octet-stream', sha256=digest))
    result = dict(obj, images=[str(p) for p in paths], batch_id=secrets.token_urlsafe(24), assets=records)
    return result, paths


def read_asset(batch_id, index):
    with LOCK:
        if not BATCH or batch_id != BATCH['batch_id']:
            raise LookupError('Batch changed. Stage and check the selected batch again.')
        if index < 0 or index >= len(ASSETS):
            raise LookupError('Unknown staged asset')
        record = dict(BATCH['assets'][index])
        path = ASSETS[index]
        if path.stat().st_size != record['size']:
            raise ValueError('Image changed since staging: ' + path.name)
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != record['sha256']:
            raise ValueError('Image changed since staging: ' + path.name)
        return dict(record, data=base64.b64encode(data).decode('ascii'))


class H(BaseHTTPRequestHandler):
    def _allowed(self):
        origin = self.headers.get('Origin', '')
        return not origin or origin.startswith('chrome-extension://')

    def _send(self, code, obj):
        data = json.dumps(obj).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json')
        origin = self.headers.get('Origin', '')
        if origin.startswith('chrome-extension://'):
            self.send_header('Access-Control-Allow-Origin', origin)
            self.send_header('Vary', 'Origin')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if not self._allowed():
            return self._send(403, {'error': 'Only the desktop app and Chrome extension may use this bridge'})
        parts = urlsplit(self.path).path.strip('/').split('/')
        if parts == ['runner', 'connect']:
            data = b'<!doctype html><meta charset="utf-8"><title>Flow Batch Runner</title><h1>Connecting Flow Batch Runner</h1><p>The installed extension will prepare one batch, then stop before generation.</p><p>If this page stays open, reload Flow Batch Runner in chrome://extensions in this profile, then run again from the desktop app.</p>'
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(data)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(data)
            return
        if parts == ['runner', 'status']:
            with LOCK:
                active_run()
                requested = parse_qs(urlsplit(self.path).query).get('id', [''])[0]
                if not RUN or RUN['id'] != requested:
                    return self._send(404, {'error': 'Unknown run'})
                return self._send(200, {key: value for key, value in RUN.items() if key != 'token'})
        if parts == ['status']:
            return self._send(200, {'connected': True, 'phase': '3', 'image_upload': True, 'desktop_run': True,'generation_queue':True,'automated_queue':True,'clip_titles':True,'browser_minimized':True,'extension_version':EXTENSION_VERSION,'partial_recovery':True,'custom_video_model':True})
        if parts == ['batch']:
            with LOCK:
                return self._send(200, BATCH or {})
        if len(parts) == 3 and parts[0] == 'asset':
            try:
                return self._send(200, read_asset(parts[1], int(parts[2])))
            except LookupError as e:
                return self._send(404, {'error': str(e)})
            except (ValueError, OSError) as e:
                return self._send(409, {'error': str(e)})
        return self._send(404, {'error': 'not found'})

    def do_POST(self):
        global BATCH, ASSETS
        if not self._allowed():
            return self._send(403, {'error': 'Untrusted origin'})
        if self.path not in ('/prepare', '/runner/start', '/runner/claim', '/runner/event','/runner/command','/runner/take-command','/runner/download','/runner/cleanup','/downloads/start','/downloads/save'):
            return self._send(404, {'error': 'not found'})
        try:
            size = int(self.headers.get('Content-Length', '0'))
            limit = 350*1024*1024 if self.path == '/downloads/save' else 1500000
            if size <= 0 or size > limit:
                return self._send(413, {'error': 'Invalid request size'})
            request = json.loads(self.rfile.read(size))
            if self.path == '/runner/cleanup':
                return self._send(200, finish_cleanup(request))
            if self.path == '/runner/abandon':
                return self._send(200, abandon_run(request))
            if self.path == '/downloads/start':
                return self._send(200, start_downloads(request))
            if self.path == '/downloads/save':
                return self._send(200, save_export(request))
            if self.path == '/runner/start':
                return self._send(200, start_run(request))
            if self.path == '/runner/claim':
                return self._send(200, claim_run(str(request.get('token', '')),request.get('version'),request.get('can_reload'),request.get('loaded_build')))
            if self.path == '/runner/event':
                return self._send(200, run_event(request))
            if self.path in ('/runner/command','/runner/take-command'):
                return self._send(200, runner_command(request,take=self.path.endswith('take-command')))
            if self.path == '/runner/download':
                return self._send(200, save_video(request))
            with LOCK:
                if active_run():
                    return self._send(409, {'error': 'Cannot replace the staged batch while a Run is in progress.'})
                obj, paths = prepare_batch(request)
                BATCH, ASSETS = obj, paths
            return self._send(200, {'ok': True, 'batch_id': obj['batch_id'], 'images': len(paths)})
        except (ValueError, TypeError, KeyError, OSError) as e:
            return self._send(400, {'error': str(e)})

    def log_message(self, *args):
        pass


class BridgeServer(ThreadingHTTPServer):
    allow_reuse_address = False

    def server_bind(self):
        if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


if __name__ == '__main__':
    server = BridgeServer(('127.0.0.1', 8765), H)
    print('Flow Batch Runner bridge on http://127.0.0.1:8765 - image upload enabled', flush=True)
    server.serve_forever()
