const {test}=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
const source=fs.readFileSync(require('node:path').join(__dirname,'generation.js'),'utf8');
function fixture(actual, delayedButton=false, siblingAttachment=false){
 let clicks=0;
 const button={getBoundingClientRect:()=>({width:10,height:10}),getAttribute:k=>k==='aria-label'?'Start generation':null,click:()=>clicks++};
 button.disabled=delayedButton;
 const root={querySelector:selector=>selector.startsWith('button')?button:null,querySelectorAll:selector=>selector.startsWith('button')?[button]:[]};
 if(siblingAttachment){
  const image={getBoundingClientRect:()=>({width:10,height:10}),getAttribute:key=>key==='data-media-id'?'image-01':null};
  const hiddenCopy={...image,getBoundingClientRect:()=>({width:0,height:0})};
  root.parentElement={querySelector:selector=>selector.startsWith('button')?button:null,querySelectorAll:selector=>selector.startsWith('button')?[button]:[image,hiddenCopy]};
 }
 const editor={textContent:actual,innerText:actual,parentElement:root,getBoundingClientRect:()=>({width:10,height:10,left:800}),getAttribute:()=> 'What do you want to create?'};
 const location={href:'https://flow.google.com/project/test',pathname:'/project/test'};
 const context=vm.createContext({URL,location,setTimeout:fn=>{button.disabled=false;fn();},innerWidth:1000,getComputedStyle:()=>({}),document:{body:{},querySelectorAll:selector=>selector.startsWith('textarea')?[editor]:[]}});
 vm.runInContext(source,context);
 return {start:()=>context.flowGeneration('start',{projectUrl:location.href,prompt:'First paragraph.\n\nSecond paragraph.',mediaIds:siblingAttachment?['image-01']:[]}),clicks:()=>clicks};
}
test('Flow whitespace reformatting preserves prompt verification',async()=>{
 const f=fixture('First paragraph. Second paragraph.');
 assert.equal((await f.start()).submitted,true);assert.equal(f.clicks(),1);
});
test('changed prompt words refuse before any generation click',async()=>{
 const f=fixture('First paragraph. Changed paragraph.');
 await assert.rejects(f.start(),/Original prompt changed/);assert.equal(f.clicks(),0);
});
test('waits for Submit to become enabled and clicks only once',async()=>{
 const f=fixture('First paragraph. Second paragraph.',true);
 assert.equal((await f.start()).submitted,true);
 assert.equal(f.clicks(),1);
 await assert.rejects(f.start(),/already attempted/);
 assert.equal(f.clicks(),1);
});
test('finds verified attachments beside the editor and Submit container',async()=>{
 const f=fixture('First paragraph. Second paragraph.',false,true);
 assert.equal((await f.start()).submitted,true);
 assert.equal(f.clicks(),1);
});
test('a fresh document can monitor the same submitted project but rejects another project',async()=>{
 const submission=await fixture('First paragraph. Second paragraph.').start();
 const location=new URL('https://flow.google.com/project/test?view=grid');
 const context=vm.createContext({URL,location,document:{querySelectorAll:()=>[]}});
 vm.runInContext(source,context);
 assert.equal((await context.flowGeneration('scan',{context:submission.context})).ok,true);
 location.pathname='/project/other';
 await assert.rejects(context.flowGeneration('scan',{context:submission.context}),/project changed/);
});
