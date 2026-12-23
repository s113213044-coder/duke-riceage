const { test } = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const code = fs.readFileSync("static/door-home.js", "utf8");
const tick = () => new Promise(resolve => setImmediate(resolve));
function setup(grant, ok=true) {
 const calls=[], elements={};
 for (const id of ["qr-door-controls","qr-door-relock","qr-door-status","logout"])
   elements[id]={hidden:id==="qr-door-controls",disabled:false,textContent:"",handlers:{},
   addEventListener(name,fn){this.handlers[name]=fn}};
 vm.runInNewContext(code,{window:{},setInterval(){},location:{reload(){}},document:{getElementById:id=>elements[id]},confirm:()=>true,
   fetch:async (path, opts)=>{calls.push([path,opts.method||"GET"]);
    return {ok:path==="/api/door/grant"||ok,json:async()=>path==="/api/door/grant"?{can_relock:grant}:{ok}}}});
 return {calls,elements};
}
test("ordinary page only checks grant, never actuates",async()=>{
 const {calls,elements}=setup(false);
 await tick();assert.equal(elements["qr-door-controls"].hidden,true);
 assert.deepEqual(calls,[["/api/door/grant","GET"]]);
});
test("QR-granted page exposes deliberate manual lock",async()=>{
 const {calls,elements}=setup(true);
 await tick();assert.equal(elements["qr-door-controls"].hidden,false);
 await elements["qr-door-relock"].handlers.click();
 assert.deepEqual(calls,[["/api/door/grant","GET"],["/api/door/relock","POST"]]);
 assert.equal(elements["qr-door-relock"].hidden,true);
});
test("failed lock stays available for retry",async()=>{
 const {elements}=setup(true,false);
 await tick();await elements["qr-door-relock"].handlers.click();
 assert.equal(elements["qr-door-relock"].disabled,false);
 assert.equal(elements["qr-door-relock"].hidden,false);
});

test("automatic lock status makes inventory read-only without sending another command",async()=>{
  const calls=[], els={}, win={};let interval, active=true, changed;
  for (const id of ["qr-door-controls","qr-door-relock","qr-door-status","qr-door-mode","logout"])
    els[id]={hidden:true,disabled:false,textContent:"",addEventListener(){}};
  vm.runInNewContext(code,{window:win,location:{reload(){}},document:{getElementById:id=>els[id]},
    setInterval:f=>{interval=f},confirm:()=>true,fetch:async(path,opts)=>{
      calls.push([path,opts.method||"GET"]);return {ok:true,json:async()=>({can_relock:active,door_editable:active,door_phase:active?"awaiting_open":"locked",door_seconds_remaining:8})};
    }});
  await tick();
  win.LSADoorAccess.onchange=data=>{changed=data.door_editable};
  active=false;await interval();await tick();
  assert.equal(changed,false);assert.equal(els["qr-door-controls"].hidden,true);
  assert.deepEqual(calls,[["/api/door/grant","GET"],["/api/door/grant","GET"]]);
});
