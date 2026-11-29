// Runs in Chrome's isolated extension world. Only settings controls are clicked.
globalThis.flowBatchApplySettings = async function (options = {}) {
  const expected = {
    confirmation: "Never",
    imageAspect: "16:9", imageCount: "x1", imageModel: "Nano Banana 2.1",
    videoAspect: "16:9", videoCount: "x1", videoModel: options.videoModel?.replace(/\s+/g, " ").trim() || "Omni 1.1 Flash"
  };
  const changed = [];
  let saved = false;
  const pause = () => new Promise(resolve => setTimeout(resolve, 100));
  const visible = e => {
    const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    return r.width > 0 && r.height > 0 && s.display !== "none" && s.visibility !== "hidden";
  };
  const text = e => {
    // Material icons are text ligatures (e.g. crop_16_9), but are hidden from
    // accessibility. Do not include them in option names such as "16:9".
    const copy = e.cloneNode ? e.cloneNode(true) : e;
    if (copy !== e) copy.querySelectorAll('[aria-hidden="true"],mat-icon').forEach(icon => icon.remove());
    return (copy.textContent || copy.innerText || "").replace(/\s+/g, " ").trim();
  };
  const labelledBy = e => (e.getAttribute("aria-labelledby") || "").split(/\s+/)
    .filter(Boolean).map(id => document.getElementById(id)).filter(Boolean).map(text).join(" ");
  const legend = e => e.tagName === "FIELDSET" ?
    [...e.children].filter(child => child.tagName === "LEGEND").map(text).join(" ") : "";
  const name = e => (e.getAttribute("aria-label") || labelledBy(e) || legend(e) || e.getAttribute("title") || text(e)).trim();
  const buttons = root => [...root.querySelectorAll('button,[role="button"]')].filter(visible);
  const unique = (nodes, description) => {
    if (nodes.length !== 1) throw Error(`${description}: expected one control, found ${nodes.length}.`);
    return nodes[0];
  };
  const click = e => {
    if (e.disabled || e.getAttribute("aria-disabled") === "true") throw Error(`Disabled control: ${name(e)}`);
    e.click();
  };
  async function waitFor(read, description) {
    for (let i = 0; i < 35; i++) {
      const value = read();
      if (value) return value;
      await pause();
    }
    throw Error(`Timed out waiting for ${description}.`);
  }
  function settingsPanel() {
    const defaults=buttons(document).filter(e=>name(e).startsWith('Image defaults')||text(e).startsWith('Image defaults'));
    if(defaults.length===1){
      for(let p=defaults[0].parentElement;p&&p!==document.body;p=p.parentElement){
        const controls=buttons(p);
        if(controls.some(e=>name(e).startsWith('Video defaults')||text(e).startsWith('Video defaults'))&&controls.some(e=>name(e)==='Back'))return p;
      }
    }
    const headings = [...document.querySelectorAll('h1,h2,h3,h4,h5,h6,[role="heading"]')]
      .filter(e => visible(e) && text(e) === "Agent settings");
    if (headings.length !== 1) return null;
    for (let p = headings[0].parentElement; p && p !== document.body; p = p.parentElement) {
      if (buttons(p).filter(e => name(e) === "Video generation default model").length === 1 &&
          buttons(p).filter(e => name(e) === "Save").length === 1) return p;
      if (buttons(p).some(e => name(e).startsWith('Image defaults')) &&
          buttons(p).some(e => name(e).startsWith('Video defaults'))) return p;
    }
    return null;
  }
  async function openSettings() {
    if (settingsPanel()) return settingsPanel();
    const headerSettings=buttons(document).filter(e=>name(e)==='Agent settings');
    if(headerSettings.length===1){
      click(headerSettings[0]);
      return waitFor(settingsPanel,'Agent settings panel');
    }
    const instructions = unique(buttons(document).filter(e => name(e) === "Agent instructions"),
      "Agent instructions (open the Agent panel first)");
    let p = instructions.parentElement;
    for (let depth = 0; p && depth < 6; depth++, p = p.parentElement) {
      const controls = buttons(p).filter(e => name(e) === "Settings");
      if (controls.length === 1) {
        click(controls[0]);
        return waitFor(settingsPanel, "Agent settings panel");
      }
    }
    throw Error("Could not uniquely locate the Agent composer Settings button.");
  }
  function group(label) {
    // Accessible groups may be native fieldsets or labelled containers with
    // no explicit role. Their nested Material radiogroup has no group name.
    return unique([...settingsPanel().querySelectorAll('fieldset,[aria-label],[aria-labelledby],[role="group"],[role="radiogroup"]')]
      .filter(e => name(e) === label), label);
  }
  function radios(root) {
    // Material radios can have a role on both wrapper and native input.
    const inputs = [...root.querySelectorAll('input[type="radio"]')];
    return inputs.length ? inputs : [...root.querySelectorAll('[role="radio"]')];
  }
  const radioName = e => (e.getAttribute("aria-label") || labelledBy(e) ||
    [...(e.labels || [])].map(text).join(" ") ||
    text(e.closest('mat-radio-button,mat-button-toggle') || e)).replace(/\s+/g, " ").trim();
  const selected = e => e.checked === true || e.getAttribute("aria-checked") === "true" ||
    e.getAttribute("aria-pressed") === "true";
  function option(label, value) {
    return unique(radios(group(label)).filter(e => {
      const n = radioName(e);
      return n === value || (label === "Confirm before generating" &&
        (n.startsWith(value + " ") || n.startsWith(value + "Agent will ")));
    }), `${label}: ${value}`);
  }
  async function setRadio(label, value) {
    if (!selected(option(label, value))) {
      click(option(label, value)); changed.push(`${label}: ${value}`);
      await waitFor(() => selected(option(label, value)), label);
    }
  }
  const modelButton = label => unique(buttons(settingsPanel()).filter(e => name(e) === label), label);
  // Flow can render a decorative emoji as literal text beside a model name.
  const modelName = value => value
    .replace(/^[\p{S}\p{M}\u200d\s]+/u, '')
    .replace(/\s*Leaving\s+(?:(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\s+\d{1,2}|\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec))$/i, '')
    .trim().toLowerCase();
  const modelMatches = (label, value) => modelName(text(modelButton(label))) === modelName(value);
  async function setModel(label, value) {
    if (modelMatches(label, value)) return;
    click(modelButton(label));
    const menuControls = () => [...document.querySelectorAll('[role="option"],[role="menuitem"],[role="menuitemradio"],button')]
      .filter(e => visible(e) && e !== modelButton(label));
    let choice;
    try {
      choice = await waitFor(() => {
        const candidates = menuControls().filter(e => modelName(text(e)) === modelName(value));
        return candidates.length === 1 ? candidates[0] : null;
      }, value + " model option");
    } catch (error) {
      const labels = menuControls().map(text).filter(t => /^(?:[\p{S}\p{M}\s]*)(?:Omni|Veo|Nano Banana)\b/iu.test(t));
      const visibleModels = [...new Set(labels)].slice(0, 12).join(', ');
      throw Error(`${error.message}. Visible model labels: ${visibleModels || 'none detected'}`);
    }
    click(choice); changed.push(`${label}: ${value}`);
    await waitFor(() => modelMatches(label, value), label);
  }
  const radioSettings = [
    ["Confirm before generating", expected.confirmation],
    ["Image generation default aspect ratio", expected.imageAspect],
    ["Image generation default output count", expected.imageCount],
    ["Video generation default aspect ratio", expected.videoAspect],
    ["Video generation default output count", expected.videoCount]
  ];
  function verify() {
    return radioSettings.every(([label, value]) => selected(option(label, value))) &&
      modelMatches("Image generation default model", expected.imageModel) &&
      modelMatches("Video generation default model", expected.videoModel);
  }
  function defaultsPanel(title) {
    const headings=[...document.querySelectorAll('h1,h2,h3,h4,h5,h6,[role="heading"]')].filter(e=>visible(e)&&text(e)===title);
    if(headings.length!==1)return null;
    for(let p=headings[0].parentElement;p&&p!==document.body;p=p.parentElement){
      if(radios(p).length>=3&&buttons(p).some(e=>name(e)==='Back'))return p;
    }
    return null;
  }
  function defaultsOption(title,label,value) {
    const panel=defaultsPanel(title);
    if(!panel)throw Error(title+' page is unavailable');
    const groups=[...panel.querySelectorAll('fieldset,[aria-label],[aria-labelledby],[role="group"],[role="radiogroup"]')].filter(e=>name(e)===label&&radios(e).length);
    const root=unique(groups,label+' group');
    return unique(radios(root).filter(e=>modelName(radioName(e))===modelName(value)),title+' '+label+': '+value);
  }
  async function visitDefaults(title,model,apply) {
    click(unique(buttons(settingsPanel()).filter(e=>name(e).startsWith(title)),title));
    await waitFor(()=>defaultsPanel(title),title);
    const values=[['Model',model],['Aspect ratio','16:9'],['Number of outputs','x1']];
    for(const [label,value] of values){
      const control=defaultsOption(title,label,value);
      if(apply&&!selected(control)){
        click(control);changed.push(`${title} ${label}: ${value}`);
        await waitFor(()=>selected(defaultsOption(title,label,value)),title+' '+label);
      }
      if(!selected(defaultsOption(title,label,value)))throw Error(title+' did not persist '+label+': '+value);
    }
    click(unique(buttons(defaultsPanel(title)).filter(e=>name(e)==='Back'),'Back from '+title));
    await waitFor(settingsPanel,'Agent settings after '+title);
  }
  try {
    if (!location.pathname.startsWith("/project/")) throw Error("Open a Flow project first.");
    await openSettings();
    if(buttons(settingsPanel()).some(e=>name(e).startsWith('Video defaults'))){
      await setRadio('Confirm before generating',expected.confirmation);
      await visitDefaults('Image defaults',expected.imageModel,true);
      await visitDefaults('Video defaults',expected.videoModel,true);
      click(unique(buttons(settingsPanel()).filter(e=>name(e)==='Back'),'Back to Agent composer'));
      await waitFor(()=>!settingsPanel(),'Agent composer');
      await openSettings();
      if(!selected(option('Confirm before generating',expected.confirmation)))throw Error('Confirmation setting did not persist');
      await visitDefaults('Image defaults',expected.imageModel,false);
      await visitDefaults('Video defaults',expected.videoModel,false);
      saved=true;
      if(options.returnToComposer){
        click(unique(buttons(settingsPanel()).filter(e=>name(e)==='Back'),'Back to Agent composer'));
        await waitFor(()=>!settingsPanel(),'Agent composer');
      }
      return {ok:true,saved:true,settingsVerified:true,expected,changed,composerReady:!!options.returnToComposer};
    }
    // Resolve every required control before making any edits.
    radioSettings.forEach(([label, value]) => option(label, value));
    modelButton("Image generation default model"); modelButton("Video generation default model");
    for (const [label, value] of radioSettings) await setRadio(label, value);
    await setModel("Image generation default model", expected.imageModel);
    await setModel("Video generation default model", expected.videoModel);
    if (!verify()) throw Error("Settings did not match before saving.");
    click(unique(buttons(settingsPanel()).filter(e => name(e) === "Save"), "Save settings"));
    await waitFor(() => !settingsPanel(), "settings to close after saving");
    saved = true;
    await openSettings();
    if (!verify()) throw Error("Saved settings did not match after reopening.");
    if (options.returnToComposer) {
      click(unique(buttons(settingsPanel()).filter(e => name(e) === "Back"), "Back to Agent composer"));
      await waitFor(() => !settingsPanel(), "Agent composer after verified settings");
    }
    return {ok: true, saved: true, settingsVerified: true, expected, changed,
      composerReady: !!options.returnToComposer,
      message: "Saved and verified settings. Nothing submitted or generated. Flow confirmation is Never; sending a prompt may spend credits automatically."};
  } catch (error) {
    const panel = settingsPanel();
    const groups = panel ? [...panel.querySelectorAll('fieldset,[aria-label],[aria-labelledby],[role="group"],[role="radiogroup"]')]
      .filter(e => radios(e).length > 0).slice(0,20).map(e => ({
        tag: e.tagName, role: e.getAttribute("role"), name: name(e),
        options: radios(e).map(r => ({name: radioName(r), selected: selected(r)}))
      })) : [];
    return {ok: false, saved, settingsVerified: false, expected, changed, error: String(error),
      groups, visibleHeadings:[...document.querySelectorAll('h1,h2,h3,h4,h5,h6,[role="heading"]')].filter(visible).map(e=>({tag:e.tagName,text:text(e)})), visibleButtons:buttons(document).map(name).filter(n=>/defaults|settings|Back/i.test(n)),
      message: changed.length || saved ?
        "Stopped. Some settings may have changed; review Agent settings. Nothing submitted or generated." :
        "Stopped before changing any options. Nothing saved, submitted, or generated."};
  }
};
