globalThis.flowBatchMedia = async function (action, payload = {}) {
  const visible = e => {const r=e.getBoundingClientRect(),s=getComputedStyle(e);return r.width>0&&r.height>0&&s.display!=="none"&&s.visibility!=="hidden";};
  const name = e => {
    const label=e.getAttribute('aria-label')||e.getAttribute('title');if(label)return label.trim();
    const copy=e.cloneNode(true);copy.querySelectorAll('mat-icon,[aria-hidden="true"]').forEach(icon=>icon.remove());
    return (copy.textContent||'').replace(/\s+/g,' ').trim();
  };
  const buttons = root => [...root.querySelectorAll('button,[role="button"]')].filter(visible);
  const unique = (nodes, label) => {if(nodes.length!==1)throw Error(label+': expected one control, found '+nodes.length);return nodes[0];};
  const pause = ms => new Promise(resolve=>setTimeout(resolve,ms));
  const mediaId = src => {try{return new URL(src,location.href).pathname.split('/').pop();}catch{return null;}};
  function composer() {
    const field=unique([...document.querySelectorAll('textarea,[contenteditable="true"],[role="textbox"]')].filter(e=>visible(e)&&e.getBoundingClientRect().left>innerWidth*.56&&/what do you want to create/i.test(e.getAttribute('placeholder')||e.getAttribute('aria-label')||e.getAttribute('data-placeholder')||'')),'Right-side Agent composer');
    for(let p=field.parentElement;p&&p!==document.body;p=p.parentElement){
      if(buttons(p).some(e=>name(e)==='Add ingredients to the prompt box'))return {field,root:p};
    }
    throw Error('Agent composer controls not found');
  }
  function tiles() {return [...document.querySelectorAll('flow-grid-tile-container[aria-label]')];}
  function scan() {
    const ctx=globalThis.flowBatchMediaContext;
    const c=composer();
    if((c.field.value??c.field.textContent)!==ctx.prompt)throw Error('Prompt changed during image preparation. Stopped.');
    const records=ctx.assets.map(asset=>{
      const matches=tiles().filter(e=>name(e)===asset.name);
      if(matches.length>1)throw Error('Duplicate library filename: '+asset.name);
      const img=matches[0]?.querySelector('img[data-media-id]');
      const id=img?.getAttribute('data-media-id');
      const tileText=matches[0]?.textContent||'';
      if(/upload failed|failed to upload|upload error/i.test(tileText))throw Error('Upload failed: '+asset.name);
      return {name:asset.name,id,attachmentSource:ctx.attachmentSources?.[id]||(img?.currentSrc||img?.src),exists:matches.length===1,ready:!!id&&img.complete&&img.naturalWidth>0};
    });
    const expectedIds=new Set(records.map(r=>r.id).filter(Boolean));
    const ingredientImgs=[...c.root.querySelectorAll('img[alt="Ingredient image"]')].filter(visible);
    const attached=ingredientImgs.map(e=>{
      const bound=records.filter(record=>record.attachmentSource===(e.currentSrc||e.src));
      if(bound.length===1)return bound[0].id;
      const explicit=e.getAttribute('data-media-id');
      if(expectedIds.has(explicit))return explicit;
      const source=decodeURIComponent(e.currentSrc||e.src||'');
      const tokens=source.split(/[/?&#=]/);
      const matches=[...expectedIds].filter(id=>tokens.includes(id));
      return matches.length===1?matches[0]:mediaId(source);
    });
    if(attached.some(id=>!expectedIds.has(id)))throw Error('Agent has an unrelated or unidentified attachment. Use a fresh Agent prompt.');
    if(new Set(attached).size!==attached.length)throw Error('Duplicate Agent attachment detected.');
    return {records,attached,verified:records.every(r=>r.ready&&attached.includes(r.id))&&attached.length===records.length,
      promptUnchanged:true};
  }
  if(action==='init') {
    if(!location.pathname.startsWith('/project/'))throw Error('Open a new Flow project first.');
    if(location.href!==payload.projectUrl)throw Error('Flow project changed before image preparation.');
    if(!Array.isArray(payload.assets)||!payload.assets.length)throw Error('No staged images.');
    if(new Set(payload.assets.map(a=>a.name)).size!==payload.assets.length)throw Error('Duplicate staged filenames.');
    const c=composer();
    globalThis.flowBatchMediaContext={url:location.href,assets:payload.assets,prompt:c.field.value??c.field.textContent};
    return scan();
  }
  {
    if(!globalThis.flowBatchMediaContext||location.href!==globalThis.flowBatchMediaContext.url)throw Error('Project changed during image preparation.');
    if(action==='scan')return scan();
    if(action==='openPicker') {
      if(!buttons(document).some(e=>name(e)==='Upload media')){
        unique(buttons(composer().root).filter(e=>name(e)==='Add ingredients to the prompt box'),'Add ingredients').click();
        await pause(300);
      }
      unique(buttons(document).filter(e=>name(e)==='Upload media'),'Upload media');
      return {ok:true};
    }
    if(action==='closePicker') {
      if(buttons(document).some(e=>name(e)==='Upload media')){
        unique(buttons(composer().root).filter(e=>name(e)==='Add ingredients to the prompt box'),'Close ingredient picker').click();
        await pause(300);
      }
      return scan();
    }
    if(action==='attach') {
      const status=scan();
      const record=unique(status.records.filter(r=>r.name===payload.name),'Staged image');
      if(!record.ready)throw Error('Image upload is not complete: '+payload.name);
      if(status.attached.includes(record.id))return status;
      if(!buttons(document).some(e=>name(e)==='Upload media')) {
        unique(buttons(composer().root).filter(e=>name(e)==='Add ingredients to the prompt box'),'Add ingredients').click();
        await pause(300);
      }
      const options=[...document.querySelectorAll('[role="option"]')].filter(visible).filter(e=>{
        const label=name(e);return label===payload.name||label===payload.name+'Image'||label.startsWith(payload.name+' ')||label.startsWith(payload.name+'\n');
      });
      unique(options,'Exact filename '+payload.name).click();
      for(let i=0;i<30;i++){
        const preview=[...document.querySelectorAll('img')].filter(e=>visible(e)&&e.alt==='Preview of '+payload.name);
        // Picker previews may use a transformed URL rather than the library ID.
        // The attached ingredient is still checked against record.id below.
        if(preview.length===1&&preview[0].complete&&preview[0].naturalWidth>0)break;
        if(i===29)throw Error('Could not verify picker preview: '+payload.name);
        await pause(100);
      }
      const add=unique(buttons(document).filter(e=>name(e)==='Add to prompt'),'Add to prompt');
      if(add.disabled)throw Error('Add to prompt is disabled');
      const before=[...composer().root.querySelectorAll('img[alt="Ingredient image"]')].filter(visible).map(img=>img.currentSrc||img.src);
      add.click();
      for(let i=0;i<30;i++){
        await pause(100);
        const ingredients=[...composer().root.querySelectorAll('img[alt="Ingredient image"]')].filter(visible);
        const added=ingredients.filter(img=>!before.includes(img.currentSrc||img.src));
        if(ingredients.length===before.length+1&&added.length===1&&(!added[0].complete||!added[0].naturalWidth))continue;
        if(ingredients.length===before.length+1&&added.length===1&&added[0].complete&&added[0].naturalWidth>0){
          // Associate the single newly attached image with the exact filename
          // selected and previewed above, even if Flow assigns a new URL/ID.
          const ctx=globalThis.flowBatchMediaContext;
          ctx.attachmentSources ||= {};
          ctx.attachmentSources[record.id]=added[0].currentSrc||added[0].src;
        }
        const next=scan();if(next.attached.includes(record.id))return next;
      }
      throw Error('Attachment did not appear: '+payload.name);
    }
    throw Error('Unknown media action: '+action);
  }
};
