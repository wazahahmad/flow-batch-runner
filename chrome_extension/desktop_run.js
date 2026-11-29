function buildAttachmentPrompt(batch,media) {
  if(!batch.image_manifest?.length&&batch.assets?.length)throw Error('This staged batch lacks its image map. Reopen the desktop app and check prompts before staging again.');
    const sceneScope='SCENES TO GENERATE\nGenerate exactly '+batch.scenes.length+' clips, named '+batch.scenes.join(', ')+
      '. Scene numbering may have gaps. Generate only these explicitly listed scenes. A range in a batch heading describes the range, not additional scene requests. Do not create missing scene numbers or ask for their images. Batch numbering may also have gaps.\nEND SCENE LIST\n\n';
    let submittedPrompt=batch.prompt;
    if(batch.image_manifest?.length){
      const mapping=batch.image_manifest.map(asset=>{
        const uploaded=media.files.filter(file=>file.name===asset.filename&&file.attached&&file.mediaId);
        if(uploaded.length!==1)throw Error('Image manifest could not resolve uploaded attachment: '+asset.required);
        const position=media.attachmentOrder?.indexOf(uploaded[0].mediaId);
        if(position==null||position===-1)throw Error('Verified attachment order does not contain '+asset.required);
        return JSON.stringify({required:asset.required,filename:asset.filename,mediaId:uploaded[0].mediaId,
          attachmentNumber:position+1});
      });
      submittedPrompt='VERIFIED IMAGE MAP\n'+mapping.join('\n')+
        '\nEach mapped image is attached to this message. attachmentNumber is its 1-based position in the composer attachment row, matched to the attached image IDs. Use the required label in each row as the identity of that exact attachment, even when your image input has no title. Do not infer a different reference ID from appearance. Filenames such as scene_17_<suffix>.jpg identify the still scene 17. If a mapped attachment is inaccessible, report its attachmentNumber and mediaId.\nEND IMAGE MAP\n\n'+submittedPrompt;
    }
    return sceneScope+submittedPrompt;
}
let desktopRunActive = false;
const desktopRunnerBuild = '1.2.30';
async function runDesktop(token, sender, connected) {
  if (desktopRunActive || mediaOperation.busy) throw Error('Another preparation is already running.');
  const senderUrl = new URL(sender.url || sender.tab?.url || 'about:blank');
  if (senderUrl.origin !== 'http://127.0.0.1:8765' || senderUrl.pathname !== '/runner/connect' ||
      senderUrl.searchParams.get('token') !== token) throw Error('Invalid desktop launch page.');
  desktopRunActive = true;
  let job, heartbeat, step = 'Connecting Chrome', submissionAttempted = false, runResult={}, projectUrl='';
  const downloads=[],clipResults={};
  const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
  const pace=async()=>{
    if(job&&(await api('/runner/status?id='+job.id)).command==='pause'){
      await post('/runner/take-command',{token});throw Error('Queue paused before submission.');
    }
    if(job?.delay_seconds)await sleep(job.delay_seconds*1000);
  };
  const post=(path,data)=>api(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
  const event = async (status, next, result) => {
    step = next;
    return api('/runner/event', {method:'POST', headers:{'Content-Type':'application/json'},
      body:JSON.stringify({token, status, step, ...(result ? {result} : {})})});
  };
  const wait = async (read, description, timeout = 45000) => {
    const deadline = Date.now() + timeout;
    do {
      const result = await read(); if (result) return result;
      await new Promise(resolve => setTimeout(resolve, 500));
    } while (Date.now() < deadline);
    throw Error('Timed out: ' + description + '. Check that Flow is signed in and the page has loaded.');
  };
  const requireOk = (result, description) => {
    if (!result?.ok) throw Error(description + ': ' + (result?.error || result?.reason || 'no successful result'));
    return result;
  };
  try {
    const claim = await post('/runner/claim', {token, version:desktopRunnerBuild, loaded_build:desktopRunnerBuild, can_reload:true});
    if (claim.reload_extension) {
      if (connected) connected({reloadExtension:true});
      return {ok:true};
    }
    job = claim;
    // Flow hides Agent mode in a compact/minimized viewport.
    job.browser_minimized=false;
    if(connected)connected();
    const launchTab=await chrome.tabs.get(sender.tab.id);
    if(launchTab.windowId!=null){
      await chrome.windows.update(launchTab.windowId,{state:'maximized'});
      if(job.browser_minimized)await chrome.windows.update(launchTab.windowId,{state:'minimized'});
    }
    let currentStatus='running';
    // Bridge fetches alone do not reset MV3's extension idle timer. Keep the
    // bounded active run alive with an extension API call, including while the
    // user reviews the prepared batch. The interval is cleared on every exit.
    heartbeat = setInterval(() => chrome.tabs.query({url:'https://flow.google.com/*'})
      .then(() => event(currentStatus, mediaOperation.busy ? mediaOperation.phase : step)).catch(() => {}), 5000);
    await event('running', 'Opening Google Flow in profile ' + job.profile_number);
    const flowTabs = await chrome.tabs.query({url:'https://flow.google.com/*'});
    if (flowTabs.length > 1) throw Error('Keep exactly one Flow tab in the selected Chrome profile.');
    let tab;
    if (flowTabs.length === 1) {
      tab = await chrome.tabs.update(flowTabs[0].id, {url:'https://flow.google.com/', active:!job.browser_minimized});
      if(tab.windowId!=null){
        await chrome.windows.update(tab.windowId,{state:'maximized'});
        if(job.browser_minimized)await chrome.windows.update(tab.windowId,{state:'minimized'});
      }
      if (sender.tab.id !== tab.id) await chrome.tabs.remove(sender.tab.id);
    } else tab = await chrome.tabs.update(sender.tab.id, {url:'https://flow.google.com/', active:!job.browser_minimized});
    await wait(async () => {
      const current = await chrome.tabs.get(tab.id);
      if (current.status !== 'complete' || current.url !== 'https://flow.google.com/') return false;
      const result = await chrome.scripting.executeScript({target:{tabId:tab.id}, func:() =>
        [...document.querySelectorAll('button,[role="button"],a')].some(e=>/new project/i.test(e.innerText||e.getAttribute('aria-label')||''))});
      return result[0]?.result;
    }, 'Flow homepage / New project');
    await event('running', 'Creating a new project');
    requireOk(await handleMessage({type:'create'}, {}, true), 'Create project');
    tab = await wait(async () => {
      const current = await chrome.tabs.get(tab.id);
      return current.status === 'complete' && current.url?.startsWith('https://flow.google.com/project/') ? current : false;
    }, 'new project URL');
    projectUrl=tab.url;
    await pace();
    await event('running', 'Activating Agent and opening its right-side panel');
    await wait(async () => {
      const projectTab=await chrome.tabs.get(tab.id);
      if(projectTab.windowId==null)throw Error('Flow project window could not be identified.');
      await chrome.windows.update(projectTab.windowId,{state:'maximized'});
      const projectWindow=await chrome.windows.get(projectTab.windowId);
      if(projectWindow.state!=='maximized')return false;
      const result = await handleMessage({type:'agent'}, {}, true);
      return result?.ok && result.panelDetected;
    }, 'Agent panel');
    await pace();
    await event('running', 'Applying, saving and verifying Agent settings');
    const settings = requireOk(await handleMessage({type:'settings',videoModel:job.video_model}, {}, true), 'Agent settings');
    if (!settings.saved || !settings.settingsVerified || !settings.composerReady) throw Error('Settings were not saved, verified and closed.');
    await pace();
    await event('running', 'Uploading and attaching the selected batch images');
    mediaOperation = {busy:true, phase:'Preparing staged images'};
    let media;
    try {media = requireOk(await runMedia(tab, job.batch), 'Images');}
    finally {mediaOperation = {busy:false};}
    if (!media.attachmentsVerified) throw Error('Image attachments were not verified.');
    const submittedPrompt=buildAttachmentPrompt(job.batch,media);
    await pace();
    await event('running', 'Pasting the complete original batch prompt (no send)');
    const pasted = requireOk(await handleMessage({type:'paste',prompt:submittedPrompt}, {}, true), 'Paste prompt');
    if (!pasted.promptVerified) throw Error('Original prompt did not match after pasting.');
    projectUrl=tab.url;
    const result = {projectUrl:tab.url, batch:job.batch.batch_number, settingsSaved:true,
      settingsVerified:true, attachmentsVerified:true, attached:media.attached,
      promptVerified:true, characters:pasted.characters, submitted:false, generated:false};
    runResult=result;
    if(job.mode!=='generate') {
      clearInterval(heartbeat); heartbeat = null;
      await event('ready', 'Batch ' + job.batch.batch_number + ' is ready for review. Nothing submitted or generated.', result);
      return {ok:true, ...result};
    }
    currentStatus='awaiting_approval';
    if(!Array.isArray(job.batch.scenes)||!job.batch.scenes.length)throw Error('Expected scene list is required before generation.');
    await event('awaiting_approval','Batch '+job.batch.batch_number+' is prepared. Click Approve generation in the desktop app to spend credits.',result);
    let command;
    do {
      await sleep(1500);
      command=(await post('/runner/take-command',{token})).command;
      if(command==='pause'){
        clearInterval(heartbeat);heartbeat=null;
        await event('paused','Queue paused before submission.',{...result,submitted:false});return {ok:true,paused:true};
      }
    }while(command!=='generate');
    currentStatus='running';
    await chrome.scripting.executeScript({target:{tabId:tab.id},files:['generation.js']});
    const generation=async(action,payload={})=>{
      const response=await chrome.scripting.executeScript({target:{tabId:tab.id},func:async(a,p)=>{
        try{return {value:await globalThis.flowGeneration(a,p)};}catch(error){return {error:String(error),submitted:!!globalThis.flowGenerationContext?.submitted};}
      },args:[action,payload]});
      if(response[0]?.result?.error){
        if(action==='start')submissionAttempted=response[0].result.submitted!==false;
        throw Error(response[0].result.error);
      }
      if(!response[0]?.result)throw Error('Generation state could not be read');
      return response[0].result.value;
    };
    await event('running','Submitting approved Batch '+job.batch.batch_number+' once; generation may spend credits.');
    submissionAttempted=true;
    const submission=requireOk(await generation('start',{projectUrl:tab.url,prompt:submittedPrompt,requireImageMap:!!job.batch.image_manifest?.length,mediaIds:media.files.map(f=>f.mediaId),mediaBindings:media.files.filter(f=>f.attachmentSource).map(f=>({mediaId:f.mediaId,attachmentSource:f.attachmentSource}))}),'Submit approved batch');
    const expected=job.batch.scenes.length;
    if(!expected)throw Error('Expected scene count is unavailable. Inspect generation manually.');
    let snapshot, firstErrorAt=null, deadline=Date.now()+15*60*1000;
    const batchErrors=[];
    for(const title of job.batch.scenes)clipResults[title]={status:'pending'};
    const downloadSession=await post('/downloads/start',{projectUrl:tab.url,titles:job.batch.scenes,batch_number:job.batch.batch_number});
    do {
      await sleep(5000);
      command=(await post('/runner/take-command',{token})).command;
      if(command==='pause'){
        clearInterval(heartbeat);heartbeat=null;
        await event('paused','Queue paused by user. Existing jobs may still finish.',{...result,submitted:true,user_paused:true,downloads,clips:clipResults});
        return {ok:false,paused:true};
      }
      try{
        await chrome.scripting.executeScript({target:{tabId:tab.id},files:['generation.js']});
        snapshot=await generation('scan',{context:submission.context});
      }catch(error){
        if(Date.now()<deadline&&/frame.*removed|document.*unloaded|context.*invalidated|generation state could not be read/i.test(String(error)))continue;
        throw error;
      }
      for(const extra of snapshot.videos.filter(v=>v.ready&&!job.batch.scenes.includes(v.title)))if(!batchErrors.includes('Unexpected video name: '+extra.title))batchErrors.push('Unexpected video name: '+extra.title);
      for(const error of snapshot.errors||[])if(!batchErrors.includes(error))batchErrors.push(error);
      if(snapshot.elapsedSeconds>=90&&snapshot.submissionPending&&!batchErrors.length){
        throw Error('Flow has not acknowledged Submit after 90 seconds. The prompt is still in the composer and no video jobs are visible. Inspect this batch before restarting it.');
      }
      if(batchErrors.length&&firstErrorAt===null)firstErrorAt=snapshot.elapsedSeconds;
      for(const title of job.batch.scenes){
        const matches=snapshot.videos.filter(v=>v.title===title);
        const clip=clipResults[title];
        if(['downloaded','download_error'].includes(clip.status))continue;
        if(matches.length>1){clip.status='generation_error';clip.error='Multiple videos have this exact name';continue;}
        const video=matches[0];
        if(video?.error){clip.status='generation_error';clip.error=video.error;continue;}
        if(!video?.ready){continue;}
        clip.status='generated';
        if(snapshot.elapsedSeconds<150)continue;
        if((await post('/runner/take-command',{token})).command==='pause'){
          clearInterval(heartbeat);heartbeat=null;
          await event('paused','Queue paused during exports. Saved downloads are retained.',
            {...result,submitted:true,user_paused:true,downloads,clips:clipResults});
          return {ok:false,paused:true,downloads};
        }
        try{
          await event('running','Downloading '+title,{...result,submitted:true,downloads,clips:clipResults});
          await chrome.scripting.executeScript({target:{tabId:tab.id},world:'MAIN',files:['video_export.js']});
          const exported=await chrome.scripting.executeScript({target:{tabId:tab.id},world:'MAIN',func:async(url,title)=>{
            try{return {value:await globalThis.flowExportVideo(url,title)};}catch(error){return {error:String(error)};}
          },args:[tab.url,title]});
          if(exported[0]?.result?.error)throw Error(exported[0].result.error);
          if(!exported[0]?.result?.value)throw Error('Flow export returned no video');
          downloads.push(await post('/downloads/save',{token:downloadSession.token,...exported[0].result.value}));
          clip.status='downloaded';delete clip.error;
        }catch(error){clip.status='download_error';clip.error=String(error);}
      }
      await event('running',`Batch ${job.batch.batch_number}: ${downloads.length}/${expected} downloaded (${snapshot.elapsedSeconds}s).`,
        {...result,submitted:true,downloads,clips:clipResults,errors:batchErrors});
      const terminal=Object.values(clipResults).every(c=>['downloaded','download_error','generation_error'].includes(c.status));
      if(terminal&&snapshot.elapsedSeconds>=150)break;
      if(firstErrorAt!==null&&snapshot.elapsedSeconds>=Math.max(150,firstErrorAt+60))break;
      if(Date.now()>deadline){batchErrors.push('Generation monitoring reached its 15-minute limit');break;}
    }while(true);
    clearInterval(heartbeat);heartbeat=null;
    for(const clip of Object.values(clipResults))if(clip.status==='pending'){
      clip.status='not_generated';clip.error=batchErrors.join(' | ')||'No finished video with this name was found before monitoring ended';
    }
    if(downloads.length!==expected){
      await event('error',`Batch ${job.batch.batch_number} needs recovery: ${downloads.length}/${expected} downloaded.`,
        {...result,submitted:true,generated:downloads.length>0,downloads,clips:clipResults,errors:batchErrors});
      return {ok:false,partial:true,downloads,clips:clipResults};
    }
    await event('complete',`Batch ${job.batch.batch_number} finished. ${downloads.length} videos downloaded.`,
      {...result,submitted:true,generated:true,downloads,clips:clipResults,errors:batchErrors,videoCount:downloads.length});
    if(job.close_profile){
      // Chrome extension window APIs are scoped to this Chrome profile.
      // Never kill chrome.exe: other profiles may be doing unrelated work.
      const windows=await chrome.windows.getAll({windowTypes:['normal','popup']});
      for(const window of windows)await chrome.windows.remove(window.id);
    }
    await post('/runner/cleanup',{token});
    return {ok:true,completed:true,downloads};
  } catch (error) {
    clearInterval(heartbeat); heartbeat = null;
    if (job) await event('error', String(error) +
      (submissionAttempted?' A submission was attempted; inspect Flow. No automatic retry will occur.':' Nothing submitted or generated.'),
      {...runResult,projectUrl,submitted:submissionAttempted,downloads,clips:Object.fromEntries((job.batch.scenes||[]).map(title=>[title,(clipResults[title]&&['downloaded','download_error','generation_error'].includes(clipResults[title].status)?clipResults[title]:{status:submissionAttempted?'unknown':'not_started',error:String(error)})])),errors:[String(error)]}).catch(()=>{});
    return {ok:false, error:String(error)};
  } finally {
    clearInterval(heartbeat);
    desktopRunActive = false;
    mediaOperation.busy = false;
  }
}
