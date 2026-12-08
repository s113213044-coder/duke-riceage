const byId = (id) => document.getElementById(id);
const accountForm = byId("account-form");
const itemForm = byId("item-form");
const photo = byId("photo");
const dateScanStatus = byId("date-scan-status") || document.createElement("small");
if (!dateScanStatus.isConnected) {
  dateScanStatus.id = "date-scan-status";
  dateScanStatus.setAttribute("role", "status");
  byId("date-preview").after(dateScanStatus);
}
let current;
let selection;
let loading = false;
let selectedArea = "all";
let datePhotoUrl;
let shelfLife;
let detectedDates;
let kindPicked = false;
let dateEdited = false;
let dateResult;
let estimateRevision = 0;
let estimateTimer;
let dateScanRevision = 0;
let scanningDate = false;
let dateScanToken;
const pendingDialog = byId("pending-dialog");
pendingDialog.addEventListener("cancel", event => event.preventDefault());
const areaButtons = [...document.querySelectorAll("[data-area]")];
const errors = {
  invalid_credentials: "帳號或密碼不正確。",
  passkey_origin: "請從支援通行密鑰的 HTTPS 網址開啟網站。",
  passkey_verification: "通行密鑰驗證失敗，請重試或使用帳密登入。",
  passkey_exists: "這把通行密鑰已設定。",
  passkey_cancelled: "通行密鑰尚未完成。如果沒有出現確認畫面，請用 Safari 並檢查密碼與通行密鑰的自動填寫設定。",
  invalid_username: "請輸入 2 到 32 字的帳號，可用文字、數字、底線、點或連字號。",
  invalid_password: "密碼長度需為 8 到 128 字。",
  username_taken: "這個帳號已存在，請登入或換個名稱。",
  registration_closed: "目前不開放建立帳號，請向管理員索取帳號。",
  invalid_invite_code: "邀請碼不正確，請向管理員確認。",
  too_many_attempts: "登入失敗次數過多，請 15 分鐘後再試。",
  too_many_register_attempts: "邀請碼錯誤次數過多，暫停註冊 15 分鐘，請稍後再試。",
  scanner_busy: "辨識服務正在處理其他照片，請稍後再試。",
  database_busy: "系統忙碌中，請稍後再試。",
  has_private_items: "冰箱裡還有你的私人食物，請先取出再刪除帳號。",
  product_not_found: "找不到這個商品。",
  login_required: "請先登入。",
  invalid_image: "請拍攝或選擇 JPG 或 PNG 圖片。",
  image_too_large: "圖片尺寸過大，請改用較小的圖片。",
  upload_too_large: "檔案超過 16 MB，請改用較小的圖片。",
  barcode_not_found: "找不到條碼。請靠近並對焦，拍下完整條紋和左右留白，也可直接輸入條碼下方的數字。",
  invalid_barcode: "條碼位數或檢查碼有誤，請核對包裝上的數字。",
  multiple_barcodes: "找到多個條碼，請只拍一個商品。",
  decoder_unavailable: "條碼辨識服務暫時無法使用。",
  ocr_unavailable: "效期辨識服務暫時無法使用，請手動輸入。",
  product_name_required: "請輸入商品名稱。",
  invalid_expiry_date: "請選擇有效的效期。",
  invalid_manufactured_on: "請核對製造日期，製造日期應早於或等於有效期限。",
  invalid_shelf_life: "要記住保存期限，請輸入製造日期及晚於製造日的有效期限。",
  shelf_life_mismatch: "手動改過的效期和計算結果不同，請重新計算或取消保存期限。",
  shelf_life_unknown: "這個商品還沒有保存期限資料。",
  invalid_storage_area: "請選擇冰箱分區。",
  operation_busy: "已有一筆待確認操作，請等該筆完成或取消。",
  access_denied: "權限不足。這件私人食物或這筆操作不屬於你。",
  inventory_not_found: "這件食物已不在庫存中。",
  operation_finished: "這筆操作已結束。",
  invalid_field: "送出的資料格式不正確，請重新整理頁面後再試。",
};

function show(text, isError = false) {
  const message = byId("message");
  message.textContent = text;
  message.toggleAttribute("data-error", isError);
  if (pendingDialog.open) byId("pending-error").textContent = isError ? text : "";
}

async function api(path, options = {}) {
  const response = await fetch("/api" + path, options);
  const data = await response.json();
  if (!response.ok && !options.acceptError?.includes(data.error)) {
    throw new Error(errors[data.error] || "操作失敗，請再試一次。", { cause: data.error });
  }
  return data;
}

function post(path, body = {}) {
  return api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
}

function upload(path, file, acceptError = [], fields = {}) {
  const form = new FormData();
  form.set("photo", file);
  for (const [name, value] of Object.entries(fields)) form.set(name, value);
  return api(path, { method: "POST", body: form, acceptError });
}

