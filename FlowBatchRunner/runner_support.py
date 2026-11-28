"""Profile discovery and original batch payloads; no browser/authentication data is changed."""
import json
import os
from pathlib import Path
import re


def chrome_profiles(user_data=None):
    root = Path(user_data) if user_data else Path.home() / 'AppData/Local/Google/Chrome/User Data'
    state = json.loads((root / 'Local State').read_text(encoding='utf-8'))
    return [dict(directory=directory, name=info.get('name', directory))
            for directory, info in state.get('profile', {}).get('info_cache', {}).items()
            if re.fullmatch(r'Default|Profile \d+', directory)]


def choose_profile(profiles, number):
    if not str(number).isdigit():
        raise ValueError('Choose a numeric Chrome profile, such as 1.')
    pattern = re.compile(r'(?<!\d)' + re.escape(str(int(number))) + r'(?!\d)')
    matches = [p for p in profiles if pattern.search(p['name'])]
    if len(matches) != 1:
        raise ValueError(f'Profile {number}: found {len(matches)} Chrome profiles with that display number. '
                         'Give the intended Chrome profile a unique numbered name.')
    return matches[0]


def extension_id(profile, user_data=None):
    """Read only installation metadata; the live handshake still verifies readiness."""
    root = Path(user_data) if user_data else Path.home() / 'AppData/Local/Google/Chrome/User Data'
    for filename in ('Secure Preferences', 'Preferences'):
        try:
            settings = json.loads((root / profile['directory'] / filename).read_text(encoding='utf-8'))
            expected=(Path(__file__).resolve().parent.parent/'chrome_extension').resolve()
            for identifier,entry in settings.get('extensions', {}).get('settings', {}).items():
                path=entry.get('path','')
                if path and Path(path).is_absolute() and Path(path).resolve()==expected and not entry.get('disable_reasons'):
                    return identifier
        except (OSError, ValueError):
            continue
    return None


def extension_installed(profile, user_data=None):
    return extension_id(profile,user_data) is not None


def chrome_executable():
    import winreg
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(hive, r'Software\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe',
                                    0, winreg.KEY_READ | view) as key:
                    candidate = Path(winreg.QueryValue(key, None).strip('"'))
                    if candidate.is_file():
                        return candidate
            except OSError:
                pass
    for root in (os.environ.get('PROGRAMFILES', ''), os.environ.get('PROGRAMFILES(X86)', ''),
                 str(Path.home() / 'AppData/Local')):
        candidate = Path(root) / 'Google/Chrome/Application/chrome.exe'
        if candidate.is_file():
            return candidate
    raise FileNotFoundError('Google Chrome executable was not found. Install Chrome in its normal location.')


def batch_scene_names(batch):
    if batch.get('clip_ids'):
        return list(batch['clip_ids'])
    result=[]
    for scene in batch.get('scenes',[]):
        match=re.search(r'\bscene\s*0*(\d+)\b',scene,re.I)
        if match:result.append(f'scene {int(match.group(1)):02d}')
    return result


def batch_assets(batch, files, scene_number, required_ref_ids, find_matches):
    rows = []
    attachment_header=r'^ATTACH\s*(?:IN ORDER|\(in this order\))\s*:'
    explicit_mode=any(re.search(attachment_header,s,re.I|re.M) for s in batch.get('scenes',[]))
    for index, scene in enumerate(batch.get('scenes', [])):
        number = scene_number(scene)
        explicit=[]
        for line in re.findall(attachment_header+r'[^\S\n]*(.+)$',scene,re.I|re.M):
            explicit.extend(re.findall(r'\b(?:STILL[\s_-]+(?:[A-Z]+[\s_-]*)?\d+[A-Z]?|scene[\s_-]+\d+)(?=$|[\s·,;(])',line,re.I))
        if explicit:
            label=batch_scene_names(batch)[index]
            for asset in dict.fromkeys(explicit):
                scene_asset=re.fullmatch(r'scene[\s_-]+(\d+)',asset,re.I)
                if scene_asset:
                    rows.append((f'{label} / {asset}',find_matches(files,scene_asset.group(1),is_scene=True)))
                    continue
                tokens=re.fullmatch(r'STILL[\s_-]+([A-Z]*?)[\s_-]*0*(\d+)([A-Z]?)',asset,re.I)
                prefix, digits, suffix=tokens.groups()
                pattern=(r'^STILL[\s_-]*'+re.escape(prefix)+r'[\s_-]*0*'+str(int(digits))+
                         re.escape(suffix)+r'(?=$|[\s_.-])')
                matches=sorted([p for p in files if re.search(pattern,p.stem,re.I)],key=lambda p:p.name.lower())
                rows.append((f'{label} / {asset.upper()}',matches))
            continue
        if explicit_mode:
            rows.append((f'Clip {number}: explicit still attachment list missing or unreadable',[]))
            continue
        if number is None:
            rows.append(('Scene number not detected', []))
        elif not any(key == f'scene {number:02d}' for key, _ in rows):
            label = batch.get('clip_ids', [])[index] if batch.get('clip_ids') else f'scene {number:02d}'
            rows.append((label, find_matches(files, str(number), is_scene=True)))
    rows.extend((ref, find_matches(files, ref)) for ref in required_ref_ids(batch))
    return rows


def original_payload(batch, index, rows, image_folder, output_folder):
    invalid = [(name, len(matches)) for name, matches in rows if len(matches) != 1]
    if invalid:
        raise ValueError('\n'.join(f'{name}: {count} matches' for name, count in invalid))
    return dict(batch_number=index + 1, project_name=f'Batch {index + 1:02d}', title=batch['title'],
                prompt=batch.get('original_prompt') or (batch.get('info', '').strip() + '\n\n' + '\n\n'.join(s.strip() for s in batch['scenes'])),
                images=list(dict.fromkeys(str(matches[0].resolve()) for _, matches in rows)),
                image_manifest=[dict(required=name,filename=matches[0].name) for name,matches in rows],
                image_folder=str(Path(image_folder).resolve()), output_folder=str(Path(output_folder).resolve()),
                scenes=batch_scene_names(batch))
