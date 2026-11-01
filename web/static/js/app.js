/**
 * Joy-Con(L) 設定UI クライアントスクリプト。
 * サーバーから現在の設定を取得して各ボタン/リング方向に表示し、
 * クリックで開くモーダルでキーボードのキーを記録してショートカットを割り当てる。
 */
(() => {
  "use strict";

  let settings = { buttons: {}, oshi_ring: {}, ring_mode: 8 };
  let displayNames = {};
  let modeSlots = {};

  let modalSection = null;
  let modalSlot = null;
  let modalKeys = [];
  let recording = false;

  const modal = document.getElementById("modal");
  const modalTitle = document.getElementById("modal-title");
  const modalLabel = document.getElementById("modal-label");
  const modalTextEl = document.getElementById("modal-text");
  const modalKeysEl = document.getElementById("modal-keys");
  const recordBtn = document.getElementById("record-btn");
  const recordHint = document.getElementById("record-hint");
  const clearKeysBtn = document.getElementById("clear-keys-btn");
  const saveBtn = document.getElementById("save-btn");
  const cancelBtn = document.getElementById("cancel-btn");
  const toast = document.getElementById("toast");
  const modalModeField = document.getElementById("modal-mode-field");
  const modalMode = document.getElementById("modal-mode");
  const modalCustom = document.getElementById("modal-custom");

  // ブラウザの KeyboardEvent を core/shortcut_executor.py の SPECIAL_KEYS と
  // 同じ命名規則の文字列に変換する。
  const KEY_NAME_MAP = {
    Control: "ctrl",
    Shift: "shift",
    Alt: "alt",
    Meta: "cmd",
    Enter: "enter",
    Escape: "esc",
    Tab: "tab",
    " ": "space",
    Backspace: "backspace",
    Delete: "delete",
    ArrowUp: "up",
    ArrowDown: "down",
    ArrowLeft: "left",
    ArrowRight: "right",
    Home: "home",
    End: "end",
    PageUp: "page_up",
    PageDown: "page_down",
    CapsLock: "caps_lock",
    Insert: "insert",
    PrintScreen: "print_screen",
  };

  // クリックは keys 配列に入れる特殊名。表示は日本語にする。
  const CLICK_LABELS = {
    mouse_left: "左クリック",
    mouse_right: "右クリック",
    mouse_middle: "中クリック",
    mouse_double: "ダブルクリック",
  };
  const keyLabel = (k) => CLICK_LABELS[k] || k;

  function normalizeKey(event) {
    if (KEY_NAME_MAP[event.key]) return KEY_NAME_MAP[event.key];
    if (/^F([1-9]|1\d|2[0-4])$/.test(event.key)) return event.key.toLowerCase();
    if (event.key.length === 1) return event.key.toLowerCase();
    return null;
  }

  function showToast(message, isError) {
    toast.textContent = message;
    toast.classList.toggle("error", !!isError);
    toast.hidden = false;
    setTimeout(() => { toast.hidden = true; }, 2500);
  }

  function renderAssigned() {
    document.querySelectorAll("[data-target]").forEach((el) => {
      const [section, slot] = el.dataset.target.split(":");
      const action = (settings[section] && settings[section][slot]) || { keys: [], text: "" };
      const btn = el.closest(".jc-btn");
      const isCursorToggle = action.mode === "cursor_toggle";
      if (btn) btn.classList.toggle("assigned", isCursorToggle || !!(action.text || (action.keys && action.keys.length)));
      if (isCursorToggle) {
        el.textContent = "カーソル切替";
      } else if (action.text) {
        el.textContent = "貼付: " + (action.text.length > 20 ? action.text.slice(0, 20) + "…" : action.text);
      } else if (action.keys && action.keys.length) {
        el.textContent = action.keys.map(keyLabel).join(" + ");
      } else {
        el.textContent = "未設定";
      }
    });
  }

  function renderRingMode() {
    const mode = settings.ring_mode === 4 ? 4 : 8;
    document.getElementById("ring-compass").classList.toggle("mode-4", mode === 4);
    document.querySelectorAll("[data-ring-mode]").forEach((btn) => {
      btn.classList.toggle("active", Number(btn.dataset.ringMode) === mode);
    });
  }

  async function setRingMode(mode) {
    if (settings.ring_mode === mode) return;
    const updated = JSON.parse(JSON.stringify(settings));
    updated.ring_mode = mode;
    const res = await fetch("/api/config", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(updated),
    });
    const data = await res.json();
    if (!res.ok || !data.ok) {
      showToast(data.error || "切り替えに失敗しました", true);
      return;
    }
    settings = data.settings;
    renderRingMode();
    showToast(mode + "方向モードに切り替えました");
  }

  // ---- Joy-Con接続状態(2秒ごとに取得) ----
  const statusEl = document.getElementById("device-status");
  const statusDetailEl = document.getElementById("device-status-detail");

  function setStatus(state, text) {
    statusEl.dataset.state = state;
    statusDetailEl.textContent = text;
  }

  const rumbleEl = document.getElementById("rumble-status");
  const rumbleDetailEl = document.getElementById("rumble-status-detail");
  const RUMBLE_TEXT = {
    ready: ["connected", "振動できます"],
    failed: ["disconnected", "振動できない可能性があります（Joy-Conを繋ぎ直してください）"],
    no_handle: ["disconnected", "振動デーモンがJoy-Conを掴めていません"],
    no_daemon: ["unknown", "振動デーモン未起動（最初の振動のみ自動起動のぶん遅れます）"],
  };

  function renderRumble(rumble) {
    // 振動中で応答待ちのとき(busy)は、直前の表示を変えない
    if (!rumble) { rumbleEl.hidden = true; return; }
    if (rumble.state === "busy") return;
    const [state, text] = RUMBLE_TEXT[rumble.state] || ["unknown", "状態不明"];
    rumbleEl.dataset.state = state;
    rumbleDetailEl.textContent = text;
    rumbleEl.hidden = false;
  }

  async function refreshStatus() {
    try {
      const res = await fetch("/api/status", { cache: "no-store" });
      const st = await res.json();
      renderRumble(st.rumble);  // 接続中のときだけrumbleが付いてくる。無ければ非表示
      if (!st.monitoring) {
        setStatus("offline", "入力監視が起動していません（python main.py --web で起動してください）");
      } else if (st.connected) {
        setStatus("connected", "接続中");
      } else {
        setStatus("disconnected", "未接続（Joy-Conを接続してください）");
      }
    } catch (err) {
      renderRumble(null);
      setStatus("offline", "サーバーに接続できません");
    }
  }

  async function loadSchema() {
    const res = await fetch("/api/schema");
    const data = await res.json();
    displayNames = data.display_names || {};
    modeSlots = data.mode_slots || {};
  }

  async function loadConfig() {
    const res = await fetch("/api/config");
    settings = await res.json();
    renderAssigned();
    renderRingMode();
  }

  function renderModalKeys() {
    modalKeysEl.innerHTML = "";
    if (modalKeys.length === 0) {
      const empty = document.createElement("span");
      empty.className = "record-hint";
      empty.textContent = "（キー未記録）";
      modalKeysEl.appendChild(empty);
      return;
    }
    modalKeys.forEach((k) => {
      const chip = document.createElement("span");
      chip.className = "key-chip";
      chip.textContent = keyLabel(k);
      modalKeysEl.appendChild(chip);
    });
  }

  function onKeyDown(event) {
    if (!recording) return;
    if (event.key === "Escape") {
      event.preventDefault();
      stopRecording();
      return;
    }
    event.preventDefault();
    const name = normalizeKey(event);
    if (name && !modalKeys.includes(name)) {
      modalKeys.push(name);
      renderModalKeys();
    }
  }

  function onModalKeyDown(event) {
    if (event.key === "Escape" && !modal.hidden && !recording) {
      closeModal();
    }
  }

  function startRecording() {
    recording = true;
    modalKeys = [];
    renderModalKeys();
    recordBtn.textContent = "記録終了";
    recordBtn.classList.add("recording");
    recordHint.hidden = false;
    document.addEventListener("keydown", onKeyDown, true);
  }

  function stopRecording() {
    recording = false;
    recordBtn.textContent = "キーを記録";
    recordBtn.classList.remove("recording");
    recordHint.hidden = true;
    document.removeEventListener("keydown", onKeyDown, true);
  }

  function openModal(section, slot) {
    modalSection = section;
    modalSlot = slot;
    const action = (settings[section] && settings[section][slot]) || { label: "", keys: [], text: "" };
    modalKeys = [...(action.keys || [])];
    modalLabel.value = action.label || "";
    modalTextEl.value = action.text || "";
    modalTitle.textContent = displayNames[slot] || slot;
    const hasMode = section === "buttons" && !!modeSlots[slot];
    modalModeField.hidden = !hasMode;
    modalMode.value = hasMode ? (action.mode || modeSlots[slot][0]) : "";
    updateModeVisibility();
    renderModalKeys();
    modal.hidden = false;
  }

  function updateModeVisibility() {
    // 専用アクション(カーソル切り替え)のときは、ショートカット入力欄を隠す
    modalCustom.hidden = !modalModeField.hidden && modalMode.value === "cursor_toggle";
  }

  function closeModal() {
    if (recording) stopRecording();
    modal.hidden = true;
    modalSection = null;
    modalSlot = null;
  }

  async function saveModal() {
    if (recording) stopRecording();

    const updated = JSON.parse(JSON.stringify(settings));
    updated[modalSection][modalSlot] = {
      label: modalLabel.value.trim(),
      keys: modalKeys,
      text: modalTextEl.value,
    };
    if (!modalModeField.hidden) {
      updated[modalSection][modalSlot].mode = modalMode.value;
    }

    const res = await fetch("/api/config", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(updated),
    });
    const data = await res.json();

    if (!res.ok || !data.ok) {
      showToast(data.error || "保存に失敗しました", true);
      return;
    }

    settings = data.settings;
    renderAssigned();
    closeModal();
    showToast("保存しました");
  }

  document.querySelectorAll("[data-section][data-slot]").forEach((el) => {
    el.addEventListener("click", () => openModal(el.dataset.section, el.dataset.slot));
  });

  document.querySelectorAll("[data-click]").forEach((btn) => {
    btn.addEventListener("click", () => {
      // クリックは1つだけ。別のクリックを選んだら置き換える
      modalKeys = modalKeys.filter((k) => !CLICK_LABELS[k]);
      modalKeys.push(btn.dataset.click);
      renderModalKeys();
    });
  });
  document.querySelectorAll("[data-ring-mode]").forEach((btn) => {
    btn.addEventListener("click", () => setRingMode(Number(btn.dataset.ringMode)));
  });
  modalMode.addEventListener("change", updateModeVisibility);
  recordBtn.addEventListener("click", () => (recording ? stopRecording() : startRecording()));
  clearKeysBtn.addEventListener("click", () => { modalKeys = []; renderModalKeys(); });
  saveBtn.addEventListener("click", saveModal);
  cancelBtn.addEventListener("click", closeModal);
  modal.addEventListener("click", (e) => { if (e.target === modal) closeModal(); });
  document.addEventListener("keydown", onModalKeyDown);

  refreshStatus();
  setInterval(refreshStatus, 2000);

  loadSchema().then(loadConfig).catch((err) => showToast("読み込みに失敗しました: " + err, true));
})();