function requestId() {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

function renderItems(items) {
  const list = byId("inventory");
  const mine = byId("inventory-filter").value === "mine";
  const scoped = mine ? items.filter((item) => item.mine) : items;
  const visible = selectedArea === "all" ? scoped : scoped.filter((item) => item.storage_area === selectedArea);
  for (const button of areaButtons) {
    const area = button.dataset.area;
    button.setAttribute("aria-pressed", String(selectedArea === area));
    const count = button.querySelector("small");
    if (count) count.textContent = scoped.filter((item) => item.storage_area === area).length + " 件";
  }
  list.replaceChildren();
  if (!visible.length) {
    const text = selectedArea !== "all" ? "這個分區目前沒有符合的商品。" :
      mine ? "目前沒有自己登錄的在庫商品。" : "目前沒有食物。";
    list.append(document.createTextNode(text));
  }
  for (const item of visible) {
    const row = document.createElement("li");
    row.className = "row";
    const label = document.createElement("span");
    label.textContent = item.name;
    const detail = document.createElement("small");
    detail.textContent = "#" + item.inventory_id + " · " + (item.expiry_date || "未填效期") +
      " · " + current.storage_areas[item.storage_area] + (item.private ? " · 私人" : " · 共用");
    label.append(detail);
    const button = document.createElement("button");
    button.className = "secondary";
    button.textContent = item.can_take ? "申請取出" : "私人食物";
    button.disabled = !item.can_take || current.busy;
    button.addEventListener("click", () => run(async () => {
      await post("/operations", { action: "out", request_id: requestId(), inventory_id: item.inventory_id });
      await refresh();
      show("");
    }));
    row.append(label, button);
    if (item.can_edit_expiry || item.can_rename) {
      const edit = document.createElement("button");
      edit.className = "secondary";
      edit.textContent = "修改";
      edit.addEventListener("click", () => run(() => editItem(item)));
      row.append(edit);
    }
    list.append(row);
  }
}

async function editItem(item) {
  const changes = [];
  if (item.can_edit_expiry) {
    const expiry = prompt("修改 " + item.name + " 的效期（YYYY-MM-DD），不改請按取消", item.expiry_date || "");
    if (expiry !== null && expiry.trim() && expiry.trim() !== item.expiry_date) {
      await post("/inventory/" + item.inventory_id + "/expiry", { expiry_date: expiry.trim() });
      changes.push("效期");
    }
  }
  if (item.can_rename) {
    const name = prompt("修改商品名稱（同條碼的商品都會改），不改請按取消", item.name);
    if (name !== null && name.trim() && name.trim() !== item.name) {
      await post("/products/" + item.barcode + "/name", { name: name.trim() });
      changes.push("品名");
    }
  }
  await refresh();
  show(changes.length ? "已修改" + changes.join("和") + "。" : "");
}

byId("account-settings-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const current_password = byId("current-password").value;
  run(async () => {
    if (event.submitter?.value === "delete") {
      if (!confirm("確定刪除帳號？刪除後無法復原，操作紀錄會顯示為「已刪除」。")) return;
      await post("/account/delete", { password: current_password });
      byId("account-settings-form").reset();
      signedOut();
      show("帳號已刪除。");
      return;
    }
    const new_password = byId("new-password").value;
    if (new_password.length < 8) throw new Error(errors.invalid_password, { cause: "invalid_password" });
    await post("/account/password", { current_password, new_password });
    byId("account-settings-form").reset();
    byId("account-settings").open = false;
    show("密碼已修改，其他裝置需要重新登入。");
  });
});

byId("inventory-filter").addEventListener("change", () => {
  if (current) renderItems(current.items);
});
for (const button of areaButtons) {
  button.addEventListener("click", () => {
    selectedArea = button.dataset.area;
    if (current) renderItems(current.items);
  });
}

