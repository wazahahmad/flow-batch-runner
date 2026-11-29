const {test}=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
const source=fs.readFileSync(require('node:path').join(__dirname,'desktop_run.js'),'utf8');
function fixture({imageManifest=null,pauseAfterFirstDownload=false,videoFailure=false,partialMissing=false,failedExportTitle=null,minimized=false,settingsSaved=true,mediaOk=true,tabs=1,generate=false,generationError=false,command='generate',elapsed=[240],closeProfile=false,exportError=false}={}){
 const calls=[],events=[],messages=[];let url='https://flow.google.com/project/old',approved=false,scanCount=0;
 const context=vm.createContext({URL,Date,Promise,mediaOperation:{busy:false},
  setInterval:()=>1,clearInterval:()=>{},setTimeout:fn=>fn(),
  api:async(path,options)=>{
   if(path==='/runner/claim')return {browser_minimized:minimized,profile_number:'1',close_profile:closeProfile,mode:generate?'generate':'prepare',delay_seconds:2,batch:{batch_number:1,prompt:'Original',image_manifest:imageManifest,scenes:['scene 01','scene 02']}};
   if(path==='/runner/event'){events.push(JSON.parse(options.body));return {ok:true};}
   if(path==='/runner/take-command'){const next=pauseAfterFirstDownload&&calls.includes('download')?'pause':approved?null:command;approved=true;return {command:next};}
   if(path==='/downloads/start')return {token:'download-only-token'};
   if(path.startsWith('/runner/status?'))return {command:null};
   if(path==='/runner/cleanup'){calls.push('cleanup');return {ok:true};}
   if(path==='/downloads/save'){calls.push('download');return {path:'output/test.mp4'};}
   throw Error('Unexpected API '+path);
  },
  chrome:{runtime:{getManifest:()=>({version:'1.0.0'})},windows:{get:async()=>({state:'maximized'}),update:async(id,options)=>calls.push('minimize:'+id+':'+options.state),getAll:async()=>[{id:80},{id:81}],remove:async id=>calls.push('close:'+id)},tabs:{query:async()=>Array.from({length:tabs},(_,i)=>({id:10+i})),
   update:async(id,options)=>{url=options.url;if(minimized)calls.push('activate:'+options.active);return {id,url,windowId:80};},remove:async()=>{},
   get:async id=>({id,url,status:'complete',windowId:80})},scripting:{executeScript:async request=>{
    if(request.args?.[0]==='start'){calls.push('generate');return [{result:{value:{ok:true,submitted:true}}}];}
    if(request.args?.[0]==='scan'){calls.push('monitor');return [{result:{value:{ok:true,elapsedSeconds:elapsed[Math.min(scanCount++,elapsed.length-1)],errors:generationError?['Policy violation']:[],videos:[
     {title:'scene 01',mediaId:'video-01',ready:true},
     {title:'scene 02',mediaId:'video-02',ready:!videoFailure&&!partialMissing,error:videoFailure?'Generation failed':null}]}}}];}
    if(request.args?.[0]==='https://flow.google.com/project/new'&&request.world==='MAIN')return [{result:(exportError||request.args[1]===failedExportTitle)?{error:'Export failed'}:{value:{title:request.args[1],data:'fake-video-for-transport-test',bytes:29}}}];
    return [{result:true}];
   }}},
  handleMessage:async m=>{
   calls.push(m.type);messages.push(m);
   if(m.type==='create')url='https://flow.google.com/project/new';
   if(m.type==='agent')return {ok:true,panelDetected:true};
   if(m.type==='settings')return {ok:true,saved:settingsSaved,settingsVerified:true,composerReady:true};
   if(m.type==='paste')return {ok:true,promptVerified:true,characters:6768};
   return {ok:true};
  },
  runMedia:async()=>{calls.push('media');return {ok:mediaOk,attachmentsVerified:mediaOk,attached:7,attachmentOrder:['img-02','img-01'],files:[{name:'scene_01.jpg',attached:true,mediaId:'img-01'},{name:'R01.jpg',attached:true,mediaId:'img-02'}]};}
 });
 vm.runInContext(source,context);
 return {calls,events,messages,run:(sender,connected)=>context.runDesktop('test-token',sender||{tab:{id:5,url:'http://127.0.0.1:8765/runner/connect?token=test-token'}},connected)};
}

