(async()=>{
 try {
  const tabs=await chrome.tabs.query({url:'https://flow.google.com/project/*'});
  if(tabs.length!==1)throw Error('Expected one Flow project tab; found '+tabs.length);
  const result=await chrome.scripting.executeScript({target:{tabId:tabs[0].id},world:'MAIN',func:async()=>{
   const collected=[];
   for(const card of document.querySelectorAll('flow-grid-tile-container[aria-label]')){
    if(!card.querySelector('flow-video-tile'))continue;
    card.scrollIntoView({block:'center'});
    for(const target of [card,card.querySelector('flow-video-tile')])for(const type of ['pointerover','mouseover','mouseenter'])target.dispatchEvent(new MouseEvent(type,{bubbles:true}));
    let source='';
    for(let i=0;i<30;i++){source=card.querySelector('video')?.src||'';if(source)break;await new Promise(r=>setTimeout(r,100));}
    let check={};
    if(source){try{const response=await fetch(source,{credentials:'same-origin'});const bytes=new Uint8Array(await response.arrayBuffer());check={status:response.status,mime:response.headers.get('content-type'),bytes:bytes.length,signature:Array.from(bytes.slice(4,8))};}catch(e){check={error:String(e)};}}
    collected.push({title:card.getAttribute('aria-label'),source,...check});
   }
   return ({collected,
   url:location.href,
   cards:[...document.querySelectorAll('flow-grid-tile-container[aria-label]')].map(e=>({title:e.getAttribute('aria-label'),html:e.outerHTML.slice(0,18000)})),
   videos:[...document.querySelectorAll('video')].map(e=>({src:e.src,currentSrc:e.currentSrc,poster:e.poster,html:e.outerHTML}))
  });}});
  document.getElementById('result').textContent=JSON.stringify(result[0].result,null,2);
 }catch(e){document.getElementById('result').textContent=String(e);}
})();
