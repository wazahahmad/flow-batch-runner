const test=require('node:test');const assert=require('node:assert/strict');const vm=require('node:vm');const fs=require('node:fs');
test('manual recovery prefills the selected batch and retains other exports after one missing video',async()=>{
 const nodes={status:{},batch:{value:'1'},scenes:{value:''},download:{}};const exports=[];
 vm.runInNewContext(fs.readFileSync(__dirname+'/downloads.js','utf8'),{URLSearchParams,location:{search:'?batch=14&titles=N53,N54,N55&project=https%3A%2F%2Fflow.google.com%2Fproject%2Fone'},
  document:{getElementById:id=>nodes[id]},fetch:async(path,options)=>({ok:true,json:async()=>path.endsWith('/start')?{token:'test'}:{title:JSON.parse(options.body).title,path:'saved.mp4'}}),
  chrome:{tabs:{query:async()=>[{id:1,url:'https://flow.google.com/project/one'}],update:async()=>{}},scripting:{executeScript:async request=>{
   if(request.files)return [];
   exports.push(request.args[1]);return [{result:request.args[1]==='N54'?{error:'Video missing'}:{value:{title:request.args[1]}}}];
  }}}
 });
 assert.equal(nodes.batch.value,'14');await nodes.download.onclick();
 const result=JSON.parse(nodes.status.textContent);assert.equal(result.downloaded.length,2);assert.match(result.errors.N54,/missing/);
 assert.deepEqual(exports,['N53','N54','N55']);assert.equal(result.ok,false);
});
