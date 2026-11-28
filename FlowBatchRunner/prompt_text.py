"""Plain-text batches and stable, content-addressed sources for saved progress."""
import hashlib
import re
from pathlib import Path


def parse_text(text):
    text=text.replace('\r\n','\n').replace('\r','\n').strip()
    if not text:return []
    if re.search(r'<(?:!doctype|html|section|pre)\b',text,re.I):
        raise ValueError('Paste the visible prompt text, or use Import file for HTML exports.')
    headings=list(re.finditer(r'^(?:FLOW AGENT INSTRUCTIONS\s*[-—–:]\s*)?BATCH\s+(\d+)\b[^\n]*',text,re.I|re.M))
    boundaries=[]
    for heading in headings:
        if not boundaries or heading.group(1)!=boundaries[-1].group(1):boundaries.append(heading)
    chunks=[(m.group(0),text[(0 if i==0 else m.start()):boundaries[i+1].start() if i+1<len(boundaries) else len(text)].strip()) for i,m in enumerate(boundaries)] if boundaries else [('Batch 1',text)]
    batches=[];seen=set()
    for title,body in chunks:
        clips=list(re.finditer(r'^(?:\[((?:[A-Z]+\d+|scene[^\S\n]+\d+))\][^\n]*|(scene[^\S\n]+\d+)[^\S\n]*(?:\[REF\s*:[^\n]*|:[^\n]*|[-—–][^\S\n]*\d+(?:\.\d+)?[^\S\n]*(?:seconds?|secs?|s)\b[^\n]*|$))',body,re.I|re.M))
        if not clips:raise ValueError(f'{title}: no scene headings found. Use [N01], [scene 01] or scene 01 [REF: ...] at the start of a line.')
        ids=[re.sub(r'\s+',' ',m.group(1) or m.group(2)).strip() for m in clips]
        for identifier in ids:
            if not re.fullmatch(r'(?:scene \d{2,4}|[A-Z]+\d{2,4})',identifier):
                raise ValueError(f'Unsupported clip name {identifier}. Use scene 01 (lowercase) or an ID such as N01, with two to four digits.')
            key=identifier.lower()
            if key in seen:raise ValueError(f'Duplicate clip {identifier}. Remove repeated prompts before running.')
            seen.add(key)
        batches.append(dict(title=title,info=body[:clips[0].start()].strip(),clip_ids=ids,
            scenes=[body[m.start():clips[i+1].start() if i+1<len(clips) else len(body)].strip() for i,m in enumerate(clips)],original_prompt=body))
    return batches


def save_text_source(text,folder):
    normalized=text.replace('\r\n','\n').replace('\r','\n').strip()
    if not parse_text(normalized):
        raise ValueError('Paste at least one complete batch before checking prompts.')
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    path=folder/(hashlib.sha256(normalized.encode('utf-8')).hexdigest()+'.txt')
    if not path.exists():path.write_text(normalized,encoding='utf-8')
    return path
