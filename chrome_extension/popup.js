const status=document.getElementById("status");
const diagnostics=document.createElement('button');
diagnostics.textContent='Inspect submission (no send)';
diagnostics.onclick=async()=>{try{status.textContent=JSON.stringify(await chrome.runtime.sendMessage({type:'submission_diagnostics'}),null,2);}catch(error){status.textContent=String(error);}};
status.before(diagnostics);
const recover=document.createElement('button');
recover.textContent='Download existing videos (no generation)';
recover.onclick=()=>chrome.tabs.create({url:chrome.runtime.getURL('downloads.html')});
status.before(recover);
for(const id of ["check","create","agent","settings","upload","paste"]){document.getElementById(id).onclick=async()=>{
const buttons=[...document.querySelectorAll("button")];
buttons.forEach(button=>button.disabled=true);
status.textContent="Working...";
let progress;
if(id==="upload")progress=setInterval(async()=>{
 try{const current=await chrome.runtime.sendMessage({type:"media_status"});if(current.busy)status.textContent=current.phase||"Preparing images...";}catch{}
},1000);
try{const r=await chrome.runtime.sendMessage({type:id});status.textContent=JSON.stringify(r,null,2)}
catch(e){status.textContent=String(e)}
finally{clearInterval(progress);buttons.forEach(button=>button.disabled=false)}}}
chrome.runtime.sendMessage({type:"media_status"}).then(current=>{
 if(current.busy){
  status.textContent=current.phase||"Image preparation is running...";
  const poll=setInterval(async()=>{
   try{const next=await chrome.runtime.sendMessage({type:"media_status"});status.textContent=next.busy?next.phase:JSON.stringify(next.result,null,2);if(!next.busy)clearInterval(poll);}catch{clearInterval(poll);}
  },1000);
 }else if(current.result)status.textContent=JSON.stringify(current.result,null,2);
}).catch(()=>{});