function render(state) {
  current = state;
  accountForm.hidden = true;
  byId("fridge").hidden = false;
  byId("logout").hidden = false;
  byId("admin-link").hidden = !state.admin_access;
  byId("account").textContent = state.username;
  const light = byId("light");
  light.dataset.color = state.light.color;
  light.textContent = { red: "紅燈 · 有食物逾期", yellow: "黃燈 · 有食物即將到期", off: "無效期警示" }[state.light.color];
  const op = state.pending;
  byId("pending").hidden = !state.busy || Boolean(op);
  const minutes = Math.floor(state.pending_timeout / 60), seconds = state.pending_timeout % 60;
  byId("pending-timeout").textContent = (minutes ? minutes + (seconds ? " 分 " : " 分鐘") : "") + (seconds ? seconds + " 秒" : "");
  byId("admin-release").hidden = !state.blocking_operation || Boolean(op);
  byId("pending-details").textContent = op
    ? (op.action === "in" ? "入庫 " : "取出 ") + op.name + " · " + state.storage_areas[op.storage_area] +
      (op.expiry_date ? " · " + op.expiry_date : "")
    : "";
  byId("confirm").textContent = op?.action === "in" ? "確認入庫" : "確認取出";
  if (op && !pendingDialog.open) {
    stopLiveScan();
    byId("pending-error").textContent = "";
    pendingDialog.showModal();
  } else if (!op && pendingDialog.open) {
    pendingDialog.close();
  }
  byId("check-in").hidden = state.busy;
  renderItems(state.items);
  const history = byId("history");
  history.replaceChildren();
  if (!state.history.length) history.append(document.createTextNode("目前沒有紀錄。"));
  for (const entry of state.history) {
    const row = document.createElement("li");
    row.textContent = (entry.status === "cancelled" ? "已取消" : "已確認") +
      (entry.action === "in" ? "入庫 " : "取出 ") + entry.name +
      (entry.inventory_id ? " · #" + entry.inventory_id : "");
    const time = document.createElement("small");
    time.textContent = "操作者 " + entry.operator + " · " +
      new Date(entry.finished_at).toLocaleString("zh-TW", { timeZone: "Asia/Taipei" });
    row.append(time);
    history.append(row);
  }
}

function signedOut() {
  if (pendingDialog.open) pendingDialog.close();
  passkeySettings.open = false;
  byId("passkey-form").reset();
  byId("account-settings").open = false;
  byId("account-settings-form").reset();
  clearPasskeySetup();
  current = null;
  stopLiveScan();
  clearItem();
  byId("inventory-filter").value = "all";
  selectedArea = "all";
  accountForm.hidden = false;
  byId("fridge").hidden = true;
  byId("logout").hidden = true;
  byId("admin-link").hidden = true;
}

async function refresh() {
  try {
    render(await api("/state"));
  } catch (error) {
    if (error.cause !== "login_required") throw error;
    signedOut();
  }
}

async function run(task, status = "") {
  if (loading) return;
  loading = true;
  if (status) show(status);
  try {
    await task();
  } catch (error) {
    show(error.cause ? error.message : "連線或操作未完成，請稍後重試。", true);
    if (current && error.cause !== "ocr_unavailable") {
      try { await refresh(); } catch { /* Keep the current state until the connection returns. */ }
    }
  } finally {
    loading = false;
  }
}

accountForm.addEventListener("submit", (event) => {
  event.preventDefault();
  run(async () => {
    await post("/" + (event.submitter?.value || "login"), {
      username: byId("username").value.trim(), password: byId("password").value,
      invite_code: byId("invite-code").value.trim(),
    });
    accountForm.reset();
    await refresh();
    show("");
  });
});

byId("admin-release").addEventListener("click", () => run(async () => {
  if (!current?.blocking_operation || !confirm("取消另一個帳號尚未確認的操作？")) return;
  await post("/operations/" + current.blocking_operation + "/cancel");
  await refresh();
  show("已取消卡住的操作。");
}));

byId("logout").addEventListener("click", () => run(async () => {
  await post("/logout");
  signedOut();
  show("");
}));

const passkeyLogin = byId("passkey-login");
const passkeySettings = byId("passkey-settings");
const passkeySave = byId("passkey-save-on-device");
const onPasskeyOrigin = location.origin === byId("app").dataset.passkeyOrigin;
const inLine = /\bLine\//i.test(navigator.userAgent);
const passkeysAvailable = onPasskeyOrigin && !inLine && window.isSecureContext
  && Boolean(window.PublicKeyCredential);
passkeyLogin.hidden = passkeySettings.hidden = !passkeysAvailable;
byId("passkey-browser-help").hidden = !onPasskeyOrigin || !inLine;
let preparedPasskey;

function clearPasskeySetup() {
  preparedPasskey = undefined;
  passkeySave.hidden = true;
}

function decodePasskeyBytes(value) {
  return Uint8Array.from(atob(value.replace(/-/g, "+").replace(/_/g, "/")), char => char.charCodeAt(0));
}

