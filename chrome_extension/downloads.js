const status=document.getElementById('status');
const recoveryParams=new URLSearchParams(location.search);
if(recoveryParams.get('batch'))document.getElementById('batch').value=recoveryParams.get('batch');
if(recoveryParams.get('titles'))document.getElementById('scenes').value=recoveryParams.get('titles');
if(recoveryParams.get('project'))status.textContent='Open this saved project in this profile before downloading: '+recoveryParams.get('project');
document.getElementById('download').onclick=async()=>{
 const button=document.getElementById('download');button.disabled=true;
 const api=async(path,obj)=>{const response=await fetch('http://127.0.0.1:8765'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(obj)});const result=await response.json();if(!response.ok)throw Error(result.error);return result;};
 try {
  const tabs=await chrome.tabs.query({url:'https://flow.google.com/project/*'});
  if(tabs.length!==1)throw Error('Keep exactly one Flow project open');
  if(recoveryParams.get('project')&&tabs[0].url!==recoveryParams.get('project'))throw Error('Open the saved batch project shown above before downloading.');
  const titles=document.getElementById('scenes').value.split(',').map(s=>s.trim()).filter(Boolean);
  const session=await api('/downloads/start',{projectUrl:tabs[0].url,titles,batch_number:Number(document.getElementById('batch').value)});
  await chrome.tabs.update(tabs[0].id,{active:true});
  await chrome.scripting.executeScript({target:{tabId:tabs[0].id},world:'MAIN',files:['video_export.js']});
  const saved=[],errors={};
  for(const title of titles){
   try{
   status.textContent='Exporting '+title+'...';
   const result=await chrome.scripting.executeScript({target:{tabId:tabs[0].id},world:'MAIN',func:async(url,title)=>{try{return {value:await globalThis.flowExportVideo(url,title)};}catch(e){return {error:String(e)};}},args:[tabs[0].url,title]});
   if(result[0].result.error)throw Error(result[0].result.error);
   saved.push(await api('/downloads/save',{token:session.token,...result[0].result.value}));
   }catch(error){errors[title]=String(error);}
  }
  status.textContent=JSON.stringify({ok:Object.keys(errors).length===0,downloaded:saved,errors},null,2);
 }catch(e){status.textContent=String(e);}finally{button.disabled=false;}
};
