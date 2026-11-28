import json
import urllib.request
import urllib.error
import re
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
from pathlib import Path
from html.parser import HTMLParser
try:
    from runner_support import chrome_profiles, choose_profile, chrome_executable, batch_assets, original_payload, extension_installed, extension_id, batch_scene_names
    from queue_plan import QueueCursor
    from run_history import History, parse_numbers, select_next, ProfilesExhausted, local_day, existing_downloads
except ModuleNotFoundError:
    from FlowBatchRunner.runner_support import chrome_profiles, choose_profile, chrome_executable, batch_assets, original_payload, extension_installed, extension_id, batch_scene_names
    from FlowBatchRunner.queue_plan import QueueCursor
    from FlowBatchRunner.run_history import History, parse_numbers, select_next, ProfilesExhausted, local_day, existing_downloads

APP_NAME = "Flow Batch Runner 1.3"
CONFIG_FILE = Path.home() / ".flow_batch_runner_config.json"
LOCAL_CONFIG_FILE = Path(__file__).resolve().parent.parent / ".runtime" / "settings.json"
try:
    from prompt_text import parse_text, save_text_source
except ModuleNotFoundError:
    from FlowBatchRunner.prompt_text import parse_text, save_text_source

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}

# Modern Minimalistic Dark & Orange Theme Constants
BG_DARK = "#0f0f12"        # Deepest dark background
BG_PANEL = "#16161c"       # Primary surface background
BG_CARD = "#1e1e26"        # Elevated card container
BG_INPUT = "#111115"       # Inputs, editors, listbox, tables
BORDER_COLOR = "#2a2a36"   # Subtle clean borders
BORDER_FOCUS = "#ff781f"   # Vibrant orange focus border
ORANGE = "#ff781f"         # Primary vibrant orange accent
ORANGE_HOVER = "#ff9245"   # Lighter orange on hover
ORANGE_ACTIVE = "#ea6209"  # Deep orange on press
ORANGE_DIM = "#2e1a0e"     # Dark orange for badges, tabs, selections
TEXT_WHITE = "#f4f4f7"     # Crisp main text
TEXT_MUTED = "#9ca3af"     # Readable secondary text
TEXT_HINT = "#6b7280"      # Dim guidance text
COLOR_OK = "#22c55e"       # Emerald green
COLOR_ERR = "#ef4444"      # Coral red
COLOR_WARN = "#f59e0b"     # Amber yellow

def norm_spaces(s):
    return re.sub(r"\s+", " ", (s or "").strip())