test('uses sending document URL while Chrome tab URL is still stale',async()=>{
 const f=fixture();let claimed=false;
 const result=await f.run({url:'http://127.0.0.1:8765/runner/connect?token=test-token',tab:{id:5,url:'chrome://newtab/'}},()=>claimed=true);
 assert.equal(claimed,true);assert.equal(result.ok,true);assert.ok(!f.calls.includes('generate'));
});
test('rejects unrelated sending document even when tab URL matches',async()=>{
 const f=fixture();let claimed=false;
 await assert.rejects(f.run({url:'https://example.com/',tab:{id:5,url:'http://127.0.0.1:8765/runner/connect?token=test-token'}},()=>claimed=true),/Invalid desktop launch page/);
 assert.equal(claimed,false);assert.equal(f.calls.length,0);
});
test('desktop Run performs ordered preparation and stops at ready, never submits',async()=>{
 const f=fixture();const result=await f.run();
 assert.equal(result.ok,true);assert.equal(result.generated,false);assert.equal(result.submitted,false);
 assert.deepEqual(f.calls.filter(c=>!c.startsWith('minimize:')),['create','agent','settings','media','paste']);
 assert.equal(f.events.at(-1).status,'ready');
});
test('unsaved settings stop before upload or paste',async()=>{
 const f=fixture({settingsSaved:false});assert.equal((await f.run()).ok,false);
 assert.deepEqual(f.calls.filter(c=>!c.startsWith('minimize:')),['create','agent','settings']);assert.equal(f.events.at(-1).status,'error');
});
test('attachment verification failure stops before paste',async()=>{
 const f=fixture({mediaOk:false});assert.equal((await f.run()).ok,false);
 assert.ok(!f.calls.includes('paste'));assert.equal(f.events.at(-1).status,'error');
});
test('multiple Flow tabs refuse before project creation',async()=>{
 const f=fixture({tabs:2});assert.equal((await f.run()).ok,false);assert.ok(!f.calls.includes('create'));
});
test('generation requires approval, submits once, monitors and downloads before completing',async()=>{
 const f=fixture({generate:true});const result=await f.run();
 assert.equal(result.completed,true);assert.equal(f.calls.filter(c=>c==='generate').length,1);
 assert.equal(f.calls.filter(c=>c==='download').length,2);
 assert.ok(f.events.some(e=>e.status==='awaiting_approval'));assert.equal(f.events.at(-1).status,'complete');
});
test('agent error still downloads finished matching videos without resubmission',async()=>{
 const f=fixture({generate:true,generationError:true});const result=await f.run();
 assert.equal(result.completed,true);assert.equal(f.calls.filter(c=>c==='generate').length,1);
 assert.equal(f.calls.filter(c=>c==='download').length,2);
 assert.deepEqual(Array.from(f.events.at(-1).result.errors),['Policy violation']);
});

