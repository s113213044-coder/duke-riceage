const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const code=fs.readFileSync('static/door.js','utf8');
const token='a'.repeat(64);
const wait=()=>new Promise(resolve=>setImmediate(resolve));
function setup(hash,initialLogin=true){
  let signedIn=initialLogin;
  const calls=[],elements={};
  for (const name of ['status','door-login','door-lock','door-user','door-password']) {
    elements[name]={hidden:true,disabled:false,value:'testpass123',events:{},addEventListener(k,f){this.events[k]=f},reset(){}};
  }
  const context={document:{getElementById:n=>elements[n]},location:{hash,pathname:'/door',replace(url){calls.push(['navigate',url])}},
    history:{replaceState(){}},URLSearchParams,confirm:()=>true,
    fetch:async(path,options)=>{
      const body=options.body?JSON.parse(options.body):undefined; calls.push([path,body]);
      if(path==='/api/login'){signedIn=true;return {ok:true,json:async()=>({})};}
      if(!signedIn)return {ok:false,json:async()=>({error:'login_required'})};
      return {ok:true,json:async()=>({ok:true})};
    }};
  vm.runInNewContext(code,context);
  return {calls,elements};
}
test('logged-in printed QR sends only one unlock',async()=>{
  const {calls,elements}=setup('#token='+token);
  await wait();
  assert.deepEqual(JSON.parse(JSON.stringify(calls)),[['/api/state',null],['/api/door/command',{token,action:'unlock'}],['navigate','/']]);
  assert.equal(elements['door-lock'].hidden,false);
  await elements['door-lock'].events.click();
  assert.equal(calls.at(-1)[1].action,'lock');
});
test('login required, then unlock after login',async()=>{
  const {calls,elements}=setup('#token='+token,false);
  await wait();assert.equal(elements['door-login'].hidden,false);
  assert.equal(calls.length,1);
  await elements['door-login'].events.submit({preventDefault(){}});
  assert.equal(calls.at(-2)[1].action,'unlock');assert.deepEqual(calls.at(-1),['navigate','/']);
});
test('ordinary visit does not send door requests',async()=>{
  const {calls}=setup('');await wait();assert.equal(calls.length,0);
});
