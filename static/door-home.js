(() => {
  "use strict";
  const box = document.getElementById("qr-door-controls");
  const button = document.getElementById("qr-door-relock");
  const status = document.getElementById("qr-door-status");
  if (!box || !button || !status) return;
  let generation = 0, checking = false, lastEditable = null;
  const banner = document.getElementById("qr-door-mode");
  function render(data) {
    box.hidden = !data.can_relock;
    lastEditable = Boolean(data.door_editable);
    if (banner) {
      banner.hidden = false;
      if (data.door_phase === "fault" && data.can_relock)
        banner.textContent = "\u611f\u61c9\u6216\u9580\u9396\u7570\u5e38\uff0c\u5df2\u505c\u6b62\u7de8\u8f2f\uff0c\u8acb\u78ba\u8a8d\u95dc\u9580\u5f8c\u624b\u52d5\u4e0a\u9396\u3002";
      else if (data.door_editable && data.door_phase === "awaiting_open")
        banner.textContent = "\u89e3\u9396\u6210\u529f\uff0c\u8acb\u65bc " + data.door_seconds_remaining + " \u79d2\u5167\u958b\u9580\u3002";
      else if (data.door_editable && data.door_phase === "opened")
        banner.textContent = "\u9580\u5df2\u958b\u904e\uff1a\u53ef\u7de8\u8f2f\uff0c\u95dc\u9580\u5f8c\u81ea\u52d5\u4e0a\u9396\u3002";
      else if (data.door_editable)
        banner.textContent = "\u89e3\u9396\u4e2d\uff1a\u53ef\u7de8\u8f2f\u98df\u7269\u3002";
      else if (data.door_in_use)
        banner.textContent = "\u51b0\u7bb1\u4f7f\u7528\u4e2d\uff1a\u6b64\u5e33\u865f\u53ea\u80fd\u67e5\u770b\u3002";
      else
        banner.textContent = "\u9396\u9580\uff1a\u53ea\u80fd\u67e5\u770b\uff0c\u6383\u63cf QR \u89e3\u9396\u5f8c\u624d\u80fd\u7de8\u8f2f\u3002";
    }
  }
  window.LSADoorAccess = {render};
  function clear() { ++generation; box.hidden = true; }
  document.getElementById("logout")?.addEventListener("click", clear);
  async function check() {
    if (checking || document.hidden) return;
    checking = true;
    const now = ++generation;
    try {
      const res = await fetch("/api/door/grant", {credentials:"same-origin", cache:"no-store"});
      const data = await res.json();
      if (now === generation && res.ok) {
        const changed = lastEditable !== null && lastEditable !== Boolean(data.door_editable);
        render(data);
        if (changed) window.LSADoorAccess.onchange?.(data);
      }
    } catch {
      if (now === generation) {
        const changed = lastEditable === true;
        const data = {door_editable:false, can_relock:false, door_in_use:true, door_phase:"fault"};
        render(data);
        if (changed) window.LSADoorAccess.onchange?.(data);
      }
    } finally { checking = false; }
  }
  button.addEventListener("click", async () => {
    if (button.disabled || !confirm("\u8acb\u78ba\u8a8d\u51b0\u7bb1\u9580\u5df2\u95dc\u9589\uff0c\u8981\u4e0a\u9396\u55ce\uff1f")) return;
    button.disabled = true;
    try {
      const res = await fetch("/api/door/relock", {method:"POST", credentials:"same-origin",
        headers:{"Content-Type":"application/json"}, body:"{}", cache:"no-store"});
      const data = await res.json();
      if (!res.ok || !data.ok) {
        if (data.error === "operation_busy") {
          status.textContent = "\u8acb\u5148\u78ba\u8a8d\u6216\u53d6\u6d88\u6b63\u5728\u8655\u7406\u7684\u98df\u7269\u64cd\u4f5c\u3002";
          button.disabled = false; return;
        }
        if (data.error === "door_open") {
          status.textContent = "\u8acb\u5148\u95dc\u9580\uff0c\u78ba\u8a8d\u92c1\u7b94\u63a5\u89f8\u5f8c\u518d\u4e0a\u9396\u3002";
          button.disabled = false; return;
        }
        throw new Error(data.error || "failed");
      }
      status.textContent = "\u5df2\u767c\u9001\u4e0a\u9396\u6307\u4ee4\u3002";
      button.hidden = true;
      location.reload();
    } catch {
      status.textContent = "\u4e0a\u9396\u672a\u78ba\u8a8d\uff0c\u8acb\u91cd\u8a66\u6216\u91cd\u65b0\u6383\u63cf QR\u3002";
      button.disabled = false;
    }
  });
  check();
  setInterval(check, 1000);
})();