class BatchHTMLParser(HTMLParser):
    """Small stdlib HTML parser that extracts batch headings and scene prompt blocks."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.batches = []
        self.current_batch = None
        self.batch_depth = None
        self.current_scene = None
        self.capture = None
        self.buf = []
        self.classes = []
        self.tag_stack = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        cls = attrs.get("class", "")
        self.tag_stack.append((tag, cls))
        classes = cls.split()
        if (tag == "section" and "batch" in classes) or (tag == 'div' and 'card' in classes):
            self.current_batch = {"title": "", "info": "", "scenes": []}
            self.batch_depth = len(self.tag_stack)
            self.batches.append(self.current_batch)
        if self.current_batch is not None:
            if tag == "h2":
                self.capture, self.buf = "title", []
            elif tag == "pre":
                if 'batch-text' in classes or re.fullmatch(r'batch-\d+',attrs.get('id','')):
                    self.capture, self.buf = 'batch_text', []
                    return
                # First pre inside batch-info is instructions; scene pre blocks are inside .scene.
                in_scene = any("scene" in c.split() for _, c in self.tag_stack[:-1])
                in_info = any("batch-info" in c.split() for _, c in self.tag_stack[:-1])
                if in_scene:
                    self.capture, self.buf = "scene", []
                    self.current_scene = {}
                elif in_info:
                    self.capture, self.buf = "info", []

    def handle_data(self, data):
        if self.capture:
            self.buf.append(data)

    def handle_endtag(self, tag):
        if self.capture and tag == ("h2" if self.capture == "title" else "pre"):
            value = "".join(self.buf).strip()
            if self.capture == "title" and self.current_batch is not None:
                self.current_batch["title"] = value
            elif self.capture == "info" and self.current_batch is not None:
                self.current_batch["info"] = value
            elif self.capture == "scene" and self.current_batch is not None:
                self.current_batch["scenes"].append(value)
            elif self.capture == 'batch_text' and self.current_batch is not None:
                blocks = list(re.finditer(r'^\[([A-Z]+\d+)\][^\n]*', value, re.M))
                if not blocks:
                    blocks=list(re.finditer(r'^(scene\s+\d+)\s*\[REF\s*:[^\n]*',value,re.I|re.M))
                if blocks:
                    self.current_batch['info'] = value[:blocks[0].start()].strip()
                    self.current_batch['scenes'] = [value[m.start():blocks[i+1].start() if i+1 < len(blocks) else len(value)].strip()
                                                    for i, m in enumerate(blocks)]
                    self.current_batch['clip_ids'] = [re.sub(r'\s+',' ',m.group(1)) for m in blocks]
                    self.current_batch['original_prompt'] = value
            self.capture, self.buf = None, []
        closes_batch = self.batch_depth == len(self.tag_stack) and self.tag_stack and self.tag_stack[-1][0] == tag
        if self.tag_stack:
            # HTML is well-formed in the supplied export; pop through matching tag.
            for i in range(len(self.tag_stack) - 1, -1, -1):
                if self.tag_stack[i][0] == tag:
                    self.tag_stack = self.tag_stack[:i]
                    break
        if closes_batch:
            self.current_batch = None
            self.batch_depth = None

def parse_html(path):
    parser = BatchHTMLParser()
    parser.feed(Path(path).read_text(encoding="utf-8", errors="replace"))
    # Keep only sections that actually contain scene prompt blocks.
    batches = [b for b in parser.batches if b["scenes"]]
    if not batches:
        # Fallback parser for common exported structure using regex if HTML nesting differs.
        raw = Path(path).read_text(encoding="utf-8", errors="replace")
        headings = re.findall(r'<h2[^>]*>(.*?)</h2>', raw, re.I | re.S)
        scene_blocks = re.findall(r'<div class="scene".*?<pre>(.*?)</pre>', raw, re.I | re.S)
        if scene_blocks:
            # Don't invent batch grouping; group sequential scenes into fours.
            from html import unescape
            scenes = [unescape(re.sub(r"<[^>]+>", "", x)).strip() for x in scene_blocks]
            batches = []
            for i in range(0, len(scenes), 4):
                batches.append({"title": f"Batch {i//4+1} — scenes {i+1} to {min(i+4,len(scenes))}",
                                "info": "", "scenes": scenes[i:i+4]})
    return batches

def scene_number(text):
    clip = re.match(r'\s*\[[A-Z]+(\d+)\]', text, re.I)
    if clip:
        return int(clip.group(1))
    m = re.search(r'\bscene\s*0*(\d+)\b', text, re.I)
    return int(m.group(1)) if m else None

def scene_ref_ids(text):
    ids = []
    for line in re.findall(r'^ATTACH\s*(?:IN ORDER|\(in this order\))\s*:[^\S\n]*(.+)$', text, re.I | re.M):
        for part in re.split(r'[·,;]',line):
            ref = re.match(r'\s*([A-Z]+-?\d+[A-Z]?)\b', part, re.I)
            if ref and not ref.group(1).upper().startswith('STILL'):
                ids.append(ref.group(1))
    # Primary REF tag, e.g. [REF: L12] or [REF: none]
    m = re.search(r'\[\s*REF\s*:\s*([^\]]+)\]', text, re.I)
    if m:
        val = m.group(1).strip()
        if val.lower() not in {"none", "no reference", "n/a"}:
            ids.extend(re.findall(r'\b[A-Z][A-Z0-9]*-?\d+[A-Z]?\b', val, re.I))
    # Scene description lines can include references after a plus sign.
    for m in re.finditer(r'\+\s*([A-Z][A-Z0-9]*-?\d+[A-Z]?)\b', text, re.I):
        ids.append(m.group(1))
    return list(dict.fromkeys(x.upper() for x in ids))

def required_ref_ids(batch):
    text = batch.get("info", "") + "\n" + "\n".join(batch.get("scenes", []))
    ids = []
    # References list lines typically look like "- R4 - The Real Anastasia..."
    for m in re.finditer(r'^\s*[-•]\s*([A-Z][A-Z0-9]*-?\d+[A-Z]?)\s*[-–:]', text, re.I | re.M):
        ids.append(m.group(1).upper())
    # Also include explicit scene-level REF tags.
    for s in batch.get("scenes", []):
        ids.extend(scene_ref_ids(s))
    return list(dict.fromkeys(ids))

def starts_with_id(filename_stem, asset_id):
    # ID must be followed by a separator/end, so scene 01 never matches scene 010.
    pattern = r"^" + re.escape(asset_id).replace(r"\ ", r"[\s_-]*") + r"(?=$|[\s_.-])"
    return re.search(pattern, filename_stem, re.I) is not None

def find_matches(files, asset_id, is_scene=False):
    if is_scene:
        n = int(asset_id)
        # Keep scene/still roles explicit so a reference M01 cannot become scene 1.
        pattern = rf"^(?:scene|still)[\s_-]*(?:[a-z]+[\s_-]*)?0*{n}(?=$|[\s_.-])"
    else:
        identifier = re.fullmatch(r'([A-Z]+)[\s_-]*0*(\d+)([A-Z]?)', asset_id, re.I)
        if not identifier:
            return sorted([p for p in files if starts_with_id(p.stem, asset_id)],
                          key=lambda p: p.name.lower())
        prefix, number, suffix = identifier.groups()
        pattern = (r'^' + re.escape(prefix) + r'[\s_-]*0*' + str(int(number))
                   + re.escape(suffix) + r'(?=$|[\s_.-])')
    return sorted([p for p in files if re.search(pattern, p.stem, re.I)],
                  key=lambda p: p.name.lower())

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_NAME)
        self.geometry("1180x840")
        self.minsize(720, 520)
        self.config_data = self.load_config()
        self.source_mode = self.config_data.get('source_mode', 'file' if self.config_data.get('html_path') else 'paste')
        self.prompt_draft = self.config_data.get('prompt_text', '')
        self.draft_timer = None
        self.html_path = tk.StringVar(value=self.config_data.get("html_path", ""))
        self.image_folder = tk.StringVar(value=self.config_data.get("image_folder", ""))
        self.output_folder = tk.StringVar(value=self.config_data.get("output_folder", ""))
        self.profile_number = tk.StringVar(value=str(self.config_data.get("profile_number", "1")))
        self.run_busy = False
        self.run_mode = tk.StringVar(value=self.config_data.get('run_mode', 'Automated queue'))
        self.step_delay = tk.StringVar(value=str(self.config_data.get('step_delay','2')))
        self.batch_limit = tk.StringVar(value=str(self.config_data.get('batch_limit', '0')))
        self.start_batch = tk.StringVar(value=str(self.config_data.get('start_batch','1')))
        self.run_label = tk.StringVar(value='Run (prepare only)')
        self.queue_cursor = None
        self.current_run = None
        self.run_events = queue.Queue()
        self.batches = []
        self.files = []
        self.report_rows = []
        self.history = None
        self.skip_batches = tk.StringVar(value=self.config_data.get('skip_batches', ''))
        self.skip_profiles = tk.StringVar(value=self.config_data.get('skip_profiles', ''))
        self.close_profiles = tk.BooleanVar(value=self.config_data.get('close_profiles', True))
        self.browser_minimized = tk.BooleanVar(value=False)
        self.video_model = tk.StringVar(value=self.config_data.get('video_model', 'Omni 1.1 Flash'))
        self.continue_errors = tk.BooleanVar(value=self.config_data.get('continue_errors', True))
        self.skip_done = tk.BooleanVar(value=self.config_data.get('skip_done',True))
        self.reuse_profiles = tk.BooleanVar(value=False)
        self.stop_requested = threading.Event()
        self.stop_after_batch = threading.Event()
        self.cancel_current_batch = False
        self.session_lock = None
        self.build_ui()
        self.bind('<Control-r>', lambda _event: self.run_batch_one())
        self.bind('<Control-Shift-R>', lambda _event: self.start_generation_queue())
        self.run_mode.trace_add('write',lambda *_:self.update_run_label())
        self.update_run_label()
        self.bind('<Control-Shift-C>', lambda _event: self.scan())
        self.after(200, self.consume_run_events)
        self.protocol('WM_DELETE_WINDOW', self.close_app)
        self.after(50,lambda:self.state('zoomed'))
        if all(self.config_data.get(key) for key in ('html_path','image_folder','output_folder')):
            self.after(100,lambda:self.scan(restore=True))

    def load_config(self):
        for path in (LOCAL_CONFIG_FILE, CONFIG_FILE):
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
        return {}

    def save_config(self):
        data = {"source_mode":self.source_mode,"prompt_text":self.prompt_input.get('1.0','end-1c'),"html_path": self.html_path.get(),
                "image_folder": self.image_folder.get(),
                "output_folder": self.output_folder.get(), "profile_number": self.profile_number.get(),
                "run_mode":self.run_mode.get(), "batch_limit":self.batch_limit.get(),
                "skip_batches":self.skip_batches.get(), "skip_profiles":self.skip_profiles.get(),
                "close_profiles":self.close_profiles.get(),"browser_minimized":self.browser_minimized.get(),"start_batch":self.start_batch.get(),
                "video_model":self.video_model.get().strip(),
                "step_delay":self.step_delay.get(),"skip_done":self.skip_done.get(),"continue_errors":self.continue_errors.get()}
        try:
            CONFIG_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except PermissionError:
            LOCAL_CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
            LOCAL_CONFIG_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")
        else:
            if LOCAL_CONFIG_FILE.exists():
                LOCAL_CONFIG_FILE.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def build_ui(self):
        style=ttk.Style(self)
        style.theme_use('clam')

        # Global Defaults
        style.configure('.',font=('Segoe UI',10),background=BG_PANEL,foreground=TEXT_WHITE)
        style.configure('TFrame',background=BG_PANEL)
        style.configure('Dark.TFrame',background=BG_DARK)
        style.configure('Card.TFrame',background=BG_CARD)
        style.configure('TLabel',background=BG_PANEL,foreground=TEXT_WHITE)
        style.configure('Muted.TLabel',background=BG_PANEL,foreground=TEXT_MUTED)
        style.configure('Orange.TLabel',background=BG_PANEL,foreground=ORANGE,font=('Segoe UI',10,'bold'))

        # Buttons
        style.configure('TButton',font=('Segoe UI',10),background='#22222a',foreground=TEXT_WHITE,
                        borderwidth=1,bordercolor=BORDER_COLOR,padding=(12,6))
        style.map('TButton',
                  background=[('pressed','#16161c'),('active','#2d2d38')],
                  foreground=[('disabled','#555562'),('active','#ffffff')],
                  bordercolor=[('active',ORANGE)])

        style.configure('Header.TButton',font=('Segoe UI',9),background='#1c1c24',foreground=TEXT_WHITE,
                        borderwidth=1,bordercolor=BORDER_COLOR,padding=(10,5))
        style.map('Header.TButton',
                  background=[('pressed','#141419'),('active','#282834')],
                  foreground=[('active',ORANGE)],
                  bordercolor=[('active',ORANGE)])

        style.configure('Accent.TButton',font=('Segoe UI',10,'bold'),background=ORANGE,foreground='#ffffff',
                        borderwidth=0,padding=(14,7))
        style.map('Accent.TButton',
                  background=[('pressed',ORANGE_ACTIVE),('active',ORANGE_HOVER),('disabled','#3d2518')],
                  foreground=[('disabled','#885544')])

        style.configure('OrangeOutline.TButton',font=('Segoe UI',10),background='#1c1611',foreground=ORANGE,
                        borderwidth=1,bordercolor=ORANGE,padding=(12,6))
        style.map('OrangeOutline.TButton',
                  background=[('active','#2c1e14'),('pressed','#150f0b')])

        style.configure('Stop.TButton',font=('Segoe UI',10),background='#261517',foreground='#f87171',
                        borderwidth=1,bordercolor='#4a2024',padding=(12,6))
        style.map('Stop.TButton',
                  background=[('active','#381c20'),('pressed','#1a0d0f')],
                  bordercolor=[('active',COLOR_ERR)])

        style.configure('Pause.TButton',font=('Segoe UI',10),background='#261e12',foreground='#fbbf24',
                        borderwidth=1,bordercolor='#4a3618',padding=(12,6))
        style.map('Pause.TButton',
                  background=[('active','#382b17'),('pressed','#1a140b')],
                  bordercolor=[('active',COLOR_WARN)])

        style.configure('Approve.TButton',font=('Segoe UI',10,'bold'),background='#14261b',foreground='#4ade80',
                        borderwidth=1,bordercolor='#1e422c',padding=(12,6))
        style.map('Approve.TButton',
                  background=[('active','#1e3d29'),('pressed','#0e1c13')],
                  bordercolor=[('active',COLOR_OK)])

        # Notebook & Tabs
        style.configure('TNotebook',background=BG_DARK,borderwidth=0,tabmargins=[0,0,0,0])
        style.configure('TNotebook.Tab',font=('Segoe UI',10,'bold'),padding=(18,9),
                        background='#141419',foreground=TEXT_MUTED,borderwidth=1,bordercolor=BORDER_COLOR)
        style.map('TNotebook.Tab',
                  background=[('selected',BG_PANEL),('active','#202028')],
                  foreground=[('selected',ORANGE),('active','#ffffff')],
                  bordercolor=[('selected',ORANGE)])

        # Treeview (Matches, Profiles, History)
        style.configure('Treeview',font=('Segoe UI',9),background=BG_INPUT,foreground=TEXT_WHITE,
                        fieldbackground=BG_INPUT,rowheight=28,borderwidth=1,bordercolor=BORDER_COLOR)
        style.map('Treeview',
                  background=[('selected',ORANGE_DIM)],
                  foreground=[('selected','#ffffff')])
        style.configure('Treeview.Heading',font=('Segoe UI',9,'bold'),background='#1d1d26',foreground=ORANGE,
                        borderwidth=1,bordercolor=BORDER_COLOR,padding=(8,5))
        style.map('Treeview.Heading',
                  background=[('active','#262632')])

        # Inputs
        style.configure('TEntry',font=('Segoe UI',10),fieldbackground=BG_INPUT,foreground=TEXT_WHITE,
                        insertcolor=ORANGE,borderwidth=1,bordercolor=BORDER_COLOR,padding=5)
        style.map('TEntry',bordercolor=[('focus',ORANGE)])

        style.configure('TSpinbox',font=('Segoe UI',10),fieldbackground=BG_INPUT,background='#1d1d26',
                        foreground=TEXT_WHITE,insertcolor=ORANGE,borderwidth=1,bordercolor=BORDER_COLOR,padding=4)
        style.map('TSpinbox',bordercolor=[('focus',ORANGE)])

        style.configure('TCombobox',font=('Segoe UI',10),fieldbackground=BG_INPUT,background='#1d1d26',
                        foreground=TEXT_WHITE,borderwidth=1,bordercolor=BORDER_COLOR,padding=4)
        style.map('TCombobox',
                  fieldbackground=[('readonly',BG_INPUT)],
                  selectbackground=[('readonly',BG_INPUT)],
                  selectforeground=[('readonly',TEXT_WHITE)],
                  bordercolor=[('focus',ORANGE)])

        # Checkbutton
        style.configure('TCheckbutton',font=('Segoe UI',10),background=BG_PANEL,foreground=TEXT_WHITE,
                        indicatorbackground=BG_INPUT,indicatorforeground=ORANGE)
        style.map('TCheckbutton',
                  background=[('active',BG_PANEL)],
                  foreground=[('active','#ffffff')],
                  indicatorbackground=[('pressed',ORANGE_ACTIVE),('selected',ORANGE)])

        # LabelFrame
        style.configure('TLabelframe',background=BG_PANEL,bordercolor=BORDER_COLOR,borderwidth=1)
        style.configure('TLabelframe.Label',font=('Segoe UI',10,'bold'),background=BG_PANEL,foreground=ORANGE)

        # Separator & Scrollbar
        style.configure('TSeparator',background=BORDER_COLOR)
        style.configure('Vertical.TScrollbar',background='#24242e',troughcolor=BG_DARK,borderwidth=0,arrowsize=10)
        style.map('Vertical.TScrollbar',
                  background=[('active',ORANGE),('pressed',ORANGE_ACTIVE)])

        self.configure(background=BG_DARK)
        root=ttk.Frame(self,padding=(18,14,18,16))
        root.pack(fill='both',expand=True)

        # Modern Header / App Bar
        header=ttk.Frame(root)
        header.pack(fill='x',pady=(0,14))

        brand=ttk.Frame(header)
        brand.pack(side='left',anchor='center')
        ttk.Label(brand,text='⚡ FLOW BATCH RUNNER',font=('Segoe UI',15,'bold'),foreground='#ffffff').pack(side='left')
        ttk.Label(brand,text='v1.3',font=('Segoe UI',9,'bold'),background=ORANGE_DIM,foreground=ORANGE,padding=(6,2)).pack(side='left',padx=10)

        self.status_chip=ttk.Label(brand,text='● IDLE',font=('Segoe UI',9,'bold'),background='#1e1e24',foreground='#9ca3af',padding=(8,3))
        self.status_chip.pack(side='left',padx=4)

        quick_bar=ttk.Frame(header)
        quick_bar.pack(side='right',anchor='center')
        ttk.Button(quick_bar,text='📋 History & recovery',style='Header.TButton',command=self.show_history).pack(side='left',padx=4)
        ttk.Button(quick_bar,text='👤 Chrome profiles',style='Header.TButton',command=self.show_profiles).pack(side='left',padx=4)
        ttk.Button(quick_bar,text='🎬 CapCut export',style='Header.TButton',command=self.collect_for_editing).pack(side='left',padx=4)
        ttk.Button(quick_bar,text='🔄 Restart batch',style='Header.TButton',command=self.restart_selected_batch).pack(side='left',padx=4)

        self.status=tk.StringVar(value='Paste prompts, choose folders, then check your batches.')
        self.progress_summary=tk.StringVar(value='Your progress is saved automatically.')

        footer=ttk.Frame(root)
        footer.pack(side='bottom',fill='x')

        self.notebook=ttk.Notebook(root)
        self.notebook.pack(fill='both',expand=True)

        setup=self.scroll_page('1  Prompts & folders')
        queue_page=ttk.Frame(self.notebook,padding=14)
        self.notebook.add(queue_page,text='2  Batches & matches')
        advanced=self.scroll_page('3  Settings & preferences')

        # TAB 1: Prompts & folders
        prompts_card=ttk.LabelFrame(setup,text='  Batch Prompts  ',padding=12)
        prompts_card.pack(fill='both',expand=True,pady=(0,12))

        prompt_head=ttk.Frame(prompts_card)
        prompt_head.pack(fill='x',pady=(0,6))
        self.source_label=tk.StringVar(value='Pasted text · saved automatically' if self.source_mode=='paste' else 'Imported file · original progress preserved')
        ttk.Label(prompt_head,textvariable=self.source_label,font=('Segoe UI',9,'bold'),foreground=ORANGE).pack(side='left',anchor='center')

        ttk.Button(prompt_head,text='Clear',command=self.clear_editor).pack(side='right')
        ttk.Button(prompt_head,text='Import file…',command=self.pick_html).pack(side='right',padx=6)
        ttk.Button(prompt_head,text='Paste clipboard',command=self.paste_clipboard).pack(side='right')

        editor_frame=ttk.Frame(prompts_card)
        editor_frame.pack(fill='both',expand=True,pady=4)
        self.prompt_input=tk.Text(editor_frame,wrap='word',height=13,undo=True,font=('Consolas',10),
                                  bg=BG_INPUT,fg=TEXT_WHITE,insertbackground=ORANGE,selectbackground=ORANGE,
                                  selectforeground='#ffffff',relief='flat',highlightthickness=1,
                                  highlightbackground=BORDER_COLOR,highlightcolor=ORANGE,padx=12,pady=10)
        editor_scroll=ttk.Scrollbar(editor_frame,command=self.prompt_input.yview)
        self.prompt_input.configure(yscrollcommand=editor_scroll.set)
        editor_scroll.pack(side='right',fill='y')
        self.prompt_input.pack(side='left',fill='both',expand=True)

        self.prompt_input.insert('1.0',self.prompt_draft)
        if not self.prompt_draft and self.source_mode=='file' and self.html_path.get():
            try:self.load_editor_from_file(self.html_path.get())
            except (OSError,ValueError):pass
        self.prompt_input.edit_modified(False)
        self.prompt_input.bind('<<Modified>>',self.prompt_changed)

        ttk.Label(prompts_card,text='Format: Keep BATCH headings (e.g. BATCH 1) and scene IDs such as [N01] or scene 01 [REF: …]. ATTACH IN ORDER lines are supported.',
                  font=('Segoe UI',9),foreground=TEXT_HINT).pack(anchor='w',pady=(6,0))

        folders_card=ttk.LabelFrame(setup,text='  Storage Folders  ',padding=12)
        folders_card.pack(fill='x',pady=(0,12))
        self.path_row(folders_card,'Scene & reference images',self.image_folder,self.pick_images)
        self.path_row(folders_card,'Video output folder',self.output_folder,self.pick_output)

        check_row=ttk.Frame(setup)
        check_row.pack(fill='x',pady=(4,8))
        ttk.Label(check_row,text='Check validates all required still images and reference matches before running.',
                  font=('Segoe UI',9),foreground=TEXT_MUTED).pack(side='left')
        ttk.Button(check_row,text='Check prompts & images ➔',style='Accent.TButton',command=self.check_prompts).pack(side='right')

        # TAB 2: Batches & matches
        tools=ttk.Frame(queue_page)
        tools.pack(fill='x',pady=(0,10))
        ttk.Button(tools,text='⟳ Check again',command=self.scan).pack(side='left')
        ttk.Button(tools,text='🔄 Restart selected batch',command=self.restart_selected_batch).pack(side='left',padx=6)
        self.prepare_button=ttk.Button(tools,text='📦 Stage batch (manual)',command=self.prepare_batch)
        self.prepare_button.pack(side='left',padx=6)
        ttk.Button(tools,text='📥 Recover downloads',command=self.open_recovery).pack(side='right')
        ttk.Button(tools,text='🎬 Collect for CapCut…',command=self.collect_for_editing).pack(side='right',padx=6)

        body=ttk.Panedwindow(queue_page,orient='horizontal')
        body.pack(fill='both',expand=True)
        left=ttk.Frame(body)
        right=ttk.Frame(body)
        body.add(left,weight=1)
        body.add(right,weight=3)

        ttk.Label(left,text='Batches Overview',font=('Segoe UI',11,'bold'),foreground=ORANGE).pack(anchor='w',pady=(0,6))
        batch_frame=ttk.Frame(left)
        batch_frame.pack(fill='both',expand=True,padx=(0,8))
        self.batch_list=tk.Listbox(batch_frame,exportselection=False,height=14,relief='flat',font=('Segoe UI',10),
                                     bg=BG_INPUT,fg=TEXT_WHITE,selectbackground=ORANGE_DIM,selectforeground='#ffffff',
                                     highlightthickness=1,highlightbackground=BORDER_COLOR,highlightcolor=ORANGE,activestyle='none')
        batch_scroll=ttk.Scrollbar(batch_frame,command=self.batch_list.yview)
        self.batch_list.configure(yscrollcommand=batch_scroll.set)
        batch_scroll.pack(side='right',fill='y')
        self.batch_list.pack(side='left',fill='both',expand=True)
        self.batch_list.bind('<<ListboxSelect>>',self.show_batch)

        details=ttk.Notebook(right)
        details.pack(fill='both',expand=True)
        matches=ttk.Frame(details,padding=6)
        preview=ttk.Frame(details,padding=6)
        details.add(matches,text='🖼️ Image matches')
        details.add(preview,text='📝 Original prompt')

        self.tree=ttk.Treeview(matches,columns=('asset','matched_file','status'),show='headings',height=10)
        for column,title,width in [('asset','Required Image',220),('matched_file','Matched File',370),('status','Status',110)]:
            self.tree.heading(column,text=title)
            self.tree.column(column,width=width,minwidth=70)
        tree_scroll=ttk.Scrollbar(matches,command=self.tree.yview)
        self.tree.configure(yscrollcommand=tree_scroll.set)
        tree_scroll.pack(side='right',fill='y')
        self.tree.pack(fill='both',expand=True)

        for tag,color in [('ok',COLOR_OK),('missing',COLOR_ERR),('ambiguous',COLOR_WARN)]:
            self.tree.tag_configure(tag,foreground=color)

        self.prompt_preview=tk.Text(preview,wrap='word',font=('Consolas',10),relief='flat',
                                      bg=BG_INPUT,fg=TEXT_WHITE,insertbackground=ORANGE,selectbackground=ORANGE,
                                      selectforeground='#ffffff',highlightthickness=1,highlightbackground=BORDER_COLOR,
                                      highlightcolor=ORANGE,padx=10,pady=10)
        preview_scroll=ttk.Scrollbar(preview,command=self.prompt_preview.yview)
        self.prompt_preview.configure(yscrollcommand=preview_scroll.set)
        preview_scroll.pack(side='right',fill='y')
        self.prompt_preview.pack(fill='both',expand=True)
        self.prompt_preview.configure(state='disabled')

        # TAB 3: Settings & preferences
        exec_card=ttk.LabelFrame(advanced,text='  Queue Execution  ',padding=12)
        exec_card.pack(fill='x',pady=(0,10))
        fields=ttk.Frame(exec_card)
        fields.pack(fill='x')
        for row,(label,var,minimum,maximum) in enumerate([
            ('Start batch',self.start_batch,1,999),
            ('Start Chrome profile',self.profile_number,1,9999),
            ('Batch limit (0 = all remaining)',self.batch_limit,0,999),
            ('Step delay (seconds)',self.step_delay,0,10)
        ]):
            ttk.Label(fields,text=label,width=28).grid(row=row,column=0,sticky='w',pady=5)
            ttk.Spinbox(fields,from_=minimum,to=maximum,textvariable=var,width=10).grid(row=row,column=1,sticky='w',pady=5)

        ttk.Label(fields,text='Run mode',width=28).grid(row=4,column=0,sticky='w',pady=5)
        ttk.Combobox(fields,textvariable=self.run_mode,values=['Automated queue','Generate queue','Prepare only'],state='readonly',width=24).grid(row=4,column=1,sticky='w',pady=5)

        filter_card=ttk.LabelFrame(advanced,text='  Flow Model & Skips  ',padding=12)
        filter_card.pack(fill='x',pady=(0,10))
        filter_fields=ttk.Frame(filter_card)
        filter_fields.pack(fill='x')

        ttk.Label(filter_fields,text='Flow video model',width=28).grid(row=0,column=0,sticky='w',pady=5)
        ttk.Entry(filter_fields,textvariable=self.video_model,width=30).grid(row=0,column=1,sticky='w',pady=5)
        ttk.Label(filter_fields,text='Exact model name shown in Flow (e.g. Omni 1.1 Flash)',font=('Segoe UI',8),foreground=TEXT_HINT).grid(row=1,column=1,sticky='w',pady=(0,4))

        for row,(label,var) in enumerate([('Skip batches (e.g. 2,5,8-10)',self.skip_batches),('Skip Chrome profiles',self.skip_profiles)],start=2):
            ttk.Label(filter_fields,text=label,width=28).grid(row=row,column=0,sticky='w',pady=5)
            ttk.Entry(filter_fields,textvariable=var,width=30).grid(row=row,column=1,sticky='w',pady=5)

        auto_card=ttk.LabelFrame(advanced,text='  Automation Options  ',padding=12)
        auto_card.pack(fill='x',pady=(0,10))
        for label,var in [
            ('Continue after failed batches (advance to next profile/batch)',self.continue_errors),
            ('Skip verified completed batches (prevent duplicate generation)',self.skip_done),
            ('Close completed Chrome profile windows automatically',self.close_profiles)
        ]:
            ttk.Checkbutton(auto_card,text=label,variable=var).pack(anchor='w',pady=3)

        ttk.Label(advanced,text='💡 Daily profile reuse occurs when you click Continue saved queue on a subsequent day.',font=('Segoe UI',9),foreground=TEXT_MUTED).pack(anchor='w',pady=(4,10))

        settings_actions=ttk.Frame(advanced)
        settings_actions.pack(fill='x',pady=6)
        ttk.Button(settings_actions,text='💾 Save preferences',style='Accent.TButton',command=self.save_and_report).pack(side='left')
        ttk.Button(settings_actions,text='👤 Chrome profile setup',command=self.show_profiles).pack(side='left',padx=8)
        ttk.Button(settings_actions,text='⚠️ Reset selections',style='Stop.TButton',command=self.reset_selections).pack(side='right')

        # Footer Deck
        ttk.Separator(footer).pack(fill='x',pady=(12,10))
        self.queue_scope=tk.StringVar()
        def update_scope(*_):
            limit=self.batch_limit.get()
            self.queue_scope.set(f'🎯 Start: Batch {self.start_batch.get()} · Profile {self.profile_number.get()} · '+('All remaining batches' if limit=='0' else f'Limit: {limit} batch(es)'))
        for variable in (self.start_batch,self.profile_number,self.batch_limit):
            variable.trace_add('write',update_scope)
        update_scope()

        status_box=ttk.Frame(footer)
        status_box.pack(fill='x',pady=(0,6))

        ttk.Label(status_box,textvariable=self.queue_scope,font=('Segoe UI',10,'bold'),foreground=ORANGE).pack(anchor='w',pady=(0,2))

        progress_label=ttk.Label(status_box,textvariable=self.progress_summary,font=('Segoe UI',9),foreground='#4ade80',wraplength=1050)
        progress_label.pack(fill='x')
        progress_label.bind('<Configure>',lambda event:event.widget.configure(wraplength=max(300,event.width)))

        status_label=ttk.Label(status_box,textvariable=self.status,font=('Segoe UI',9),foreground=TEXT_MUTED,wraplength=1050)
        status_label.pack(fill='x',pady=(2,6))
        status_label.bind('<Configure>',lambda event:event.widget.configure(wraplength=max(300,event.width)))

        actions=ttk.Frame(footer)
        actions.pack(fill='x',pady=(2,0))
        primary=ttk.Frame(actions)
        secondary=ttk.Frame(actions)
        primary.pack(side='right')
        secondary.pack(side='left')

        self.run_button=ttk.Button(primary,textvariable=self.run_label,command=self.run_batch_one,style='Accent.TButton')
        self.run_button.pack(side='right')
        self.continue_button=ttk.Button(primary,text='Continue saved queue',state='disabled',command=self.continue_queue)
        self.continue_button.pack(side='right',padx=8)

        self.pause_button=ttk.Button(secondary,text='Stop current batch',state='disabled',style='Pause.TButton',command=self.stop_current_batch)
        self.pause_button.pack(side='left')
        ttk.Button(secondary,text='Stop after batch',style='Stop.TButton',command=self.request_stop_after).pack(side='left',padx=6)
        self.approve_button=ttk.Button(secondary,text='Approve generation',state='disabled',style='Approve.TButton',command=self.approve_generation)
        self.approve_button.pack(side='left')

        self.narrow_controls=None
        def arrange_controls(event):
            narrow=event.width<850
            if narrow==self.narrow_controls:return
            self.narrow_controls=narrow
            primary.pack_forget()
            secondary.pack_forget()
            if narrow:
                primary.pack(side='top',anchor='e',pady=(0,6))
                secondary.pack(side='top',anchor='w')
            else:
                primary.pack(side='right')
                secondary.pack(side='left')
        actions.bind('<Configure>',arrange_controls)

    def scroll_page(self,title):
        page=ttk.Frame(self.notebook)
        self.notebook.add(page,text=title)
        canvas=tk.Canvas(page,highlightthickness=0,background=BG_PANEL)
        scroll=ttk.Scrollbar(page,orient='vertical',command=canvas.yview)
        canvas.configure(yscrollcommand=scroll.set)
        scroll.pack(side='right',fill='y')
        canvas.pack(side='left',fill='both',expand=True)
        content=ttk.Frame(canvas,padding=16)
        window=canvas.create_window((0,0),window=content,anchor='nw')
        def resize(_event=None):
            canvas.itemconfigure(window,width=canvas.winfo_width(),height=max(canvas.winfo_height(),content.winfo_reqheight()))
            canvas.configure(scrollregion=canvas.bbox('all'))
        canvas.bind('<Configure>',resize)
        content.bind('<Configure>',resize)
        def wheel(event):
            widget=self.winfo_containing(event.x_root,event.y_root)
            if widget is None:return
            if isinstance(widget,(tk.Text,tk.Listbox,ttk.Treeview)):return
            if str(widget).startswith(str(content)) and canvas.bbox('all')[3]>canvas.winfo_height():
                canvas.yview_scroll(-int(event.delta/120) if abs(event.delta)>=120 else (-1 if event.delta>0 else 1),'units')
        self.bind_all('<MouseWheel>',wheel,add='+')
        return content

    def load_editor_from_file(self,path):
        path=Path(path)
        if path.suffix.lower()=='.txt':text=path.read_text(encoding='utf-8')
        else:
            batches=parse_html(path)
            if not batches:raise ValueError('No batches found in this HTML file.')
            text='\n\n'.join(b.get('original_prompt') or (f"BATCH {i+1}\n"+b.get('info','')+'\n\n'+'\n\n'.join(b['scenes'])) for i,b in enumerate(batches))
        self.prompt_input.delete('1.0','end');self.prompt_input.insert('1.0',text);self.prompt_input.edit_modified(False)

    def import_prompt_file(self,path):
        if self.run_busy:return
        try:
            self.load_editor_from_file(path);self.html_path.set(str(path));self.source_mode='file'
            self.source_label.set('Imported: '+Path(path).name+' · existing progress preserved')
            self.save_config();self.status.set('Prompts imported. Check prompts & images to load the queue.')
        except (OSError,ValueError) as error:messagebox.showerror('Cannot import prompts',str(error))

    def prompt_changed(self,_event=None):
        if not self.prompt_input.edit_modified():return
        self.prompt_input.edit_modified(False)
        if self.run_busy:return
        self.source_mode='paste';self.source_label.set('Pasted text · saved automatically')
        self.history=None;self.batches=[];self.report_rows=[]
        self.batch_list.delete(0,'end');self.tree.delete(*self.tree.get_children())
        self.progress_summary.set('Prompt draft changed · check prompts to load its progress.')
        self.continue_button.configure(state='disabled')
        self.status.set('Prompt draft changed. Check prompts & images before continuing; edited text has separate progress.')
        if self.draft_timer:self.after_cancel(self.draft_timer)
        self.draft_timer=self.after(700,self.save_draft)

    def save_draft(self):
        self.draft_timer=None
        try:self.save_config()
        except OSError as error:self.status.set('Could not save prompt draft: '+str(error))

    def paste_clipboard(self):
        if self.run_busy:return
        try:text=self.clipboard_get()
        except tk.TclError:messagebox.showinfo('Clipboard empty','Copy your batch prompts, then paste here.');return
        if self.prompt_input.get('1.0','end-1c').strip() and not messagebox.askyesno('Replace prompts?','Replace the current prompt draft with the clipboard text?'):return
        self.prompt_input.delete('1.0','end');self.prompt_input.insert('1.0',text);self.prompt_input.edit_modified(True);self.prompt_changed()

    def clear_editor(self):
        if self.run_busy:return
        if not self.prompt_input.get('1.0','end-1c').strip():return
        if not messagebox.askyesno('Clear prompts?','Clear the current prompt draft?'):return
        self.prompt_input.delete('1.0','end');self.prompt_input.edit_modified(True);self.prompt_changed()

    def check_prompts(self):
        self.scan()
        if self.batches:self.notebook.select(1)

    def restart_selected_batch(self,number=None):
        if self.run_busy:
            messagebox.showinfo('Queue active','Pause or stop the queue before restarting a batch.');return
        if not self.history:
            messagebox.showinfo('Scan required','Scan your generation file first.');return
        if number is None:
            selected=self.batch_list.curselection()
            if not selected:
                messagebox.showinfo('Select batch','Select the batch to restart in the Batches list.');return
            number=selected[0]+1
        profile=simpledialog.askinteger('Restart batch',f'Restart batch {number} using which numbered Chrome profile?',
            initialvalue=int(self.profile_number.get()),minvalue=1,maxvalue=9999,parent=self)
        if profile is None:return
        try:
            choose_profile(chrome_profiles(),profile)
            remaining_batches=parse_numbers(self.skip_batches.get())-{number}
            remaining_profiles=parse_numbers(self.skip_profiles.get())-{profile}
            row=self.history.record(number)
            warning=('This batch was submitted previously and may already have spent credits. Check Flow first; restarting can create duplicate videos and spend credits again.\n\n' if row.get('submitted') else '')
            if profile in self.history.used_profiles():warning+='This profile was used in this round. Confirm it has sufficient credits before restarting.\n\n'
            if not messagebox.askyesno('Authorize batch restart',warning+
                f'Reset batch {number} for a fresh attempt on profile {profile}? Previous attempt records and downloaded files will be kept. '
                'This sets a one-batch run; generation still needs the normal Run approval.'):
                return
            self.history.restart_batch(number,profile)
            self.skip_batches.set(','.join(map(str,sorted(remaining_batches))))
            self.skip_profiles.set(','.join(map(str,sorted(remaining_profiles))))
            self.start_batch.set(str(number));self.profile_number.set(str(profile));self.batch_limit.set('1')
            self.save_config();self.refresh_batch_labels();self.continue_button.configure(state='normal')
            self.status.set(f'Batch {number} restart ready on profile {profile}. Click Run or Continue and approve. Limit set to one batch.')
        except Exception as error:messagebox.showerror('Cannot restart batch',str(error))

    def reset_selections(self):
        if self.run_busy:
            messagebox.showinfo('Queue active', 'Stop or pause the queue before resetting selections.')
            return
        if not messagebox.askyesno('Reset selections',
                'Clear selected files, folders, skip lists and run settings?\n\n'
                'Saved batch/profile history and downloaded videos will be kept. '
                'Selecting the same generation file and output folder restores its progress.'):
            return
        defaults = {'html_path':'', 'image_folder':'', 'output_folder':'',
                    'profile_number':'1', 'run_mode':'Automated queue', 'start_batch':'1',
                    'batch_limit':'0', 'step_delay':'2', 'skip_batches':'', 'skip_profiles':'',
                    'continue_errors':True, 'close_profiles':True, 'browser_minimized':True, 'skip_done':True, 'reuse_profiles':False,
                    'video_model':'Omni 1.1 Flash'}
        for name, value in defaults.items():
            getattr(self, name).set(value)
        self.batches = []
        self.files = []
        self.report_rows = []
        self.history = None
        self.queue_cursor = None
        self.current_run = None
        self.queue_payloads = []
        self.resume_next_cycle = False
        self.audit_summary = ''
        self.stop_requested.clear()
        self.stop_after_batch.clear()
        self.batch_list.delete(0, 'end')
        self.tree.delete(*self.tree.get_children())
        self.prompt_preview.configure(state='normal')
        self.prompt_preview.delete('1.0', 'end')
        self.prompt_preview.insert('1.0', 'Select a batch to preview its original prompts.')
        self.prompt_preview.configure(state='disabled')
        for button in (self.approve_button, self.pause_button, self.continue_button):
            button.configure(state='disabled')
        self.save_config()
        self.source_mode='paste'
        self.prompt_input.configure(state='normal');self.prompt_input.delete('1.0','end');self.prompt_input.edit_modified(False)
        self.source_label.set('Pasted text · saved automatically')
        self.save_config()
        self.config_data = {}
        self.progress_summary.set('No prompts checked yet.')
        self.status.set('Selections reset. Choose your HTML file, image folder, and download folder.')

    def update_run_label(self):
        self.run_label.set({'Prepare only':'Run (prepare only)','Generate queue':'Run with batch approvals',
                            'Automated queue':'Run automated queue'}.get(self.run_mode.get(),'Run'))

    def show_profiles(self):
        window=tk.Toplevel(self);window.title('Chrome profile setup');window.geometry('880x560');window.minsize(680,400)
        window.configure(background=BG_DARK)
        header=ttk.Frame(window,padding=(16,14,16,8));header.pack(fill='x')
        ttk.Label(header,text='Chrome Profile Setup',font=('Segoe UI',14,'bold'),foreground=ORANGE).pack(anchor='w')
        ttk.Label(header,text='Load the chrome_extension folder once in each profile, then sign in to Flow.\nInstallation metadata is checked here; authentication and connection are verified during each run.',foreground=TEXT_MUTED,wraplength=820).pack(anchor='w',pady=(4,0))
        table_frame=ttk.Frame(window,padding=(16,4,16,0));table_frame.pack(fill='both',expand=True)
        table=ttk.Treeview(table_frame,columns=('number','name','directory','extension'),show='headings')
        for column in ('number','name','directory','extension'):table.heading(column,text=column.title())
        table.column('number',width=70,anchor='center')
        table.column('name',width=190)
        table.column('directory',width=360)
        table.column('extension',width=200)
        table_scroll=ttk.Scrollbar(table_frame,command=table.yview);table.configure(yscrollcommand=table_scroll.set)
        table_scroll.pack(side='right',fill='y');table.pack(side='left',fill='both',expand=True)
        table.tag_configure('ready',foreground=COLOR_OK)
        table.tag_configure('needs_setup',foreground=COLOR_WARN)
        profiles=chrome_profiles()
        for index,profile in enumerate(profiles):
            found=re.findall(r'(?<!\d)\d+(?!\d)',profile['name'])
            installed=extension_installed(profile)
            table.insert('','end',iid=str(index),values=(found[0] if len(found)==1 else '—',profile['name'],profile['directory'],
                '✓ Installed' if installed else '⚠ Needs extension setup'),tags=('ready' if installed else 'needs_setup',))
        def open_selected():
            if self.run_busy:messagebox.showinfo('Queue active','Pause the queue before profile setup.');return
            selected=table.selection()
            if selected:
                profile=profiles[int(selected[0])]
                subprocess.Popen([str(chrome_executable()),'--profile-directory='+profile['directory'],'--new-window','chrome://extensions'])
        actions=ttk.Frame(window,padding=(16,12));actions.pack(fill='x')
        ttk.Button(actions,text='Open selected profile extension setup',style='Accent.TButton',command=open_selected).pack(side='left')
        ttk.Label(actions,text='Extension folder: '+str(Path(__file__).resolve().parent.parent/'chrome_extension'),foreground=TEXT_HINT,wraplength=540).pack(side='right')

    def request_stop_after(self):
        if self.run_busy:
            self.stop_after_batch.set()
            self.status.set('Will stop after the current batch is completed or saved with errors.')

    def stop_current_batch(self):
        if not self.run_busy:
            return
        self.stop_after_batch.set()
        self.send_run_command('pause')
        self.status.set('Stopping the current batch at the next safe step. Submitted Flow jobs may still finish. Saved downloads remain available in History & recovery.')

    def close_app(self):
        if self.run_busy:
            if not messagebox.askyesno('Queue is active','Pause the queue and close the app? Already submitted Flow jobs may continue. Progress is saved; they will not be submitted again.'):
                return
            self.stop_requested.set()
            if self.current_run:
                try:self.bridge_request('/runner/command',dict(token=self.current_run['token'],command='pause'))
                except Exception:pass
        if self.session_lock:self.session_lock.close()
        if self.draft_timer:self.after_cancel(self.draft_timer)
        self.save_config()
        self.destroy()

    def collect_for_editing(self):
        if self.run_busy:
            messagebox.showinfo('Queue active','Wait for the queue to finish or pause before collecting videos.');return
        if not self.history:
            self.scan()
        if not self.history:return
        folder=filedialog.askdirectory(title='Choose one folder for CapCut videos',initialdir=self.output_folder.get())
        if not folder:return
        try:
            try:from collect_videos import collect_videos
            except ImportError:from FlowBatchRunner.collect_videos import collect_videos
            copied,existing,errors=collect_videos(self.history,[batch_scene_names(batch) for batch in self.batches],folder)
            text=f'{copied} videos copied. {existing} identical videos already collected.\n\nFolder: {folder}\nOriginal batch files and progress are preserved.'
            if errors:
                text+='\n\nFiles needing attention:\n'+'\n'.join(errors)
            if not copied and not existing and not errors:text+='\nNo verified downloads found. Import manually downloaded videos in History & recovery first.'
            messagebox.showinfo('Videos collected',text)
        except Exception as error:messagebox.showerror('Cannot collect videos',str(error))

    def open_recovery(self,batch_number=None):
        if self.run_busy:
            messagebox.showinfo('Queue active','Pause the queue before recovering downloads.');return
        try:
            row=self.history.record(batch_number) if batch_number and self.history else {}
            profile=choose_profile(chrome_profiles(),row.get('profile') or self.profile_number.get())
            self.save_config()
            self.ensure_bridge(self.bridge_request)
            identifier=extension_id(profile)
            if not identifier:raise ValueError('Load the chrome_extension folder in this profile first. Use Profile setup.')
            recovery_url='chrome-extension://'+identifier+'/downloads.html'
            if batch_number:
                from urllib.parse import urlencode
                names=batch_scene_names(self.batches[batch_number-1])
                recovery_url+='?'+urlencode(dict(batch=batch_number,titles=','.join(names),project=row.get('projectUrl','')))
            subprocess.Popen([str(chrome_executable()),'--profile-directory='+profile['directory'],recovery_url])
        except Exception as error:messagebox.showerror('Cannot open recovery',str(error))

    def show_history(self):
        if not self.history:
            self.scan()
        if not self.history:return
        window=tk.Toplevel(self);window.title('Progress & recovery');window.geometry('1120x700');window.minsize(760,480)
        window.configure(background=BG_DARK)
        
        header=ttk.Frame(window,padding=(16,14,16,6));header.pack(fill='x')
        ttk.Label(header,text='History & Recovery Center',font=('Segoe UI',14,'bold'),foreground=ORANGE).pack(anchor='w')
        ttk.Label(header,text=self.history.source,foreground=TEXT_MUTED,wraplength=1050).pack(anchor='w',pady=(2,4))
        
        table_frame=ttk.Frame(window,padding=(16,4,16,0));table_frame.pack(fill='both',expand=True)
        table=ttk.Treeview(table_frame,columns=('batch','status','profile','step','project'),show='headings')
        for column,width in [('batch',65),('status',120),('profile',80),('step',430),('project',350)]:
            table.heading(column,text=column.title());table.column(column,width=width)
        table_scroll=ttk.Scrollbar(table_frame,command=table.yview);table.configure(yscrollcommand=table_scroll.set)
        table_scroll.pack(side='right',fill='y');table.pack(side='left',fill='both',expand=True)
        
        table.tag_configure('complete',foreground=COLOR_OK)
        table.tag_configure('error',foreground=COLOR_ERR)
        table.tag_configure('running',foreground=ORANGE)
        table.tag_configure('pending',foreground=TEXT_MUTED)
        
        filter_frame=ttk.Frame(window,padding=(16,6));filter_frame.pack(fill='x')
        needs_attention=tk.BooleanVar(value=False)
        ttk.Checkbutton(filter_frame,text='Needs attention only (errors, partial, paused, unfinished)',variable=needs_attention).pack(side='left')
        
        detail_frame=ttk.Frame(window,padding=(16,0,16,6));detail_frame.pack(fill='both',expand=True)
        detail=tk.Text(detail_frame,height=7,wrap='word',font=('Consolas',9),
                       bg=BG_INPUT,fg=TEXT_WHITE,insertbackground=ORANGE,selectbackground=ORANGE,selectforeground='#ffffff',
                       relief='flat',highlightthickness=1,highlightbackground=BORDER_COLOR,highlightcolor=ORANGE,
                       padx=10,pady=8,state='disabled')
        detail_scroll=ttk.Scrollbar(detail_frame,command=detail.yview);detail.configure(yscrollcommand=detail_scroll.set)
        detail_scroll.pack(side='right',fill='y');detail.pack(side='left',fill='both',expand=True)
        last_detail=[None]
        def show_details(_event=None):
            selected=table.selection()
            if not selected:return
            row=self.history.record(int(selected[0]));text=f"Batch {selected[0]} · {row.get('status','pending')} · profile {row.get('profile','—')}\n{row.get('step','')}\n"
            for title,clip in row.get('clips',{}).items():text+=f"\n{title}: {clip.get('status','unknown')}"+(f" — {clip['error']}" if clip.get('error') else '')
            for download in row.get('downloads',[]):text+=f"\nSaved: {download.get('title','video')} → {download['path']}"
            if row.get('projectUrl'):text+='\nProject: '+row['projectUrl']
            if text==last_detail[0]:return
            last_detail[0]=text;detail.configure(state='normal');detail.delete('1.0','end');detail.insert('1.0',text);detail.configure(state='disabled')
        table.bind('<<TreeviewSelect>>',show_details)
        
        history_actions=ttk.Frame(window,padding=(16,8,16,12));history_actions.pack(side='bottom',fill='x')
        def save_report():
            path=filedialog.asksaveasfilename(title='Save batch review report',defaultextension='.json',initialfile='batch-review.json',filetypes=[('JSON report','*.json')],parent=window)
            if path:
                try:Path(path).write_text(json.dumps(self.history.data,indent=2),encoding='utf-8')
                except OSError as error:messagebox.showerror('Cannot save report',str(error))
        ttk.Button(history_actions,text='Save review report',command=save_report).pack(side='right')

        def refresh():
            if not window.winfo_exists():return
            for number in range(1,len(self.batches)+1):
                row=self.history.record(number)
                st = row.get('status','pending')
                if needs_attention.get() and st=='complete':
                    if table.exists(str(number)):table.delete(str(number))
                    continue
                values=(number,st,row.get('profile','—'),row.get('step',''),row.get('projectUrl',''))
                tag = 'complete' if st=='complete' else ('error' if st in ('error','partial','review','paused') else ('running' if st in ('running','preparing','submitting') else 'pending'))
                if table.exists(str(number)):
                    table.item(str(number),values=values,tags=(tag,))
                else:
                    table.insert('', 'end',iid=str(number),values=values,tags=(tag,))
            show_details()
            window.after(1500,refresh)
        def import_selected():
            selection=table.selection()
            if not selection:
                messagebox.showinfo('Select batch', 'Select a batch row in the history table first.')
                return
            number=int(table.item(selection[0],'values')[0])
            row=self.history.record(number)
            if self.run_busy:messagebox.showinfo('Queue active','Pause before importing downloads.');return
            if not messagebox.askyesno('Verify existing downloads',f'Validate and mark batch {number} complete using its named MP4 files in Batch_{number:03d}? Only do this for videos from this generation file.'):
                return
            try:
                rows=batch_assets(self.batches[number-1],self.files,scene_number,required_ref_ids,find_matches)
                names=batch_scene_names(self.batches[number-1])
                folder=Path(self.output_folder.get())/f'Batch_{number:03d}'
                downloads=existing_downloads(folder,names)
                self.history.complete(number,downloads,profile=row.get('profile'),projectUrl=row.get('projectUrl',''),step='Existing downloads verified and imported')
                self.refresh_batch_labels()
            except Exception as error:messagebox.showerror('Import failed',str(error))
        ttk.Button(history_actions,text='Import verified downloads',command=import_selected).pack(side='left')
        def restart_selected():
            selected=table.selection()
            if selected:self.restart_selected_batch(int(selected[0]))
            else:messagebox.showinfo('Select batch','Select a batch row first.')
        ttk.Button(history_actions,text='Restart selected batch',command=restart_selected).pack(side='left',padx=6)
        def recover_selected():
            selected=table.selection()
            if selected:self.open_recovery(int(selected[0]))
            else:messagebox.showinfo('Select batch','Select a batch row first.')
        ttk.Button(history_actions,text='Recover selected',style='Accent.TButton',command=recover_selected).pack(side='left')
        refresh()

    def refresh_batch_labels(self):
        if not self.history:return
        selection=self.batch_list.curselection()
        scroll_position=self.batch_list.yview()[0]
        self.batch_list.delete(0,'end')
        try:skipped=parse_numbers(self.skip_batches.get())
        except ValueError:skipped=set()
        done=0;active=[];attention=[]
        for number,batch in enumerate(self.batches,1):
            row=self.history.record(number)
            status=row.get('status','pending').upper()
            if status=='COMPLETE':done+=1
            if status in ('ERROR','PARTIAL','REVIEW','PAUSED'):attention.append(number)
            if status in ('RUNNING','PREPARING','SUBMITTING','AWAITING_APPROVAL'):active.append(str(number))
            if number in skipped and status=='PENDING':status='SKIPPED'
            profile=' | profile '+str(row['profile']) if row.get('profile') else ''
            self.batch_list.insert('end',f'{status}{profile} • '+(norm_spaces(batch.get('title')) or f'Batch {number}'))
            if status=='COMPLETE':self.batch_list.itemconfig(number-1,foreground='#4ade80')
            elif status in ('ERROR','PARTIAL','PAUSED','REVIEW'):self.batch_list.itemconfig(number-1,foreground='#f87171')
            elif status in ('RUNNING','PREPARING','SUBMITTING','AWAITING_APPROVAL'):self.batch_list.itemconfig(number-1,foreground=ORANGE)
            elif status=='SKIPPED':self.batch_list.itemconfig(number-1,foreground='#71717a')
        if selection:self.batch_list.selection_set(selection[0])
        self.batch_list.yview_moveto(scroll_position)
        self.progress_summary.set(f'{done}/{len(self.batches)} batches completed | In progress: '+(', '.join(active) or 'none')+
            f' | Needs attention: {len(attention)} | Profiles used: '+(', '.join(map(str,sorted(self.history.used_profiles()))) or 'none'))

    def path_row(self, parent, label, variable, command):
        row = ttk.Frame(parent)
        row.pack(fill="x", pady=4)
        ttk.Label(row, text=label, width=24, font=('Segoe UI', 9, 'bold'), foreground=ORANGE).pack(side="left")
        ttk.Entry(row, textvariable=variable).pack(side="left", fill="x", expand=True, padx=8)
        ttk.Button(row, text="Browse…", command=command).pack(side="right")

    def pick_html(self):
        if self.run_busy:return
        p = filedialog.askopenfilename(title="Import prompts",
                                       filetypes=[("Prompt files", "*.html;*.htm;*.txt"), ("All files", "*.*")])
        if p:self.import_prompt_file(p)

    def pick_images(self):
        if self.run_busy:return
        p = filedialog.askdirectory(title="Select the folder containing all scene stills and reference images")
        if p: self.image_folder.set(p)

    def pick_output(self):
        if self.run_busy:return
        p = filedialog.askdirectory(title="Select where generated videos should be downloaded")
        if p: self.output_folder.set(p)

    def scan(self,restore=False):
        if self.run_busy:
            messagebox.showinfo('Queue active','Pause the queue before scanning another file.');return
        if self.source_mode == 'paste':
            try:
                source=save_text_source(self.prompt_input.get('1.0','end-1c'),LOCAL_CONFIG_FILE.parent/'prompts')
                self.html_path.set(str(source))
            except ValueError as error:
                messagebox.showerror('Check prompts',str(error));return
        html = Path(self.html_path.get()) if self.html_path.get() else None
        img_dir = Path(self.image_folder.get()) if self.image_folder.get() else None
        out_dir = Path(self.output_folder.get()) if self.output_folder.get() else None
        if not html or not html.is_file():
            messagebox.showerror("Prompts required", "Paste your prompts or import a text/HTML file first.")
            return
        if not img_dir or not img_dir.is_dir():
            messagebox.showerror("Image folder required", "Select the folder containing your images.")
            return
        if not out_dir or not out_dir.is_dir():
            messagebox.showerror("Download folder required", "Select an existing folder for generated video downloads.")
            return
        try:
            self.batches = parse_text(html.read_text(encoding="utf-8")) if html.suffix.lower()==".txt" else parse_html(html)
        except Exception as e:
            messagebox.showerror("Could not read HTML", str(e))
            return
        if not self.batches:
            messagebox.showerror("No batches found", "No scene batches were detected. Keep batch and scene headings in the prompts, then check again.")
            return
        self.files = sorted([p for p in img_dir.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTS],
                            key=lambda p: p.name.lower())
        self.batch_list.delete(0, "end")
        ready = 0
        for i, b in enumerate(self.batches, 1):
            title = norm_spaces(b.get("title")) or f"Batch {i}"
            rows = batch_assets(b, self.files, scene_number, required_ref_ids, find_matches)
            bad = sum(len(matches) != 1 for _, matches in rows)
            ready += not bad
            self.batch_list.insert("end", ("READY • " if not bad else f"CHECK {bad} • ") + title)
            if bad: self.batch_list.itemconfig(i - 1, foreground=COLOR_ERR)
            else: self.batch_list.itemconfig(i - 1, foreground=COLOR_OK)
        self.audit_summary = f"All batches checked: {ready}/{len(self.batches)} ready; {len(self.batches)-ready} need image matches."
        try:
            self.history=History(html,out_dir)
        except Exception as error:
            self.batches=[]
            messagebox.showerror('Cannot read progress history',str(error));return
        self.save_config()
        self.status.set(f"Found {len(self.batches)} batches and {len(self.files)} image files. Select a batch to inspect matches.")
        if self.batches:
            self.batch_list.selection_set(0)
            self.show_batch()
            self.status.set(self.audit_summary)
        self.refresh_batch_labels()
        saved=self.history.queue_state()
        if restore and saved.get('reason') in ('profiles','stopped','paused','running','resuming'):
            self.start_batch.set(str(saved.get('batch',1)))
            self.profile_number.set(str(saved.get('profile',1)))
            self.continue_button.configure(state='normal')
            if saved.get('reason')=='profiles':
                self.status.set(f"Profile round finished. Batch {saved.get('batch')} is saved for a later-day Continue, starting with profile 1.")
        if getattr(self,'resume_next_cycle',False):
            self.history.begin_next_day()
            self.resume_next_cycle=False

    def consume_run_events(self):
        try:
            while True:
                kind, text = self.run_events.get_nowait()
                if kind=='history':
                    self.refresh_batch_labels();continue
                self.status.set(text)
                if kind=='command_error':
                    messagebox.showerror('Approval command failed',text)
                    self.approve_button.configure(state='normal')
                    if hasattr(self, 'status_chip'): self.status_chip.configure(text='● ERROR', background='#2d1618', foreground=COLOR_ERR)
                if kind=='approval':
                    self.approve_button.configure(state='normal')
                    self.pause_button.configure(state='normal')
                    if hasattr(self, 'status_chip'): self.status_chip.configure(text='● AWAITING APPROVAL', background=ORANGE_DIM, foreground=ORANGE)
                if kind in ("ready", "error", "paused", "finished"):
                    self.run_busy = False
                    self.prompt_input.configure(state="normal")
                    self.run_button.configure(state="normal")
                    self.prepare_button.configure(state="normal")
                    self.approve_button.configure(state='disabled')
                    self.pause_button.configure(state='disabled')
                    self.continue_button.configure(state='normal' if kind=='paused' else 'disabled')
                    if hasattr(self, 'status_chip'):
                        if kind == 'ready': self.status_chip.configure(text='● REVIEW READY', background=ORANGE_DIM, foreground=ORANGE)
                        elif kind == 'paused': self.status_chip.configure(text='● PAUSED', background='#2d2212', foreground=COLOR_WARN)
                        elif kind == 'error': self.status_chip.configure(text='● ERROR', background='#2d1618', foreground=COLOR_ERR)
                        elif kind == 'finished': self.status_chip.configure(text='● COMPLETE', background='#14291c', foreground=COLOR_OK)
                    if self.session_lock:self.session_lock.close();self.session_lock=None
                    if kind == "ready": messagebox.showinfo("Batch ready for review", text)
                    elif kind in ('error','paused'): messagebox.showerror("Queue paused", text)
                    else: messagebox.showinfo('Queue finished',text)
        except queue.Empty:
            pass
        self.after(200, self.consume_run_events)

    def run_batch_one(self):
        if self.run_busy: return
        self.batches = []
        self.scan()
        if not self.batches: return
        try:
            chrome = chrome_executable()
            batch_index=int(self.start_batch.get())-1
            if not 0<=batch_index<len(self.batches):raise ValueError('Start batch is outside the loaded batch list.')
            self.queue_mode=self.run_mode.get()!='Prepare only'
            self.auto_queue=self.run_mode.get()=='Automated queue'
            self.queue_skip_batches=parse_numbers(self.skip_batches.get())
            self.queue_skip_profiles=parse_numbers(self.skip_profiles.get())
            self.queue_skip_done=self.skip_done.get()
            self.queue_continue_errors=self.continue_errors.get()
            self.queue_reuse_profiles=self.reuse_profiles.get()
            self.queue_close_profiles=self.close_profiles.get()
            self.queue_browser_minimized=False
            self.queue_video_model=self.video_model.get().strip() or 'Omni 1.1 Flash'
            self.save_config()
            self.queue_limit=int(self.batch_limit.get())
            self.queue_delay=float(self.step_delay.get())
            if self.queue_limit<0 or not 0<=self.queue_delay<=10:raise ValueError('Use a nonnegative batch limit and a delay between 0 and 10 seconds.')
            self.queue_cursor=QueueCursor(batch_index,int(self.profile_number.get()))
            self.queue_payloads=[]
            for index,batch in enumerate(self.batches):
                try:
                    matched=batch_assets(batch,self.files,scene_number,required_ref_ids,find_matches)
                    self.queue_payloads.append(original_payload(batch,index,matched,self.image_folder.get(),self.output_folder.get()))
                except ValueError as error:self.queue_payloads.append(str(error))
            selected=self.next_queue_item()
            if not selected:return
            payload,profile=selected
            batch_index=self.queue_cursor.batch_index
            if self.queue_mode:
                self.validate_queue_setup(batch_index+1,self.queue_cursor.profile_number)
            if self.auto_queue and not messagebox.askyesno('Start automated generation queue?',
                f"Start at batch {batch_index+1}, profile {self.queue_cursor.profile_number}.\n"
                f"Limit: {self.queue_limit or 'all remaining'} batches. Skip batches: {self.skip_batches.get() or 'none'}. "
                f"Skip profiles: {self.skip_profiles.get() or 'none'}.\n\n"
                'This run will submit each eligible batch automatically and spend Flow credits without further batch approvals. '
                'It will wait at least 150 seconds, verify and download every scene, then advance. When profiles run out it saves and stops until a later-day Continue. '
                +('All windows in a completed Chrome profile will be closed. ' if self.queue_close_profiles else '')
                +'Errors pause the queue; uncertain submissions are not retried. Failed batches are saved for recovery when Continue after failed batches is enabled. Continue?'):
                return
            self.acquire_session_lock()
            self.stop_requested.clear();self.stop_after_batch.clear();self.cancel_current_batch=False
        except Exception as error:
            messagebox.showerror("Cannot run Batch 1", str(error))
            return
        self.batch_list.selection_clear(0, "end")
        self.batch_list.selection_set(batch_index)
        self.show_batch()
        self.run_busy = True
        if hasattr(self, 'status_chip'): self.status_chip.configure(text='● RUNNING', background=ORANGE_DIM, foreground=ORANGE)
        self.prompt_input.configure(state="disabled")
        self.pause_button.configure(state='normal')
        self.run_button.configure(state="disabled")
        self.continue_button.configure(state='disabled')
        self.prepare_button.configure(state="disabled")
        self.status.set(f"Opening Chrome profile {self.profile_number.get()} ({profile['directory']}) for batch {batch_index+1}...")
        threading.Thread(target=self.run_worker,
                         args=(payload, profile, str(chrome), str(self.queue_cursor.profile_number)), daemon=True).start()

    def validate_queue_setup(self,batch_start,profile_start):
        profiles=chrome_profiles()
        numbers=set()
        for profile in profiles:
            found=re.findall(r'(?<!\d)\d+(?!\d)',profile['name'])
            if len(found)==1:numbers.add(int(found[0]))
        missing=[];count=0
        while True:
            try:
                selected=select_next(len(self.queue_payloads),batch_start,profile_start,numbers,self.history,
                    self.queue_skip_batches,self.queue_skip_profiles,self.queue_skip_done,self.queue_reuse_profiles,skip_failed=getattr(self,'queue_continue_errors',False))
            except ProfilesExhausted:
                break
            if selected is None:break
            batch_number,profile_number=selected
            profile=choose_profile(profiles,profile_number)
            if not isinstance(self.queue_payloads[batch_number-1],dict) and not getattr(self,'queue_continue_errors',False):
                raise ValueError(f'Batch {batch_number} has missing or ambiguous images. Fix it or add it to Skip batches.')
            if not extension_installed(profile) and not getattr(self,'queue_continue_errors',False):missing.append(str(profile_number))
            count+=1
            if self.queue_limit and count>=self.queue_limit:break
            batch_start=batch_number+1;profile_start=profile_number+1
        if missing:raise ValueError('Install/enable the Flow Batch Runner extension in these Chrome profiles before running: '+', '.join(missing)+'. Use Profile setup. No generation has started.')

    def acquire_session_lock(self):
        import msvcrt
        path=Path(__file__).resolve().parent.parent/'.runtime'/'queue.lock'
        path.parent.mkdir(exist_ok=True)
        handle=path.open('a+b')
        try:
            handle.seek(0);handle.write(b'0');handle.flush();handle.seek(0)
            msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:
            handle.close();raise RuntimeError('Another desktop queue is active. Pause it before starting this one.')
        self.session_lock=handle

    def run_worker(self, payload, profile, chrome, number):
        request=self.bridge_request
        try:
            bridge_status=self.ensure_bridge(request)
            video_model=getattr(self,'queue_video_model','Omni 1.1 Flash')
            if video_model != 'Omni 1.1 Flash' and not bridge_status.get('custom_video_model'):
                raise RuntimeError('Restart the bridge before running with a custom Flow video model.')
            if self.queue_mode and not bridge_status.get('generation_queue'):raise RuntimeError('Restart the bridge to enable generation monitoring and downloads.')
            while True:
                if self.stop_requested.is_set():
                    self.run_events.put(('paused','Queue stopped before starting another batch.'));return
                batch_number=payload['batch_number']
                run=None;current={}
                try:
                    self.history.checkpoint(reason='running',batch=batch_number,profile=int(number))
                    self.history.update(batch_number,status='preparing',profile=int(number),profile_name=profile['name'],step='Opening Chrome',submitted=False)
                    self.run_events.put(('history',''))
                    run = request('/runner/start', dict(batch=payload, profile_directory=profile['directory'], profile_number=number,
                        mode='generate' if self.queue_mode else 'prepare',delay_seconds=self.queue_delay,
                        close_profile=self.queue_close_profiles and self.queue_mode,
                        browser_minimized=getattr(self,'queue_browser_minimized',True),video_model=video_model))
                    self.current_run=run
                    self.history.update(batch_number,run_id=run['id'])
                    minimized=getattr(self,'queue_browser_minimized',True)
                    launch_options={}
                    if minimized and sys.platform=='win32':
                        startup=subprocess.STARTUPINFO()
                        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                        startup.wShowWindow=7  # SW_SHOWMINNOACTIVE: do not take foreground focus.
                        launch_options['startupinfo']=startup
                    arguments=[chrome, '--profile-directory=' + profile['directory'], '--start-maximized']
                    subprocess.Popen(arguments+['--new-window',run['connect_url']],**launch_options)
                    deadline = time.monotonic() + 3600
                    approval_announced=False
                    previous_step=None
                    while time.monotonic() < deadline:
                        current = request('/runner/status?id=' + run['id'])
                        if self.stop_requested.is_set():return
                        if current['step']!=previous_step:
                            values=dict(status=current['status'],step=current['step'])
                            if current.get('submission_approved'):values['submitted']=True
                            if current.get('result',{}).get('projectUrl'):values['projectUrl']=current['result']['projectUrl']
                            for field in ('clips','downloads','errors'):
                                if field in current.get('result',{}):values[field]=current['result'][field]
                            self.history.update(batch_number,**values)
                            self.run_events.put(('history',''));previous_step=current['step']
                        self.run_events.put(('progress', f"Batch {payload['batch_number']} / profile {number}: "+current['step']))
                        if current['status']=='awaiting_approval' and not approval_announced:
                            approval_announced=True
                            if getattr(self,'cancel_current_batch',False):
                                request('/runner/command',dict(token=run['token'],command='pause'))
                                continue
                            if self.auto_queue:
                                # Persist before issuing the one-use send command. A crash in
                                # between must require review rather than a second submission.
                                self.history.update(batch_number,status='submitting',submitted=True)
                                request('/runner/command',dict(token=run['token'],command='generate'))
                            else:
                                self.run_events.put(('approval',f"Batch {payload['batch_number']} in profile {number} is ready. "
                                    f"Approve generation to submit {len(payload['scenes'])} scenes and spend credits."))
                        if current['status'] == 'ready':
                            result = current['result']
                            self.run_events.put(('ready', f"Batch {payload['batch_number']} ready in profile {number}. Settings saved and verified; "
                                f"{result['attached']} images attached; complete prompt pasted.\n\nNothing submitted or generated."))
                            return
                        if current['status'] in ('error','paused'):
                            result=current.get('result',{})
                            if current['status']=='paused' and (result.get('user_paused') or self.stop_after_batch.is_set()):
                                self.history.checkpoint(reason='paused',batch=batch_number,profile=int(number))
                                self.history.update(batch_number,status='paused',step=current['step'],clips=result.get('clips',{}),downloads=result.get('downloads',[]))
                                self.run_events.put(('paused',current['step']));return
                            if App.handle_failed_queue_item(self,payload,profile,number,current['step'],result):break
                            return
                        if current['status']=='complete':
                            result=current.get('result',{})
                            if len(result.get('downloads',[]))!=len(payload['scenes']):raise RuntimeError('Completed batch did not return every downloaded scene')
                            self.history.complete(batch_number,result['downloads'],profile=int(number),projectUrl=result.get('projectUrl',''),step=current['step'])
                            self.run_events.put(('history',''))
                            if self.queue_close_profiles:
                                cleanup_deadline=time.monotonic()+25
                                while not current.get('cleanup_done') and time.monotonic()<cleanup_deadline:
                                    time.sleep(1);current=request('/runner/status?id='+run['id'])
                                if not current.get('cleanup_done'):
                                    if getattr(self,'queue_continue_errors',False):
                                        self.history.update(batch_number,status='review',error='Profile closure could not be verified; downloaded files are saved.',step='Videos saved; review profile closure')
                                        self.run_events.put(('history',''))
                                    else:
                                        self.run_events.put(('paused','Downloads are complete and saved, but profile closure could not be verified. Inspect Chrome; the next profile was not opened.'));return
                            self.queue_cursor.advance(True)
                            self.history.checkpoint(reason='running',batch=self.queue_cursor.batch_index+1,profile=self.queue_cursor.profile_number)
                            if self.stop_after_batch.is_set():
                                self.history.checkpoint(reason='stopped')
                                self.run_events.put(('finished','Stopped after the current completed batch, as requested.'));return
                            if self.queue_limit and self.queue_cursor.processed>=self.queue_limit:
                                self.history.checkpoint(reason='stopped')
                                self.run_events.put(('finished',current['step']+'\nThe configured batch limit has been reached.'))
                                return
                            break
                        time.sleep(1)
                    else:raise RuntimeError('Monitoring timed out. Inspect Flow before continuing; do not resubmit automatically.')
                except Exception as batch_error:
                    # A missing bridge is a queue-wide outage, not a failed video.
                    request('/status')
                    if run is None:raise
                    request('/runner/abandon',dict(token=run['token'],reason=str(batch_error)))
                    saved=self.history.record(batch_number)
                    recovery={field:saved[field] for field in ('downloads','clips','projectUrl','submitted') if field in saved}
                    if not App.handle_failed_queue_item(self,payload,profile,number,str(batch_error),recovery):return
                selected=self.next_queue_item()
                if not selected:return
                payload,profile=selected
                number=str(self.queue_cursor.profile_number)
        except Exception as error:
            if self.history and payload:
                self.history.checkpoint(reason='paused',batch=payload['batch_number'],profile=int(number))
                self.history.update(payload['batch_number'],status='paused',step=str(error))
                self.run_events.put(('history',''))
            if self.queue_cursor:self.queue_cursor.pause_reason='error'
            self.run_events.put(('paused',str(error)+'\nNo automatic retry was submitted. Inspect the current Flow batch before continuing.'))

    def handle_failed_queue_item(self,payload,profile,number,reason,result=None):
        result=result or {};batch=payload['batch_number']
        submitted=result.get('submitted',self.history.record(batch).get('submitted',False))
        clips=result.get('clips') or {name:dict(status='unknown' if submitted else 'not_started',error=reason) for name in payload['scenes']}
        self.history.failure(batch,reason,result.get('downloads',[]),clips,submitted=submitted,
            profile=int(number),profile_name=profile['name'],projectUrl=result.get('projectUrl') or self.history.record(batch).get('projectUrl',''))
        self.run_events.put(('history',''))
        if not (getattr(self,'queue_continue_errors',False) and self.queue_mode):
            self.history.checkpoint(reason='paused',batch=batch,profile=int(number))
            self.run_events.put(('paused',reason+'\nSaved for recovery. No automatic retry was submitted.'));return False
        self.queue_cursor.advance(False)
        self.history.checkpoint(reason='running',batch=self.queue_cursor.batch_index+1,profile=self.queue_cursor.profile_number)
        self.run_events.put(('progress',f'Batch {batch} saved with errors; moving to the next batch/profile.'))
        if self.stop_after_batch.is_set() or (self.queue_limit and self.queue_cursor.processed>=self.queue_limit):
            self.history.checkpoint(reason='stopped')
            self.run_events.put(('finished',f'Batch {batch} needs attention. Queue stopped at its requested limit; see History & recovery.'));return False
        return True

    @staticmethod
    def bridge_request(path, data=None):
            req = urllib.request.Request("http://127.0.0.1:8765" + path,
                data=json.dumps(data).encode("utf-8") if data is not None else None,
                headers={"Content-Type": "application/json"}, method="POST" if data is not None else "GET")
            try:
                with urllib.request.urlopen(req, timeout=30) as response: return json.loads(response.read())
            except urllib.error.HTTPError as error:
                raise RuntimeError(json.loads(error.read()).get("error", str(error))) from error
    @staticmethod
    def ensure_bridge(request):
        try:
            try:
                status = request('/status')
            except (urllib.error.URLError, TimeoutError):
                project = Path(__file__).resolve().parent.parent
                subprocess.Popen([sys.executable, str(project / 'local_bridge.py')], cwd=project,
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
                for attempt in range(15):
                    time.sleep(.3)
                    try:
                        status = request('/status')
                        break
                    except (urllib.error.URLError, TimeoutError):
                        if attempt == 14: raise RuntimeError('The localhost bridge could not start.')
            if not status.get('desktop_run'):
                raise RuntimeError('Restart the older bridge with start_bridge.bat, then click Run again.')
            if not status.get('automated_queue'):
                raise RuntimeError('An older bridge is running. Close its window and restart start_bridge.bat before starting the final queue.')
            if not status.get('clip_titles'):
                raise RuntimeError('An older bridge is running without N01 clip-name support. Close its bridge window, restart start_bridge.bat, then reopen the app. Recover any already-generated clips before continuing.')
            if not status.get('browser_minimized'):
                raise RuntimeError('An older bridge is running without minimized-browser support. Let any active batch finish, then restart the bridge and desktop app before continuing.')
            if not status.get('partial_recovery'):
                raise RuntimeError('Restart the bridge to enable failed-batch continuation and partial-video recovery. Let any active batch finish first.')
            return status
        except Exception:raise

    def next_queue_item(self):
        profiles=chrome_profiles()
        numbers=set()
        for profile in profiles:
            found=re.findall(r'(?<!\d)\d+(?!\d)',profile['name'])
            if len(found)==1:numbers.add(int(found[0]))
        while True:
            try:
                selected=select_next(len(self.queue_payloads),self.queue_cursor.batch_index+1,self.queue_cursor.profile_number,
                    numbers,self.history,self.queue_skip_batches,self.queue_skip_profiles,
                    self.queue_skip_done,self.queue_reuse_profiles,skip_failed=getattr(self,'queue_continue_errors',False))
            except ProfilesExhausted as error:
                self.queue_cursor.pause_reason='profiles'
                self.history.checkpoint(reason='profiles',batch=error.batch,profile=1)
                self.run_events.put(('paused',str(error)));return None
            except ValueError as error:
                self.queue_cursor.pause_reason='error'
                self.run_events.put(('paused',str(error)));return None
            if selected is None:
                self.history.checkpoint(reason='finished',batch=len(self.queue_payloads)+1,profile=1)
                failed=[str(n) for n in range(1,len(self.queue_payloads)+1) if self.history.record(n).get('status') in ('error','partial','review')]
                self.run_events.put(('finished','Queue finished. '+('Batches needing attention: '+', '.join(failed)+'. Open History & recovery for clip details.' if failed else 'All eligible batches are complete.')));return None
            batch_number,profile_number=selected
            self.queue_cursor.batch_index=batch_number-1;self.queue_cursor.profile_number=profile_number
            payload=self.queue_payloads[self.queue_cursor.batch_index]
            if not isinstance(payload,dict):
                if getattr(self,'queue_continue_errors',False):
                    self.history.failure(batch_number,'Image matching failed: '+payload,submitted=False,profile=profile_number)
                    self.run_events.put(('history',''))
                    self.queue_cursor.batch_index+=1
                    continue
                self.queue_cursor.pause_reason='error'
                self.run_events.put(('paused','Next batch has missing or ambiguous images: '+payload));return None
            return payload,choose_profile(profiles,self.queue_cursor.profile_number)

    def continue_queue(self):
        if self.run_busy:return
        if not self.history:
            self.scan(restore=True)
        if not self.history:return
        saved=self.history.queue_state()
        if not saved:
            messagebox.showinfo('No saved queue','Choose your starting batch/profile and click Run.');return
        try:
            if saved.get('reason')=='profiles':
                if local_day()<=self.history.data['cycle_date']:
                    raise ValueError('The available profiles were used today. Continue on a later day after checking that Flow credits have reset.')
                if not messagebox.askyesno('Continue with reset profiles?',
                    f"Resume batch {saved['batch']} from profile 1? Confirm that Flow credits have reset. The queue will remain stopped until you choose Continue and approve the run."):
                    return
                self.resume_next_cycle=True
            self.start_batch.set(str(saved.get('batch',1)))
            self.profile_number.set(str(saved.get('profile',1)))
            self.run_batch_one()
        except Exception as error:messagebox.showerror('Cannot continue',str(error))

    def send_run_command(self,command):
        if command=='pause':
            self.cancel_current_batch=True
            self.stop_after_batch.set()
        run=self.current_run
        if not run:
            if command=='pause':self.stop_requested.set()
            return
        self.approve_button.configure(state='disabled')
        def send():
            try:
                self.bridge_request('/runner/command',dict(token=run['token'],command=command))
                self.run_events.put(('progress','Approval sent; waiting for the extension to acknowledge.' if command=='generate' else 'Pause requested.'))
            except Exception as error:self.run_events.put(('command_error','Command was not accepted: '+str(error)))
        threading.Thread(target=send,daemon=True).start()

    def approve_generation(self):
        if not self.current_run:return
        if messagebox.askyesno('Approve credit-consuming generation?',
            f"Submit batch {self.current_run['batch_number']} in profile {self.current_run['profile_number']}?\n\n"
            'Flow may immediately spend credits. The runner will monitor for errors and download verified finished videos.'):
            self.history.update(self.current_run['batch_number'],status='submitting',submitted=True)
            self.send_run_command('generate')

    def start_generation_queue(self):
        self.run_mode.set('Generate queue')
        self.run_batch_one()

    def show_batch(self, _event=None):
        selection = self.batch_list.curselection()
        if not selection: return
        b = self.batches[selection[0]]
        for item in self.tree.get_children(): self.tree.delete(item)
        rows = batch_assets(b, self.files, scene_number, required_ref_ids, find_matches)
        missing = ambiguous = 0
        for asset, matches in rows:
            if not matches:
                status, tag, name = "MISSING", "missing", "—"
                missing += 1
            elif len(matches) > 1:
                status, tag, name = f"CHOOSE ({len(matches)})", "ambiguous", " | ".join(p.name for p in matches)
                ambiguous += 1
            else:
                status, tag, name = "Matched", "ok", matches[0].name
            self.tree.insert("", "end", values=(asset, name, status), tags=(tag,))
        prompts = []
        prompts.append(norm_spaces(b.get("title")) or "Batch")
        prompts.append("\n--- Batch instructions ---\n" + b.get("info", "").strip())
        for scene in b.get("scenes", []):
            prompts.append("\n--- Scene prompt ---\n" + scene.strip())
        self.prompt_preview.configure(state="normal")
        self.prompt_preview.delete("1.0", "end")
        self.prompt_preview.insert("1.0", "\n".join(prompts).strip())
        self.prompt_preview.configure(state="disabled")
        self.status.set(f"Selected batch: {len(b.get('scenes', []))} scenes • {missing} missing • {ambiguous} ambiguous. "
                        + ("Fix image matches before running." if missing or ambiguous else "Image name checks passed."))
        self.report_rows = rows

    def prepare_batch(self):
        selection = self.batch_list.curselection()
        if not selection:
            messagebox.showwarning("Select batch", "Select a batch first.")
            return
        b = self.batches[selection[0]]
        rows=batch_assets(b,self.files,scene_number,required_ref_ids,find_matches)
        paths=[matches[0] for _,matches in rows if len(matches)==1]
        missing=[f'{name}: {len(matches)} matches' for name,matches in rows if len(matches)!=1]
        if missing:
            messagebox.showerror("Image matches need attention", "\n".join(missing))
            return
        # Original HTML text is preserved; no generated prompt changes.
        payload = {
            "batch_number": selection[0] + 1,
            "project_name": f"Case File 005 - Batch {selection[0]+1:02d}",
            "title": b["title"],
            "prompt": b.get("original_prompt") or (b["info"].strip() + "\n\n" + "\n\n".join(x.strip() for x in b["scenes"])),
            "images": [str(p.resolve()) for p in dict.fromkeys(paths)],
            "image_manifest": [dict(required=name,filename=matches[0].name) for name,matches in rows],
            "image_folder": str(Path(self.image_folder.get()).resolve()),
            "output_folder": str(Path(self.output_folder.get()).resolve()),
            "scenes": b.get("clip_ids") or [f"scene {scene_number(x):02d}" for x in b["scenes"] if scene_number(x) is not None],
        }
        try:
            request = urllib.request.Request("http://127.0.0.1:8765/prepare",
                        data=json.dumps(payload).encode("utf-8"),
                        headers={"Content-Type":"application/json"}, method="POST")
            with urllib.request.urlopen(request, timeout=4) as response:
                result = json.loads(response.read())
            if not result.get("ok"): raise RuntimeError(str(result))
        except Exception as e:
            messagebox.showerror("Local bridge unavailable",
                "Start start_bridge.bat from the project folder first.\n\n" + str(e))
            return
        messagebox.showinfo("Batch staged",
            f"Batch {selection[0]+1} staged with {len(payload['images'])} unique images.\n\n"
            "In the Chrome extension: create a project, open Agent, apply settings, then click "
            "Upload and attach staged images. Verify the result before pasting the batch.\n\n"
            "Nothing will be submitted or generated.")

    def save_and_report(self):
        try:
            self.save_config()
            self.status.set("Settings and prompt draft saved.")
        except Exception as e:
            messagebox.showerror("Could not save settings", str(e))

if __name__ == "__main__":
    try:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass
    App().mainloop()

