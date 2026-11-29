// Downloads only: use Flow's own original-size export, never a generation control.
globalThis.flowExportVideo = async function(projectUrl,title) {
 const project=new URL(projectUrl);
 if(!project.pathname.startsWith('/project/')||location.origin!==project.origin||location.pathname!==project.pathname)throw Error('Project changed before export');
 const visible=e=>{const r=e.getBoundingClientRect();return r.width>0&&r.height>0;};
 const label=e=>{const c=e.cloneNode(true);c.querySelectorAll('mat-icon').forEach(n=>n.remove());return c.textContent.replace(/\s+/g,' ').trim();};
 const wait=async(fn,description)=>{for(let i=0;i<120;i++){const value=fn();if(value)return value;await new Promise(r=>setTimeout(r,250));}throw Error('Timed out: '+description);};
 const cards=[...document.querySelectorAll('flow-grid-tile-container[aria-label]')].filter(e=>e.getAttribute('aria-label')===title&&e.querySelector('flow-video-tile'));
 if(cards.length!==1)throw Error('Expected one generated video named '+title+'; found '+cards.length);
 const card=cards[0];card.scrollIntoView({block:'center'});
 let captured,hrefs=new Set();
 const create=URL.createObjectURL,click=HTMLAnchorElement.prototype.click;
 URL.createObjectURL=function(blob){const href=create.call(this,blob);if(blob instanceof Blob&&blob.size>12){hrefs.add(href);captured=blob;}return href;};
 HTMLAnchorElement.prototype.click=function(){if(hrefs.has(this.href))return;return click.call(this);};
 try {
  const more=card.querySelector('button[aria-label="More options"]');
  if(!more)throw Error('Video export menu unavailable');
  more.click();
  const download=await wait(()=>[...document.querySelectorAll('[role="menuitem"]')].find(e=>visible(e)&&label(e)==='Download'),'Download menu');
  download.click();
  const original=await wait(()=>[...document.querySelectorAll('[role="menuitem"]')].find(e=>visible(e)&&/720p.*Original size/i.test(label(e))&&!e.hasAttribute('disabled')&&e.getAttribute('aria-disabled')!=='true'),'720p original export');
  original.click();
  await wait(()=>captured,'Flow MP4 export');
  const bytes=new Uint8Array(await captured.arrayBuffer());
  if(bytes.length>250*1024*1024||String.fromCharCode(...bytes.slice(4,8))!=='ftyp')throw Error('Flow export did not return a valid MP4');
  let binary='';for(let i=0;i<bytes.length;i+=32768)binary+=String.fromCharCode(...bytes.subarray(i,i+32768));
  return {title,projectUrl,data: btoa(binary),bytes:bytes.length};
 } finally {URL.createObjectURL=create;HTMLAnchorElement.prototype.click=click;for(const href of hrefs)URL.revokeObjectURL(href);}
};
