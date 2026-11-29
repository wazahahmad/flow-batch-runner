const {test}=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
const path=require('node:path');
const {webcrypto,createHash}=require('node:crypto');
const {File}=require('node:buffer');
const source=fs.readFileSync(path.join(__dirname,'background.js'),'utf8');

function uploadFixture(){
 let received=null,nativeClicks=0,buttonClicks=0;
 class Input extends EventTarget{
  constructor(){super();this.type='file';this.multiple=true;this.files=[];}
  click(){nativeClicks++;}
 }
 const original=Input.prototype.click;
 class Transfer{
  constructor(){this.files=[];this.items={add:file=>this.files.push(file)};}
 }
 const button={innerText:'upload Upload media',getAttribute:()=>null,getBoundingClientRect:()=>({width:10}),
 cloneNode(){const copy={textContent:'uploadUpload media',querySelectorAll:()=>[{remove(){copy.textContent='Upload media';}}]};return copy;},click(){
  buttonClicks++;const input=new Input();input.click();
  // This ordering reproduces the timing seen in Flow's detached chooser.
  input.addEventListener('change',()=>{received=input.files.map(f=>f.name);});
 }};
 const context=vm.createContext({importScripts:()=>{},HTMLInputElement:Input,DataTransfer:Transfer,File,Event,
  Uint8Array,atob,crypto:webcrypto,setTimeout,location:{href:'https://flow.google.com/project/test'},
  document:{querySelectorAll:()=>[button]},chrome:{runtime:{onMessage:{addListener:()=>{}}}}});
 vm.runInContext(source,context);
 const bytes=Buffer.from('test image bytes');
 const asset={name:'scene_01.jpg',size:bytes.length,mime:'image/jpeg',data:bytes.toString('base64'),sha256:createHash('sha256').update(bytes).digest('hex')};
 return {context,asset,Input,original,get received(){return received;},get nativeClicks(){return nativeClicks;},get buttonClicks(){return buttonClicks;}};
}

test('supplies verified files after Flow installs its handler and restores native click',async()=>{
 const f=uploadFixture();
 const result=await f.context.uploadThroughFlow({projectUrl:f.context.location.href,files:[f.asset]});
 assert.equal(result.ok,true);assert.deepEqual(f.received,['scene_01.jpg']);
 assert.equal(f.nativeClicks,0);assert.equal(f.Input.prototype.click,f.original);
});
test('corrupted image bytes refuse before clicking any upload controls',async()=>{
 const f=uploadFixture();
 assert.match((await f.context.uploadThroughFlow({projectUrl:f.context.location.href,files:[{...f.asset,sha256:'bad'}]})).error,/verification failed/);
 assert.equal(f.buttonClicks,0);assert.equal(f.Input.prototype.click,f.original);
});
test('project navigation refuses before reading or uploading files',async()=>{
 const f=uploadFixture();
 assert.match((await f.context.uploadThroughFlow({projectUrl:'https://flow.google.com/project/other',files:[f.asset]})).error,/project changed/);
 assert.equal(f.buttonClicks,0);
});