function encodePasskeyBytes(value) {
  return btoa(Array.from(new Uint8Array(value), char => String.fromCharCode(char)).join(""))
    .replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function decodePasskeyOptions(options) {
  options.challenge = decodePasskeyBytes(options.challenge);
  if (options.user) options.user.id = decodePasskeyBytes(options.user.id);
  for (const list of [options.allowCredentials || [], options.excludeCredentials || []]) {
    for (const credential of list) credential.id = decodePasskeyBytes(credential.id);
  }
  return options;
}

async function finishPasskey(action, options) {
  let credential;
  try {
    const request = { publicKey: decodePasskeyOptions(options) };
    credential = action === "register" ? await navigator.credentials.create(request)
      : await navigator.credentials.get(request);
  } catch (error) {
    const messages = {
      InvalidStateError: "這支裝置已有此網站的通行密鑰，可先試用通行密鑰登入。",
      NotSupportedError: "這個瀏覽器或密碼管理工具不支援此通行密鑰，請用 Safari 開啟。",
      SecurityError: "這個頁面無法使用通行密鑰，請在 Safari 直接開啟冰箱的 HTTPS 網址。",
    };
    throw new Error(messages[error.name] || errors.passkey_cancelled, { cause: "passkey_cancelled" });
  }
  if (!credential) throw new Error(errors.passkey_cancelled, { cause: "passkey_cancelled" });
  const response = {};
  for (const field of ["attestationObject", "clientDataJSON", "authenticatorData", "signature", "userHandle"]) {
    if (credential.response[field]) response[field] = encodePasskeyBytes(credential.response[field]);
  }
  return post("/passkeys/" + action + "/verify", {
    id: credential.id, type: credential.type, rawId: encodePasskeyBytes(credential.rawId), response,
  });
}

passkeyLogin.addEventListener("click", () => run(async () => {
  await finishPasskey("login", await post("/passkeys/login/options"));
  await refresh();
  show("");
}, "正在使用通行密鑰登入…"));

byId("passkey-form").addEventListener("submit", async event => {
  event.preventDefault();
  if (loading) return;
  const password = byId("passkey-password").value;
  const remove = event.submitter?.value === "remove";
  const form = event.currentTarget;
  form.reset();
  clearPasskeySetup();
  if (remove && !window.confirm("撤銷這個帳號的所有通行密鑰？之後仍可用帳密登入。")) return;
  const buttons = form.querySelectorAll("button");
  buttons.forEach(button => { button.disabled = true; });
  try {
    await run(async () => {
      if (remove) {
        await post("/passkeys/remove", { password });
        show("已撤銷這個帳號的所有通行密鑰。");
      } else {
        preparedPasskey = await post("/passkeys/register/options", { password });
        passkeySave.hidden = false;
        show("密碼確認完成，請點「在手機上儲存通行密鑰」。");
      }
    });
  } finally {
    buttons.forEach(button => { button.disabled = false; });
  }
});

passkeySave.addEventListener("click", () => run(async () => {
  if (!preparedPasskey) return;
  const options = preparedPasskey;
  clearPasskeySetup();
  await finishPasskey("register", options);
  passkeySettings.open = false;
  show("通行密鑰已設定。下次可用它登入。");
}));

const observedDate = byId("observed-date");
const dateKind = byId("date-kind");
const periodAmount = byId("period-amount");
const periodUnit = byId("period-unit");
const dateChoice = byId("date-choice");

function setDatePreview(file) {
  const preview = byId("date-preview");
  if (datePhotoUrl) URL.revokeObjectURL(datePhotoUrl);
  datePhotoUrl = file ? URL.createObjectURL(file) : null;
  preview.hidden = !datePhotoUrl;
  if (datePhotoUrl) preview.src = datePhotoUrl;
  else preview.removeAttribute("src");
}

function showDateResult(expiry = "", info = "", period = null, manufactured = null) {
  dateResult = expiry ? { expiry, period, manufactured } : null;
  byId("expiry").value = expiry || "—";
  byId("estimate-info").textContent = info;
  byId("request-in").disabled = scanningDate || !dateResult;
}

function updateDateResult() {
  const revision = ++estimateRevision;
  clearTimeout(estimateTimer);
  const kind = dateKind.value;
  const observed = observedDate.value;
  const firstManufacture = kind === "manufacture" && !shelfLife;
  byId("custom-period").hidden = !firstManufacture;
  periodAmount.required = firstManufacture;
  periodAmount.disabled = periodUnit.disabled = !firstManufacture;
  if (!observed || !kind) {
    showDateResult();
    return;
  }
  if (kind === "expiry") {
    showDateResult(observed);
    return;
  }

  const period = firstManufacture && periodAmount.value && periodAmount.validity.valid
    ? { period: Number(periodAmount.value), unit: periodUnit.value }
    : null;
  if (!shelfLife && !period) {
    showDateResult("", "填一次保存期限，確認入庫後會記住。");
    return;
  }

  const query = new URLSearchParams({ manufactured_on: observed });
  if (period) {
    query.set("period", period.period);
    query.set("unit", period.unit);
  }
  const path = "/products/" + selection.barcode + "/expiry-estimate?" + query;
  showDateResult("", "正在計算截止日期…");
  estimateTimer = setTimeout(async () => {
    try {
      const result = await api(path);
      if (revision !== estimateRevision) return;
      showDateResult(result.expiry_date, shelfLife ? "依已保存的期限推算" : "確認入庫後會記住這個保存期限",
        period, observed);
    } catch (error) {
      if (revision === estimateRevision) showDateResult("", error.cause ? error.message : "暫時無法計算，請修改日期後重試。");
    }
  }, 180);
}

function showCandidates() {
  if (!detectedDates) {
    dateChoice.replaceChildren();
    byId("candidates").hidden = true;
    return [];
  }
  const { expiry, manufacture, unlabeled } = detectedDates;
  const kind = dateKind.value;
  const preferred = detectedDates[kind];
  const other = kind === "expiry" ? manufacture : expiry;
  const dates = kind
    ? (preferred.length ? preferred : unlabeled.length ? unlabeled : other)
    : [...new Set([...expiry, ...manufacture, ...unlabeled])].sort();
  dateChoice.replaceChildren(new Option("選擇日期", ""));
  for (const date of dates) dateChoice.add(new Option(date, date));
  byId("candidates").hidden = dates.length < 2;
  if (!dateEdited) observedDate.value = dates.length === 1 ? dates[0] : "";
  if (dates.includes(observedDate.value)) dateChoice.value = observedDate.value;
  return dates;
}

function readDateResult(result) {
  dateScanToken = result.date_scan_token;
  const datesFromApi = result.date_candidates || [];
  const manufactured = result.manufacture_candidates || [];
  detectedDates = result.observed_dates || {
    expiry: [], manufacture: manufactured,
    unlabeled: datesFromApi.filter((date) => !manufactured.includes(date)),
    month_days: result.manufacture_month_days || [],
  };
  dateEdited = false;
  if (!kindPicked) {
    dateKind.value = !detectedDates.expiry.length && (detectedDates.manufacture.length || shelfLife)
      ? "manufacture" : "expiry";
  }
  const dates = showCandidates();
  updateDateResult();
  const status = dateScanStatus;
  if (dates.length) {
    status.textContent = result.from_correction ? "已帶入這張照片上次確認的日期，請核對。"
      : result.date_review_kinds?.includes(dateKind.value) ? "這個辨識結果曾被修正，請仔細核對包裝。"
      : dates.length === 1 ? "已填入 " + dates[0] + "，請核對。" : "讀到多個日期，請選擇或修正。";
  } else if (detectedDates?.month_days.length) {
    status.textContent = "讀到月日 " + detectedDates.month_days.join("、") + "，請補上完整日期。";
  } else {
    status.textContent = datePhotoUrl ? "這張照片未讀到完整日期，請重拍或手動填寫。" : "";
  }
  show("");
}

dateKind.addEventListener("change", () => {
  kindPicked = true;
  showCandidates();
  updateDateResult();
});
observedDate.addEventListener("input", () => {
  dateEdited = true;
  updateDateResult();
});
dateChoice.addEventListener("change", () => {
  if (!dateChoice.value) return;
  observedDate.value = dateChoice.value;
  dateEdited = true;
  updateDateResult();
});
periodAmount.addEventListener("input", updateDateResult);
periodUnit.addEventListener("change", updateDateResult);

function setProduct(result) {
  selection = { barcode: result.barcode, request_id: requestId() };
  shelfLife = result.shelf_life;
  byId("product").textContent = result.name ? result.name + " · " + result.barcode : result.barcode;
  byId("new-product").hidden = Boolean(result.name);
  byId("name").required = !result.name;
  itemForm.hidden = false;
  readDateResult(result);
}

function clearItem() {
  closeCropper();
  itemForm.hidden = true;
  itemForm.reset();
  setDatePreview();
  ++dateScanRevision;
  scanningDate = false;
  dateScanStatus.textContent = "";
  selection = null;
  shelfLife = null;
  detectedDates = null;
  dateScanToken = undefined;
  dateEdited = false;
  kindPicked = false;
  showCandidates();
  updateDateResult();
}

function scanFile(input) {
  const file = input.files[0];
  input.value = "";
  if (!file) return;
  stopLiveScan();
  run(async () => {
    clearItem();
    await setProduct(await upload("/scan", file, ["product_not_found"], { barcode_only: "1" }));
  }, "正在辨識商品…");
}

const gallery = byId("gallery-photo");
photo.addEventListener("change", () => scanFile(photo));
gallery.addEventListener("change", () => scanFile(gallery));
byId("gallery-button").addEventListener("click", () => gallery.click());

async function loadProductByBarcode(barcode) {
  clearItem();
  const result = await api("/products/" + encodeURIComponent(barcode), { acceptError: ["product_not_found"] });
  setProduct(result);
}

byId("barcode-form").addEventListener("submit", (event) => {
  event.preventDefault();
  stopLiveScan();
  const barcode = byId("manual-barcode").value;
  run(() => loadProductByBarcode(barcode), "正在查詢商品…");
});

const liveScanButton = byId("start-live-scan");
const liveScanPanel = byId("live-scan-panel");
const liveScanStatus = byId("live-scan-status");
const liveVideo = byId("scan-video");
const liveFormats = ["EAN-13", "EAN-8", "UPC-A"];
let liveScan;
let readerPromise;

function showLiveScanStatus(message = "", error = false) {
  if (liveScanStatus.textContent !== message) liveScanStatus.textContent = message;
  liveScanStatus.hidden = !message;
  liveScanStatus.toggleAttribute("data-error", error);
}

function stopLiveScan() {
  if (liveScan) {
    const { stream, timer } = liveScan;
    liveScan = null;
    clearTimeout(timer);
    stream?.getTracks().forEach(track => track.stop());
  }
  liveVideo.srcObject = null;
  liveScanButton.disabled = false;
  liveScanButton.setAttribute("aria-expanded", "false");
  liveScanPanel.hidden = true;
  showLiveScanStatus();
}

function loadLiveReader() {
  if (!readerPromise) {
    readerPromise = new Promise((resolve, reject) => {
      const script = document.createElement("script");
      script.src = liveScanButton.dataset.reader;
      script.onload = () => {
        script.remove();
        resolve(window.ZXingWASM);
      };
      script.onerror = () => {
        script.remove();
        reject(new Error("scanner_load_failed"));
      };
      document.head.append(script);
    }).then(async reader => {
      await reader.prepareZXingModule({
        overrides: { locateFile: () => liveScanButton.dataset.wasm },
        fireImmediately: true,
      });
      return reader;
    }).catch(error => {
      readerPromise = null;
      throw error;
    });
  }
  return readerPromise;
}

function liveScanError(error) {
  stopLiveScan();
  if (error.name === "NotAllowedError") {
    showLiveScanStatus("請在瀏覽器允許使用相機，再重新開啟鏡頭。", true);
  } else if (error.name === "NotFoundError" || error.name === "NotReadableError") {
    showLiveScanStatus("無法啟動相機。請確認相機可用，或改用拍照辨識。", true);
  } else {
    showLiveScanStatus("即時掃碼暫時無法使用。請重試，或改用拍照辨識。", true);
  }
}

async function scanLiveFrame(scan, reader, context) {
  if (liveScan !== scan) return;
  try {
    const { videoWidth, videoHeight } = liveVideo;
    if (!loading && liveVideo.readyState >= 2 && videoWidth && videoHeight) {
      const width = Math.round(videoWidth * 0.88);
      const height = Math.round(videoHeight * 0.74);
      const scale = Math.min(1, 960 / Math.max(width, height));
      const outputWidth = Math.max(1, Math.round(width * scale));
      const outputHeight = Math.max(1, Math.round(height * scale));
      if (context.canvas.width !== outputWidth || context.canvas.height !== outputHeight) {
        context.canvas.width = outputWidth;
        context.canvas.height = outputHeight;
      }
      context.drawImage(liveVideo, (videoWidth - width) / 2, (videoHeight - height) / 2,
        width, height, 0, 0, outputWidth, outputHeight);
      const hits = await reader.readBarcodes(context.getImageData(0, 0, outputWidth, outputHeight), {
        formats: liveFormats, maxNumberOfSymbols: 2, tryRotate: true, tryHarder: true,
      });
      if (liveScan !== scan) return;
      const codes = new Set(hits.map(hit => hit.text)
        .filter(code => /^(?:[0-9]{8}|[0-9]{12,13})$/.test(code))
        .map(code => code.length === 12 ? code.padStart(13, "0") : code));
      const barcode = codes.size === 1 ? codes.values().next().value : null;
      if (barcode && scan.previous === barcode && !loading) {
        stopLiveScan();
        byId("manual-barcode").value = barcode;
        showLiveScanStatus("已讀取條碼 " + barcode);
        await run(async () => {
          await loadProductByBarcode(barcode);
          itemForm.scrollIntoView({ block: "nearest" });
        }, "正在查詢商品…");
        return;
      }
      scan.previous = barcode;
      showLiveScanStatus(codes.size > 1 ? "請把一個商品的條碼對準畫面中央。" : "把條碼對準畫面中央。");
    }
    scan.timer = setTimeout(() => scanLiveFrame(scan, reader, context), 140);
  } catch (error) {
    if (liveScan === scan) liveScanError(error);
  }
}

liveScanButton.addEventListener("click", async () => {
  if (liveScan || !current) return;
  if (!window.isSecureContext) {
    showLiveScanStatus("請用 HTTPS 網址開啟即時相機，也可以使用下方的拍照辨識。", true);
    return;
  }
  if (!navigator.mediaDevices?.getUserMedia) {
    showLiveScanStatus("請用 Safari 或 Chrome 開啟網站，再試一次。", true);
    return;
  }
  const scan = { stream: null, timer: null, previous: null };
  liveScan = scan;
  liveScanPanel.hidden = false;
  liveScanButton.disabled = true;
  liveScanButton.setAttribute("aria-expanded", "true");
  showLiveScanStatus("正在開啟鏡頭…");
  try {
    const camera = navigator.mediaDevices.getUserMedia({
      audio: false, video: { facingMode: { ideal: "environment" }, width: { ideal: 1280 } },
    }).then(stream => {
      if (liveScan === scan) scan.stream = stream;
      else stream.getTracks().forEach(track => track.stop());
      return stream;
    });
    const [reader, stream] = await Promise.all([loadLiveReader(), camera]);
    if (liveScan !== scan) return;
    for (const track of stream.getVideoTracks()) {
      track.addEventListener("ended", () => {
        if (liveScan === scan) liveScanError({ name: "NotReadableError" });
      }, { once: true });
    }
    liveVideo.srcObject = stream;
    await liveVideo.play();
    if (liveScan !== scan) return;
    const context = document.createElement("canvas").getContext("2d", { willReadFrequently: true });
    scanLiveFrame(scan, reader, context);
  } catch (error) {
    if (liveScan === scan) liveScanError(error);
  }
});

byId("stop-live-scan").addEventListener("click", stopLiveScan);
window.addEventListener("pagehide", stopLiveScan);

const datePhoto = byId("date-photo");
const dateGallery = byId("date-gallery-photo");
const cropper = byId("date-cropper");
const cropCanvas = byId("date-crop-canvas");
const cropUse = byId("date-crop-use");
// Smallest box worth sending, in photo pixels, and the largest side sent.
const CROP_MIN = 16;
const CROP_MAX = 2000;
let crop;

async function scanDateFile(file, region) {
  if (!file || !selection) return;
  const revision = ++dateScanRevision;
  const kind = dateKind.value;
  const status = dateScanStatus;
  dateScanToken = undefined;
  setDatePreview(file);
  scanningDate = true;
  ++estimateRevision;
  clearTimeout(estimateTimer);
  showDateResult();
  status.textContent = region === "crop" ? "正在辨識框選範圍…" : "正在辨識日期…";
  try {
    const result = await upload("/scan-dates", file, [], { kind, region, barcode: selection.barcode });
    if (revision !== dateScanRevision) return;
    scanningDate = false;
    readDateResult(result);
  } catch (error) {
    if (revision !== dateScanRevision) return;
    scanningDate = false;
    updateDateResult();
    status.textContent = error.cause ? error.message : "日期照片未完成上傳，請重拍或手動填寫。";
  }
}

function closeCropper() {
  if (crop) URL.revokeObjectURL(crop.url);
  crop = undefined;
  cropper.hidden = true;
  cropUse.disabled = true;
}

function cropBox() {
  // The dragged box in photo pixels, clamped to the photo.
  if (!crop?.start || !crop.end) return null;
  const { image, scale } = crop;
  const clamp = (value, limit) => Math.min(limit, Math.max(0, Math.round(value * scale)));
  const left = clamp(Math.min(crop.start.x, crop.end.x), image.naturalWidth);
  const right = clamp(Math.max(crop.start.x, crop.end.x), image.naturalWidth);
  const top = clamp(Math.min(crop.start.y, crop.end.y), image.naturalHeight);
  const bottom = clamp(Math.max(crop.start.y, crop.end.y), image.naturalHeight);
  return { left, top, width: right - left, height: bottom - top };
}

function drawCrop() {
  const { image, scale } = crop;
  const context = cropCanvas.getContext("2d");
  const ratio = cropCanvas.width / (image.naturalWidth / scale);
  context.setTransform(1, 0, 0, 1, 0, 0);
  context.drawImage(image, 0, 0, cropCanvas.width, cropCanvas.height);
  const box = cropBox();
  cropUse.disabled = !box || box.width < CROP_MIN || box.height < CROP_MIN;
  if (!box || !box.width || !box.height) return;
  const toCanvas = cropCanvas.width / image.naturalWidth;
  const [x, y, w, h] = [box.left, box.top, box.width, box.height].map((value) => value * toCanvas);
  context.fillStyle = "rgb(0 0 0 / .5)";
  context.beginPath();
  context.rect(0, 0, cropCanvas.width, cropCanvas.height);
  context.rect(x, y, w, h);
  context.fill("evenodd");
  context.lineWidth = Math.max(2, 2 * ratio);
  context.strokeStyle = "#ffd84d";
  context.strokeRect(x, y, w, h);
}

function openCropper(file) {
  if (!file || !selection) return;
  closeCropper();
  const url = URL.createObjectURL(file);
  const image = new Image();
  crop = { file, url, image };
  image.addEventListener("load", () => {
    if (crop?.image !== image) return;
    cropper.hidden = false;
    // Measure the full column width, not the size left from the last photo.
    cropCanvas.style.width = cropCanvas.style.height = "";
    // Browsers apply the photo's EXIF rotation when drawing an <img>.
    const width = cropCanvas.clientWidth || 320;
    const shown = Math.min(width, image.naturalWidth);
    const height = Math.min(window.innerHeight * 0.6, shown * image.naturalHeight / image.naturalWidth);
    const cssWidth = height * image.naturalWidth / image.naturalHeight;
    const dpr = window.devicePixelRatio || 1;
    cropCanvas.style.width = cssWidth + "px";
    cropCanvas.style.height = height + "px";
    cropCanvas.width = Math.round(cssWidth * dpr);
    cropCanvas.height = Math.round(height * dpr);
    crop.scale = image.naturalWidth / cssWidth;
    drawCrop();
    cropper.scrollIntoView({ block: "nearest" });
  }, { once: true });
  image.addEventListener("error", () => {
    if (crop?.image !== image) return;
    closeCropper();
    dateScanStatus.textContent = "無法開啟這張照片，請改用 JPG 或 PNG。";
  }, { once: true });
  image.src = url;
}

function cropPoint(event) {
  const rect = cropCanvas.getBoundingClientRect();
  return {
    x: Math.min(rect.width, Math.max(0, event.clientX - rect.left)),
    y: Math.min(rect.height, Math.max(0, event.clientY - rect.top)),
  };
}

cropCanvas.addEventListener("pointerdown", (event) => {
  if (!crop?.scale) return;
  event.preventDefault();
  cropCanvas.setPointerCapture(event.pointerId);
  crop.start = crop.end = cropPoint(event);
  crop.dragging = true;
  drawCrop();
});
cropCanvas.addEventListener("pointermove", (event) => {
  if (!crop?.dragging) return;
  crop.end = cropPoint(event);
  drawCrop();
});
for (const type of ["pointerup", "pointercancel"]) {
  cropCanvas.addEventListener(type, (event) => {
    if (!crop?.dragging) return;
    crop.end = cropPoint(event);
    crop.dragging = false;
    drawCrop();
  });
}

cropUse.addEventListener("click", () => {
  const box = cropBox();
  if (!crop || !box || box.width < CROP_MIN || box.height < CROP_MIN) return;
  // Cut the box out on the phone so only that part of the photo is uploaded.
  const shrink = Math.min(1, CROP_MAX / Math.max(box.width, box.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(box.width * shrink));
  canvas.height = Math.max(1, Math.round(box.height * shrink));
  canvas.getContext("2d").drawImage(crop.image, box.left, box.top, box.width, box.height,
    0, 0, canvas.width, canvas.height);
  closeCropper();
  canvas.toBlob((blob) => {
    if (!blob) {
      dateScanStatus.textContent = "裁切失敗，請改用整張照片或手動填寫。";
      return;
    }
    scanDateFile(new File([blob], "date-crop.png", { type: "image/png" }), "crop");
  }, "image/png");
});
byId("date-crop-whole").addEventListener("click", () => {
  const file = crop?.file;
  closeCropper();
  scanDateFile(file, "full");
});
byId("date-crop-cancel").addEventListener("click", closeCropper);

for (const input of [datePhoto, dateGallery]) {
  input.addEventListener("change", () => {
    const file = input.files[0];
    input.value = "";
    openCropper(file);
  });
}
byId("date-gallery-button").addEventListener("click", () => dateGallery.click());

itemForm.addEventListener("submit", (event) => {
  event.preventDefault();
  if (!selection || scanningDate || !dateResult) return;
  const { expiry, period, manufactured } = dateResult;
  run(async () => {
    await post("/operations", {
      action: "in", ...selection, name: byId("name").value.trim(),
      expiry_date: expiry, private: byId("private").checked,
      storage_area: byId("storage-area").value,
      manufactured_on: manufactured, remember_shelf_life: Boolean(period),
      shelf_life_period: period,
      date_scan_token: dateScanToken,
    });
    clearItem();
    await refresh();
    show("");
  });
});

for (const decision of ["confirm", "cancel"]) {
  byId(decision).addEventListener("click", () => run(async () => {
    if (!current?.pending) return;
    const done = await post("/operations/" + current.pending.operation_id + "/" + decision);
    await refresh();
    show(decision === "cancel" ? "已取消。" : "已完成" +
      (done.action === "in" ? "入庫" : "取出") + "，庫存編號 #" + done.inventory_id + "。");
  }));
}

run(refresh);
setInterval(() => { if (current && !document.hidden) run(refresh); }, 15000);
document.addEventListener("visibilitychange", () => {
  if (document.hidden) stopLiveScan();
  else run(refresh);
});
