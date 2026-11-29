const test=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
const source=fs.readFileSync(__dirname+'/desktop_bootstrap.js','utf8');
test('an update refreshes the launch page for a fresh handshake',async()=>{
 let refresh;
 vm.runInNewContext(source,{URL,location:{href:'http://127.0.0.1:8765/runner/connect?token=test'},
  chrome:{runtime:{sendMessage:async()=>({ok:true,reloadExtension:true})}},
  document:{createElement:tag=>({tag}),head:{append:element=>{refresh=element;}}}});
 await new Promise(resolve=>setImmediate(resolve));
 assert.equal(refresh.tag,'meta');
 assert.equal(refresh.httpEquiv,'refresh');
 assert.equal(refresh.content,'3');
});
test('startup handshake retries failed delivery and stops after acknowledgement',async()=>{
 let calls=0;
 vm.runInNewContext(source,{URL,location:{href:'http://127.0.0.1:8765/runner/connect?token=test'},
  chrome:{runtime:{sendMessage:async message=>{assert.equal(message.type,'desktop_bootstrap');if(++calls===1)throw Error('worker starting');return {ok:true};}}},
  setTimeout:fn=>fn(),document:{createElement:()=>({}),body:{append:()=>assert.fail('Connection recovered')}}});
 await new Promise(resolve=>setImmediate(resolve));
 assert.equal(calls,2);
});
test('failed handshake stops after four attempts with a visible error',async()=>{
 let calls=0,shown='';
 vm.runInNewContext(source,{URL,location:{href:'http://127.0.0.1:8765/runner/connect?token=test'},
  chrome:{runtime:{sendMessage:async()=>{calls++;throw Error('unavailable');}}},setTimeout:fn=>fn(),
  document:{createElement:()=>({}),body:{append:p=>shown=p.textContent}}});
 await new Promise(resolve=>setImmediate(resolve));
 assert.equal(calls,4);assert.match(shown,/Extension connection failed/);
});
