importScripts('desktop_run.js');
let mediaOperation={busy:false};
async function api(path,options={}){const r=await fetch("http://127.0.0.1:8765"+path,{cache:"no-store",...options});const data=await r.json();if(!r.ok)throw Error(data.error||("Bridge HTTP "+r.status));return data;}
async function uploadThroughFlow(payload){
 try{
 if(location.href!==payload.projectUrl)throw Error('Flow project changed before upload.');
 const files=[];
 for(const asset of payload.files){
  const bytes=Uint8Array.from(atob(asset.data),c=>c.charCodeAt(0));
  const digest=[...new Uint8Array(await crypto.subtle.digest('SHA-256',bytes))].map(b=>b.toString(16).padStart(2,'0')).join('');
  if(bytes.length!==asset.size||digest!==asset.sha256)throw Error('Image data verification failed: '+asset.name);
  files.push(new File([bytes],asset.name,{type:asset.mime}));
 }
 const controlName=e=>{
  const label=e.getAttribute('aria-label')||e.getAttribute('title');if(label)return label.trim();
  const copy=e.cloneNode?e.cloneNode(true):e;
  if(copy!==e)copy.querySelectorAll('mat-icon,[aria-hidden="true"]').forEach(icon=>icon.remove());
  return (copy.textContent||copy.innerText||'').replace(/\s+/g,' ').trim();
 };
 const buttons=[...document.querySelectorAll('button,[role="button"]')].filter(e=>controlName(e)==='Upload media'&&e.getBoundingClientRect().width>0);
 if(buttons.length!==1)throw Error('Open the Agent ingredient picker before uploading.');
 if(location.href!==payload.projectUrl)throw Error('Flow project changed while reading image data.');
 // Flow creates a detached file input when Upload media is clicked. Supply
 // the staged File objects to that input and fire its normal change handler.
 // Restore the prototype immediately; no native chooser or server API is used.
 const original=HTMLInputElement.prototype.click;
 let captured=false;
 let failure=null;
 let inputInfo=null;
 HTMLInputElement.prototype.click=function(...args){
  if(this.type!=='file'||captured)return original.apply(this,args);
  captured=true;
  HTMLInputElement.prototype.click=original;
  try{
   if(!this.multiple&&files.length>1)throw Error('Flow file input does not support multiple images.');
   const transfer=new DataTransfer();files.forEach(file=>transfer.items.add(file));
   const input=this;
   // Native selection completes after Upload media's click handler returns;
   // Flow may install its listener after calling input.click().
   setTimeout(()=>{
    try{
     input.files=transfer.files;
     inputInfo={accept:input.accept,multiple:input.multiple,selected:input.files.length,hasChangeHandler:!!input.onchange,hasInputHandler:!!input.oninput};
     input.dispatchEvent(new Event('input',{bubbles:true}));input.dispatchEvent(new Event('change',{bubbles:true}));
    }
    catch(error){failure=String(error);}
   },100);
  }catch(error){failure=String(error);}
 };
 try{
  buttons[0].click();
  for(let i=0;i<20&&!captured;i++)await new Promise(r=>setTimeout(r,100));
 }finally{HTMLInputElement.prototype.click=original;}
 await new Promise(r=>setTimeout(r,200));
 if(failure)throw Error(failure);
 if(!captured)throw Error('Flow upload control changed. No files were supplied.');
 return {ok:true,supplied:files.map(f=>f.name),inputInfo};
 }catch(error){return {ok:false,error:String(error)};}
}
async function runMedia(tab,batch){
 if(!batch.batch_id||!batch.assets?.length)throw Error('Restart start_bridge.bat and prepare the selected batch again to enable image uploading.');
 const projectUrl=tab.url;
 const step=async(action,payload={})=>{
  const result=await chrome.scripting.executeScript({target:{tabId:tab.id},func:async(a,p)=>{
   try{return {value:await globalThis.flowBatchMedia(a,p)};}catch(error){return {error:String(error)};}
  },args:[action,payload]});
  const response=result[0]?.result;
  if(!response||response.error)throw Error(response?.error||('No result from media step '+action));
  return response.value;
 };
 const sameBatch=async()=>{if((await api('/batch')).batch_id!==batch.batch_id)throw Error('Staged batch changed. Stopped before the next action.');};
 await chrome.scripting.executeScript({target:{tabId:tab.id},files:['agent_media.js']});
 let status=await step('init',{assets:batch.assets,projectUrl});
 mediaOperation={busy:true,batch:batch.batch_number,phase:'Checking existing uploads',total:batch.assets.length};
 const missing=status.records.filter(r=>!r.exists);
 if(missing.length){
  const files=[];
  for(const record of missing){
   await sameBatch();
   const asset=batch.assets.find(a=>a.name===record.name);
   mediaOperation.phase='Reading '+record.name;
   files.push(await api('/asset/'+batch.batch_id+'/'+asset.index));
  }
  await sameBatch();
  await step('openPicker');
  mediaOperation.phase='Uploading '+files.length+' images';
  const uploaded=await chrome.scripting.executeScript({target:{tabId:tab.id},world:'MAIN',func:uploadThroughFlow,args:[{projectUrl,files}]});
  mediaOperation.uploadResult=uploaded[0].result;
  if(!mediaOperation.uploadResult?.ok)throw Error(mediaOperation.uploadResult?.error||'Chrome did not return an upload result.');
 }
 const deadline=Date.now()+180000;
 do{
  await sameBatch();
  status=await step('scan');
  const ready=status.records.filter(r=>r.ready).length;
  mediaOperation.phase='Verifying uploads '+ready+'/'+batch.assets.length;
  if(ready===batch.assets.length)break;
  if(missing.length&&Date.now()>deadline-150000&&!status.records.some(r=>r.exists))throw Error('Flow did not register the selected files. '+JSON.stringify(mediaOperation.uploadResult));
  if(Date.now()>deadline)throw Error('Upload processing timed out. Inspect Flow for upload errors; retry reuses existing files.');
  await new Promise(r=>setTimeout(r,1000));
 }while(true);
 await step('closePicker');
 for(const asset of batch.assets){
  await sameBatch();mediaOperation.phase='Attaching '+asset.name;
  status=await step('attach',{name:asset.name});
 }
 status=await step('scan');
 if(!status.verified)throw Error('The final attachment check did not match every staged image.');
 return {ok:true,batch:batch.batch_number,uploaded:missing.length,reused:batch.assets.length-missing.length,
  attached:status.attached.length,attachmentsVerified:true,promptUnchanged:status.promptUnchanged,
  attachmentOrder:status.attached,
  files:status.records.map(r=>({name:r.name,mediaId:r.id,attachmentSource:r.attachmentSource,uploaded:r.ready,attached:status.attached.includes(r.id)})),
  message:'All staged images uploaded and attached. Prompt unchanged. Nothing submitted or generated.'};
}
async function flowTab(){const tabs=await chrome.tabs.query({url:"https://flow.google.com/*"});if(tabs.length!==1)throw Error("Keep exactly one Flow tab open in this Chrome profile.");return tabs[0]}
async function handleMessage(m,sender={},internal=false){
if(m.type==='desktop_bootstrap'){
 // Acknowledge only once the bridge has claimed this run. Early validation or
 // connection failures must reach the launch page instead of disappearing.
 return await new Promise((resolve,reject)=>{
  let claimed=false;
  runDesktop(m.token,sender,({reloadExtension=false}={})=>{
   claimed=true;
   resolve({ok:true,started:!reloadExtension,reloadExtension});
   if(reloadExtension)setTimeout(()=>chrome.runtime.reload(),500);
  })
   .then(result=>{if(!claimed)reject(Error(result?.error||'Desktop connection ended before claiming the run'));})
   .catch(error=>{if(!claimed)reject(error);else console.error('Desktop run failed',error);});
 });
}
if(m.type==='media_status')return mediaOperation;
if(m.type==='submission_diagnostics'){
 const currentTab=await flowTab();
 const result=await chrome.scripting.executeScript({target:{tabId:currentTab.id},func:()=>{
  const path=img=>{try{return new URL(img.currentSrc||img.src).pathname;}catch{return 'unavailable';}};
  return {
   library:[...document.querySelectorAll('flow-grid-tile-container[aria-label]')].map(tile=>({name:tile.getAttribute('aria-label'),id:tile.querySelector('img[data-media-id]')?.getAttribute('data-media-id'),imagePath:tile.querySelector('img')?path(tile.querySelector('img')):null})),
   ingredients:[...document.querySelectorAll('img[alt="Ingredient image"]')].map(img=>({id:img.getAttribute('data-media-id'),visible:img.getBoundingClientRect().width>0&&img.getBoundingClientRect().height>0,libraryMatches:[...document.querySelectorAll('flow-grid-tile-container[aria-label]')].filter(tile=>tile.querySelector('img')&&path(tile.querySelector('img'))===path(img)).map(tile=>tile.getAttribute('aria-label'))})),
   hasImageMap:[...document.querySelectorAll('textarea,[contenteditable="true"],[role="textbox"]')].some(e=>(e.value||e.textContent||'').includes('VERIFIED IMAGE MAP'))
  };
 }});
 return {build:desktopRunnerBuild,...result[0].result};
}
if(desktopRunActive&&!internal)throw Error('The desktop Run is preparing a batch. Follow progress in the desktop app.');
if(mediaOperation.busy&&!internal)throw Error('Image preparation is already running. Wait for it to finish.');
const tab=await flowTab();
if(m.type==="settings"){
 await chrome.scripting.executeScript({target:{tabId:tab.id},files:["agent_settings.js"]});
 const result=await chrome.scripting.executeScript({target:{tabId:tab.id},func:videoModel=>globalThis.flowBatchApplySettings({returnToComposer:true,videoModel}),args:[m.videoModel || '']});
 return result[0].result;
}
const batch=await api("/batch");
if(m.type==="upload"){
 if(mediaOperation.busy)throw Error('Image preparation is already running.');
 mediaOperation={busy:true,phase:'Starting image preparation'};
 try {const result=await runMedia(tab,batch);mediaOperation={busy:false,result};return result;}
 catch(error){mediaOperation={busy:false,result:{ok:false,error:String(error),message:'Stopped. No prompt submitted or generation started. Retry reuses existing uploads.'}};return mediaOperation.result;}
}
if(m.type==="check")return {flowTab:tab.url,batch:batch.batch_number,images:batch.images?.length||0,staged:!!batch.prompt};
if(m.type==="agent" || m.type==="inspect"){
 const result=await chrome.scripting.executeScript({target:{tabId:tab.id},args:[m.type],func:async(action)=>{
  if(!location.pathname.startsWith("/project/"))return {ok:false,reason:"Open a new Flow project first."};
  const visible=e=>{const r=e.getBoundingClientRect();const s=getComputedStyle(e);return r.width>0&&r.height>0&&s.visibility!=="hidden"&&s.display!=="none"};
  const label=e=>(e.getAttribute("aria-label")||e.getAttribute("title")||e.innerText||"").replace(/\s+/g," ").trim();
  const controls=()=>[...document.querySelectorAll('button,[role="button"],[role="tab"],[role="switch"]')].filter(visible);
  const composers=()=>[...document.querySelectorAll('textarea,[contenteditable="true"],[role="textbox"]')].filter(e=>visible(e)&&e.getBoundingClientRect().left>innerWidth*0.56).filter(e=>/what do you want to create|ask agent|message|prompt|create/i.test([e.getAttribute('placeholder'),e.getAttribute('data-placeholder'),e.getAttribute('aria-label'),e.parentElement?.textContent?.slice(0,100)].filter(Boolean).join(' ')));
  let clicked=null;
  if(action==="agent"&&composers().length===0){
   const candidates=controls().filter(e=>!e.disabled&&e.getAttribute('aria-disabled')!=="true"&&/^(agent|agent mode|open agent|show agent|open agent panel)$/i.test(label(e))&&e.getAttribute('aria-expanded')!=="true"&&e.getAttribute('aria-selected')!=="true"&&e.getAttribute('aria-checked')!=="true"&&e.getAttribute('aria-pressed')!=="true").filter(e=>/^(open|show) agent/i.test(label(e))||['aria-pressed','aria-checked','aria-selected'].some(a=>e.getAttribute(a)==="false"));
   if(candidates.length===1){clicked=label(candidates[0]);candidates[0].click();await new Promise(r=>setTimeout(r,700));}
   // Agent mode and its right-side panel are separate in Flow. Only expand
   // the composer containing the observed Agent instructions control.
   const instructions=controls().filter(e=>label(e)==="Agent instructions");
   if(composers().length===0&&instructions.length===1){
    let parent=instructions[0].parentElement;
    for(let depth=0;parent&&depth<5;depth++,parent=parent.parentElement){
     const expand=[...parent.querySelectorAll('button,[role="button"]')].filter(e=>visible(e)&&label(e)==="Expand"&&!e.disabled);
     const fields=parent.querySelectorAll('textarea,[contenteditable="true"],[role="textbox"]');
     if(expand.length===1&&fields.length===1){
      expand[0].click();clicked=[clicked,"Expand"].filter(Boolean).join(" -> ");
      for(let attempt=0;attempt<15&&composers().length!==1;attempt++)await new Promise(r=>setTimeout(r,100));
      break;
     }
    }
   }
  }
  const body=document.body.innerText;
  const panelDetected=composers().length===1;
  return {ok:panelDetected,projectUrl:location.href,panelDetected,clicked,
   modelTextVisible:/omni\s*1\.1\s*flash/i.test(body),
   settingsText:body.split('\n').filter(t=>/omni|confirm before|always|aspect|resolution|duration/i.test(t)).map(t=>t.trim()).filter(Boolean).slice(0,25),
   settingsVerified:false,
   controls:controls().map(label).filter(t=>/agent|settings|upload|media/i.test(t)).slice(0,30),
   message:panelDetected?"Right-side composer detected. Review model and settings manually; visible text alone does not verify selected settings. Nothing submitted.":"Agent panel not uniquely detected. Open Agent manually, then inspect again. Nothing submitted."};
 }});
 return result[0].result;
}
if(m.type==="create"){
 const result=await chrome.scripting.executeScript({target:{tabId:tab.id},func:()=>{
  if(location.pathname.startsWith("/project/"))return {ok:false,reason:"You are inside an existing project. Return to the Flow homepage first; this prevents reusing a project."};
  const candidates=[...document.querySelectorAll("button,[role=button],a")].filter(e=>/new project/i.test((e.innerText||e.getAttribute("aria-label")||"").trim()));
  if(candidates.length!==1)return {ok:false,reason:"Could not uniquely identify New project. Please click New project manually.",count:candidates.length};
  candidates[0].click();return {ok:true,message:"Clicked New project; verify the new project URL."};
 }});
 return result[0].result;
}
if(m.type==="paste"){
 if(internal&&typeof m.prompt==='string')batch.prompt=m.prompt;
 else {
  const verifiedMedia=await runMedia(tab,batch);
  if(!verifiedMedia.ok||!verifiedMedia.attachmentsVerified)throw Error('Verify the image attachments before pasting.');
  batch.prompt=buildAttachmentPrompt(batch,verifiedMedia);
 }
 if(typeof batch.prompt!=="string"||!batch.prompt.trim())throw Error("Stage a batch in the desktop app first. No text was pasted.");
 const result=await chrome.scripting.executeScript({target:{tabId:tab.id},args:[batch.prompt],func:(prompt)=>{
 if(!location.pathname.startsWith("/project/"))return {ok:false,reason:"Open a new Flow project first."};
 // Identify the actual Agent composer, not the changeable session title.
 const visible=e=>{const r=e.getBoundingClientRect();const st=getComputedStyle(e);return r.width>50&&r.height>12&&st.visibility!=="hidden"&&st.display!=="none"};
 const nodes=[...document.querySelectorAll('textarea,[contenteditable="true"],[role="textbox"]')].filter(visible);
 const describe=e=>({tag:e.tagName,placeholder:e.getAttribute('placeholder')||e.getAttribute('data-placeholder')||e.getAttribute('aria-label')||'',role:e.getAttribute('role')||'',x:Math.round(e.getBoundingClientRect().x)});
 // Flow Agent has a composer on the right, while regular creation composer is near the bottom center.
 // Require both right-side placement and a create-related placeholder or accessibility label.
 const candidates=nodes.filter(e=>{
   const r=e.getBoundingClientRect();
   const hint=[e.getAttribute('placeholder'),e.getAttribute('data-placeholder'),e.getAttribute('aria-label'),e.getAttribute('data-testid'),e.parentElement?.textContent?.slice(0,100)].filter(Boolean).join(' ');
   return r.left>innerWidth*0.56 && /what do you want to create|ask agent|message|prompt|create/i.test(hint);
 });
 if(candidates.length!==1)return {ok:false,reason:"Agent prompt field not uniquely detected. Open the right-side Agent panel and try again. No text was pasted.",candidateCount:candidates.length,visibleFields:nodes.map(describe)};
 const nodesSelected=candidates;
 const e=nodesSelected[0];e.focus();
 if(e.tagName==="TEXTAREA"){const setter=Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,"value").set;setter.call(e,prompt);e.dispatchEvent(new Event("input",{bubbles:true}));}
 else {e.textContent=prompt;e.dispatchEvent(new InputEvent("input",{bubbles:true,inputType:"insertText",data:prompt}));}
 const actual=e.tagName==="TEXTAREA"?e.value:e.textContent;
 return {ok:actual===prompt,promptVerified:actual===prompt,characters:prompt.length,message:"Original batch prompt inserted and checked. Nothing submitted or generated."};
 }});
 return result[0].result;
}
throw Error("Unknown request");
}
chrome.runtime.onMessage.addListener((m,sender,respond)=>{
 handleMessage(m,sender).then(respond).catch(e=>respond({ok:false,error:String(e)}));return true;
});
