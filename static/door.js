(() => {
  "use strict";
  const status = document.getElementById("status");
  const login = document.getElementById("door-login");
  const lock = document.getElementById("door-lock");
  const errors = {sensor_unavailable:"\u92c1\u7b94\u611f\u61c9\u7570\u5e38\uff0c\u8acb\u6aa2\u67e5\u63a5\u7dda\u3002",login_required:"請先登入冰箱帳號。", invalid_credentials:"帳號或密碼不正確。",
    invalid_door_code:"QR Code 無效，請重新掃描。", door_not_configured:"門鎖尚未設定。",
    door_unavailable:"舵機未完成動作，請稍後重新掃描。", invalid_origin:"請使用正式 HTTPS 網址。"};
  let token = new URLSearchParams(location.hash.slice(1)).get("token");
  if (location.hash) history.replaceState(null, "", location.pathname);
  let busy = false, attempted = false;
  const say = text => { status.textContent = text; };
  async function api(path, body) {
    const response = await fetch(path, {method:body===undefined?"GET":"POST",
      headers:body===undefined?{}:{"Content-Type":"application/json"},
      body:body===undefined?undefined:JSON.stringify(body),credentials:"same-origin",cache:"no-store"});
    const data = await response.json();
    if (!response.ok) throw Object.assign(new Error(errors[data.error] || "連線或門鎖操作失敗。"), {code:data.error});
    return data;
  }
  async function unlock() {
    if (attempted || busy) return;
    busy=true;
    try {
      await api("/api/state");
      attempted=true; login.hidden=true;
      say("正在解鎖…");
      const result = await api("/api/door/command", {token,action:"unlock"});
      say("已送出解鎖動作，請拉開冰箱門。"); lock.hidden=result.action==="view";
      if(result.action==="view") say("\u51b0\u7bb1\u6b63\u7531\u4ed6\u4eba\u4f7f\u7528\uff0c\u53ea\u80fd\u67e5\u770b\u3002");
      location.replace("/");
    } catch (error) {
      if (error.code==="login_required") {login.hidden=false;say("首次請登入，登入後自動解鎖。");}
      else say(error.message || "無法解鎖，請重新掃描。");
    } finally {busy=false;}
  }
  login.addEventListener("submit",async event=>{
    event.preventDefault(); if(busy)return; busy=true;
    try {await api("/api/login",{username:document.getElementById("door-user").value.trim(),
      password:document.getElementById("door-password").value});login.reset();}
    catch(error){say(error.message);return;}finally{busy=false;}
    await unlock();
  });
  lock.addEventListener("click",async()=>{
    if(busy || !confirm("已確認冰箱門完全關好？"))return;
    busy=lock.disabled=true;
    try {await api("/api/door/command",{token,action:"lock"});say("已送出鎖門動作。");lock.hidden=true;token=null;}
    catch(error){say(error.message);}finally{busy=lock.disabled=false;}
  });
  if(typeof token==="string" && /^[0-9a-f]{64}$/.test(token))unlock();
  else say("請掃描冰箱上的專用解鎖 QR Code。");
})();