test('one failed generation saves other finished videos and identifies the failed clip',async()=>{
 const f=fixture({generate:true,videoFailure:true});const result=await f.run();
 assert.equal(result.partial,true);assert.equal(result.downloads.length,1);
 assert.equal(result.clips['scene 01'].status,'downloaded');
 assert.equal(result.clips['scene 02'].status,'generation_error');
 assert.equal(f.events.at(-1).status,'error');assert.equal(f.calls.filter(c=>c==='generate').length,1);
});
test('one failed download does not prevent later successful exports',async()=>{
 const f=fixture({generate:true,failedExportTitle:'scene 01'});const result=await f.run();
 assert.equal(result.partial,true);assert.equal(result.clips['scene 01'].status,'download_error');
 assert.equal(result.clips['scene 02'].status,'downloaded');assert.equal(result.downloads.length,1);
});
test('missing clips after an agent error are named and partial files are retained',async()=>{
 const f=fixture({generate:true,generationError:true,partialMissing:true,elapsed:[240,301]});const result=await f.run();
 assert.equal(result.partial,true);assert.equal(result.downloads.length,1);
 assert.equal(result.clips['scene 02'].status,'not_generated');
 assert.match(result.clips['scene 02'].error,/Policy violation/);
 assert.equal(f.calls.filter(c=>c==='generate').length,1);
});

test('finished videos wait until the requested 150-second minimum before export',async()=>{
 const f=fixture({generate:true,elapsed:[120,149,150]});
 assert.equal((await f.run()).completed,true);
 assert.equal(f.calls.filter(c=>c==='monitor').length,3);
 assert.equal(f.calls.indexOf('download')>f.calls.lastIndexOf('monitor'),true);
});
test('pause before approval never submits',async()=>{
 const f=fixture({generate:true,command:'pause'});const result=await f.run();
 assert.equal(result.paused,true);assert.ok(!f.calls.includes('generate'));assert.ok(!f.calls.includes('download'));
});

test('only closes profile windows after all exports, then acknowledges cleanup',async()=>{
 const f=fixture({generate:true,closeProfile:true});
 assert.equal((await f.run()).completed,true);
 assert.deepEqual(f.calls.slice(-3),['close:80','close:81','cleanup']);
 assert.ok(f.calls.lastIndexOf('download')<f.calls.indexOf('close:80'));
});

test('export failure never closes profile or claims completion',async()=>{
 const f=fixture({generate:true,closeProfile:true,exportError:true});
 assert.equal((await f.run()).ok,false);
 assert.ok(!f.calls.some(c=>c.startsWith('close:')));
 assert.ok(!f.events.some(e=>e.status==='complete'));
});

test('legacy minimized preference opens a full-size visible Flow window',async()=>{
 const f=fixture({minimized:true});const result=await f.run();
 assert.equal(result.ok,true);assert.ok(f.calls.includes('minimize:80:maximized'));
 assert.ok(!f.calls.includes('minimize:80:minimized'));
 assert.ok(f.calls.includes('activate:true'));
 assert.ok(!f.calls.includes('generate'));
});

test('user pause during partial exports keeps saved files and does not continue exporting',async()=>{
 const f=fixture({generate:true,pauseAfterFirstDownload:true});const result=await f.run();
 assert.equal(result.paused,true);assert.equal(result.downloads.length,1);
 assert.equal(f.calls.filter(c=>c==='download').length,1);
 assert.equal(f.events.at(-1).status,'paused');assert.equal(f.events.at(-1).result.user_paused,true);
});

test('attachment map resolves required images to verified uploaded IDs',async()=>{
 const f=fixture({imageManifest:[{required:'scene 01',filename:'scene_01.jpg'}]});
 assert.equal((await f.run()).ok,true);
 assert.match(f.messages.find(m=>m.type==='paste').prompt, /"required":"scene 01","filename":"scene_01.jpg","mediaId":"img-01","attachmentNumber":2[\s\S]*Original/);
 assert.match(f.messages.find(m=>m.type==='paste').prompt,/VERIFIED IMAGE MAP/);
 assert.doesNotMatch(f.messages.find(m=>m.type==='paste').prompt,/runner|automated|automation|software/i);
 const bad=fixture({imageManifest:[{required:'scene 01',filename:'missing.jpg'}]});
 assert.equal((await bad.run()).ok,false);
 assert.ok(!bad.calls.includes('paste'));
 assert.ok(!bad.calls.includes('generate'));
});
