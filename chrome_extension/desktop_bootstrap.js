// This page is opened by the desktop app in the resolved Chrome profile.
// The token routes one desktop run; sending still needs its separate one-use command.
const bootstrapUrl = new URL(location.href);
if (bootstrapUrl.origin === 'http://127.0.0.1:8765' && bootstrapUrl.pathname === '/runner/connect') {
  const token = bootstrapUrl.searchParams.get('token');
  if (token) {
    // Chrome can still be starting the extension worker when this tab loads.
    // Retry only delivery of the handshake; never retry a generation command.
    (async()=>{
      let lastError;
      for(let attempt=0;attempt<4;attempt++){
        try{
          const reply=await chrome.runtime.sendMessage({type:'desktop_bootstrap',token});
          if(!reply?.ok)throw Error(reply?.error||'Extension did not acknowledge the connection');
          if(reply.reloadExtension){
            // Let the browser refresh this page after the old extension unloads.
            const refresh=document.createElement('meta');
            refresh.httpEquiv='refresh';
            refresh.content='3';
            document.head.append(refresh);
          }
          return;
        }catch(error){lastError=error;}
        if(attempt<3)await new Promise(resolve=>setTimeout(resolve,1500));
      }
      const message=document.createElement('p');
      message.textContent='Extension connection failed: '+String(lastError)+'. Reload Flow Batch Runner in chrome://extensions, then Continue the saved queue. Nothing was submitted by this connection page.';
      document.body.append(message);
    })();
  }
}
