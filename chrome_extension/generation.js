// Only start() spends credits. It requires a separate, one-use desktop approval.
globalThis.flowGeneration = async function(action, payload={}) {
 const visible=e=>{const r=e.getBoundingClientRect(),s=getComputedStyle(e);return r.width>0&&r.height>0&&s.visibility!=='hidden'&&s.display!=='none';};
 const text=e=>{const copy=e.cloneNode(true);copy.querySelectorAll('mat-icon,[aria-hidden="true"]').forEach(n=>n.remove());return (copy.textContent||'').replace(/\s+/g,' ').trim();};
 const name=e=>e.getAttribute('aria-label')||e.getAttribute('title')||text(e);
 const id=src=>{try{return new URL(src,location.href).pathname.split('/').pop();}catch{return null;}};
 const ingredientId=img=>{
  const bound=(payload.mediaBindings||[]).filter(binding=>binding.attachmentSource===(img.currentSrc||img.src));
  if(bound.length===1)return bound[0].mediaId;
  const explicit=img.getAttribute('data-media-id');
  if(payload.mediaIds.includes(explicit))return explicit;
  const source=decodeURIComponent(img.currentSrc||img.src||'');
  const tokens=source.split(/[/?&#=]/);
  const matches=payload.mediaIds.filter(value=>tokens.includes(value));
  return matches.length===1?matches[0]:id(source);
 };
 const unique=(nodes,label)=>{if(nodes.length!==1)throw Error(label+': found '+nodes.length);return nodes[0];};
 const hiddenIngredientCount=root=>{
  const summary=root.querySelector('[aria-label="More media references"]');
  const match=summary&&text(summary).match(/^\+(\d+)$/);
  return match?Number(match[1]):0;
 };
 const attachmentsMatch=(root,attached)=>{
  if(new Set(attached).size!==attached.length||attached.some(value=>!payload.mediaIds.includes(value)))return false;
  if(attached.length===payload.mediaIds.length)return true;
  const hidden=hiddenIngredientCount(root);
  const bindings=payload.mediaBindings||[];
  return hidden>0&&attached.length+hidden===payload.mediaIds.length&&payload.mediaIds.every(value=>bindings.some(binding=>binding.mediaId===value&&binding.attachmentSource));
 };
 const errors=()=>{
  const alerts=[...document.querySelectorAll('[role="alert"],[role="status"],[aria-live]')].filter(visible).map(text)
   .filter(t=>t.length<3000&&/error|failed|violation|violat|blocked|safety|policy|unable|quota|rate limit|try again/i.test(t));
  const messages=[...document.querySelectorAll('p,li')].filter(e=>visible(e)&&!e.closest('[contenteditable="true"],textarea'))
   .map(text).filter(t=>t.length<2000&&(/^(sorry\b|unfortunately\b|i (?:can(?:not|'t)|could(?:n't| not)|am unable)|generation (?:failed|error)|something went wrong|an error occurred|this (?:request|content|prompt) (?:violates|is not allowed|was blocked))/i.test(t)||/\bgeneration has stopped\b|\b(?:stills?|references?|images?)\b.{0,100}\b(?:not found|could not be found|missing)\b/i.test(t)));
  return [...new Set([...alerts,...messages])];
 };
 if(action==='start') {
  if(globalThis.flowGenerationContext?.submitted)throw Error('A submission was already attempted in this page. Manual inspection required.');
  if(location.href!==payload.projectUrl||!location.pathname.startsWith('/project/'))throw Error('Project changed before submission.');
  const editor=unique([...document.querySelectorAll('textarea,[contenteditable="true"],[role="textbox"]')]
   .filter(e=>visible(e)&&e.getBoundingClientRect().left>innerWidth*.56&&/what do you want to create/i.test(e.getAttribute('placeholder')||e.getAttribute('aria-label')||e.getAttribute('data-placeholder')||'')),'Agent prompt');
  // Flow re-renders contenteditable paragraph separators after the paste event.
  // Accept whitespace normalization only; all words and punctuation must match.
  const normalizePrompt=value=>String(value??'').replace(/\s+/g,' ').trim();
  if(normalizePrompt(editor.value??editor.innerText??editor.textContent)!==normalizePrompt(payload.prompt))throw Error('Original prompt changed. Refusing submission.');
  if(payload.requireImageMap){
   const map=payload.prompt.match(/VERIFIED IMAGE MAP\n([\s\S]*?)\nEND IMAGE MAP/);
   if(!map)throw Error('The verified image map is missing. Nothing was submitted.');
   const rows=map[1].split('\n').filter(line=>line.startsWith('{')).map(line=>JSON.parse(line));
   if(!rows.length||rows.some(row=>!row.required||!row.filename||!Number.isInteger(row.attachmentNumber)||row.attachmentNumber<1||!payload.mediaIds.includes(row.mediaId))||payload.mediaIds.some(value=>!rows.some(row=>row.mediaId===value)))throw Error('The verified image map does not match every attachment. Nothing was submitted.');
  }
  let root=editor.parentElement;
  while(root&&root!==document.body){
   const hasSubmit=root.querySelector('button[aria-label="Start generation"]');
   const ingredients=[...root.querySelectorAll('img[alt="Ingredient image"]')].filter(visible);
   if(hasSubmit&&ingredients.length+hiddenIngredientCount(root)>=payload.mediaIds.length)break;
   root=root.parentElement;
  }
  if(!root||root===document.body)throw Error('Agent Start generation button not uniquely scoped.');
  const attached=[...root.querySelectorAll('img[alt="Ingredient image"]')].filter(visible).map(ingredientId);
  if(!attachmentsMatch(root,attached))throw Error('Attachments changed before submission.');
  const button=unique([...root.querySelectorAll('button,[role="button"]')].filter(e=>visible(e)&&name(e)==='Start generation'),'Start generation');
  const readyDeadline=Date.now()+20000;
  while(button.disabled||button.getAttribute('aria-disabled')==='true'){
   if(Date.now()>=readyDeadline)throw Error('Start generation stayed disabled for 20 seconds. Nothing was submitted.');
   await new Promise(resolve=>setTimeout(resolve,250));
  }
  if(button.isConnected===false||editor.isConnected===false||location.href!==payload.projectUrl)throw Error('Composer changed while waiting for Submit. Nothing was submitted.');
  if(normalizePrompt(editor.value??editor.innerText??editor.textContent)!==normalizePrompt(payload.prompt))throw Error('Prompt changed while waiting for Submit. Nothing was submitted.');
  const currentAttached=[...root.querySelectorAll('img[alt="Ingredient image"]')].filter(visible).map(ingredientId);
  if(!attachmentsMatch(root,currentAttached))throw Error('Attachments changed while waiting for Submit. Nothing was submitted.');
  if(document.elementFromPoint){
   button.scrollIntoView({block:'nearest'});
   const bounds=button.getBoundingClientRect();
   const top=document.elementFromPoint(bounds.left+bounds.width/2,bounds.top+bounds.height/2);
   if(!top||!(top===button||button.contains(top))){
    const dialog=top?.closest('[role="dialog"],[role="alertdialog"],dialog');
    throw Error('Submit is covered by '+(dialog?text(dialog).slice(0,250):'another panel or popup')+'. Close it and review the batch before restarting. Nothing was submitted.');
   }
  }
  globalThis.flowGenerationContext={url:location.href,submitted:true,started:Date.now(),prompt:normalizePrompt(payload.prompt),baselineErrors:errors(),baselineVideoIds:[]};
  button.click();
  return {ok:true,submitted:true,context:globalThis.flowGenerationContext};
 }
 if(action==='inspect')return {errors:errors(),tiles:[...document.querySelectorAll('flow-grid-tile-container[aria-label]')].map(e=>({name:name(e),html:e.outerHTML.slice(0,600)}))};
 const context=payload.context || globalThis.flowGenerationContext;
 const project=context && new URL(context.url);
 if(!project||!project.pathname.startsWith('/project/')||location.origin!==project.origin||location.pathname!==project.pathname)throw Error('Generation project changed or monitoring state was lost. Do not resubmit automatically.');
 const videoCards=[...document.querySelectorAll('flow-grid-tile-container[aria-label]')].filter(e=>
  e.querySelector('video,flow-video-tile')||e.querySelector('button[aria-label*="Play"]')||/\.mp4$/i.test(name(e)));
 const videos=videoCards.map(card=>{
  const video=card.querySelector('video');
  const source=video?.currentSrc||video?.src||card.querySelector('source[src]')?.src||'';
  const mediaId=video?.getAttribute('data-media-id')||card.querySelector('[data-media-id]')?.getAttribute('data-media-id')||name(card).replace(/\s+/g,'_');
  const pending=!!card.querySelector('[role="progressbar"],mat-progress-spinner')||/\b\d{1,2}%|generating|queued|processing/i.test(text(card));
  // Finished cards may expose only a thumbnail until hovered. Export through
  // Flow's menu rather than treating an unloaded playback URL as unfinished.
  const finished=!!source||!!card.querySelector('img[alt="Generated video thumbnail"]');
  return {title:name(card),mediaId,url:source,ready:!!mediaId&&finished&&!pending&&!video?.error,
   error:video?.error?.message||(/failed|violation|blocked/i.test(text(card))?text(card):null)};
 });
 const editors=[...document.querySelectorAll('textarea,[contenteditable="true"],[role="textbox"]')]
  .filter(e=>visible(e)&&/what do you want to create/i.test(e.getAttribute('placeholder')||e.getAttribute('aria-label')||e.getAttribute('data-placeholder')||''));
 const promptStillPresent=!!context.prompt&&editors.some(e=>String(e.value??e.innerText??e.textContent??'').replace(/\s+/g,' ').trim()===context.prompt);
 return {ok:true,submissionPending:promptStillPresent&&videos.length===0,elapsedSeconds:Math.round((Date.now()-context.started)/1000),
  errors:[...errors().filter(e=>!context.baselineErrors.includes(e)),...videos.map(v=>v.error).filter(Boolean)],videos};
};
