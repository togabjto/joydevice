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
    scroll_up: "上スクロール",
    scroll_down: "下スクロール",
    scroll_left: "左スクロール",
    scroll_right: "右スクロール",
    volume_up: "音量を上げる",
    volume_down: "音量を下げる",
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

  // 専用アクションのモード(それ以外の "shortcut" は自由設定)
  const MODE_SHORT_LABELS = { cursor_toggle: "カーソル切替", dial_toggle: "ダイヤル切替" };
  const MODE_OPTION_LABELS = {
    cursor_toggle: "カーソル切り替え（専用）：押すたびにスティックでのカーソル移動をオン/オフ",
    dial_toggle: "ダイヤル切り替え（専用）：押すたびにダイヤルモードをオン/オフ",
    shortcut: "ショートカット（自由に設定）",
  };

  // ---- アプリごとの設定 ----
  let currentProfile = ""; // "" は共通の設定
  const profileSelect = document.getElementById("profile-select");
  const profileAdd = document.getElementById("profile-add");
  const profileDeleteBtn = document.getElementById("profile-delete-btn");
  const profileHint = document.getElementById("profile-hint");

  const isSpecialMode = (action) => !!action.mode && action.mode !== "shortcut";

  function overrideFor(section, slot) {
    const profile = currentProfile && settings.profiles && settings.profiles[currentProfile];
    return (profile && profile[section] && profile[section][slot]) || null;
  }

  // 画面に出す内容: 共通の設定に、選択中アプリの上書きを重ねたもの
  function effectiveAction(section, slot) {
    const base = (settings[section] && settings[section][slot]) || { label: "", keys: [], text: "" };
    const override = overrideFor(section, slot);
    return override && !isSpecialMode(base) ? { ...base, ...override } : base;
  }

  function renderProfiles() {
    const names = Object.keys(settings.profiles || {}).sort();
    if (!names.includes(currentProfile)) currentProfile = "";
    profileSelect.replaceChildren(new Option("共通（すべてのアプリ）", ""), ...names.map((n) => new Option(n, n)));
    profileSelect.value = currentProfile;
    profileDeleteBtn.hidden = !currentProfile;
    profileHint.textContent = currentProfile
      ? `「${currentProfile}」が手前のときの設定です。黄色が上書き、灰色は共通のままです。`
      : "アプリを追加すると、そのアプリだけ割り当てを変えられます。";
  }

  async function refreshAppList() {
    const res = await fetch("/api/apps", { cache: "no-store" });
    const { apps } = await res.json();
    const added = Object.keys(settings.profiles || {});
    profileAdd.replaceChildren(
      new Option("開いているアプリから選ぶ…", ""),
      ...apps.filter((a) => !added.includes(a)).map((a) => new Option(a, a)),
    );
  }

  async function saveProfiles(updated, message) {
    const res = await fetch("/api/config", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(updated),
    });
    const data = await res.json();
    if (!res.ok || !data.ok) {
      showToast(data.error || "保存に失敗しました", true);
      return false;
    }
    settings = data.settings;
    renderProfiles();
    renderAssigned();
    showToast(message);
    return true;
  }

  profileSelect.addEventListener("change", () => {
    currentProfile = profileSelect.value;
    renderProfiles();
    renderAssigned();
  });
  profileAdd.addEventListener("focus", refreshAppList);
  profileAdd.addEventListener("change", async () => {
    const name = profileAdd.value;
    if (!name) return;
    const updated = JSON.parse(JSON.stringify(settings));
    updated.profiles = { ...updated.profiles, [name]: {} };
    currentProfile = name;
    await saveProfiles(updated, `「${name}」を追加しました`);
    refreshAppList();
  });
  profileDeleteBtn.addEventListener("click", async () => {
    if (!confirm(`「${currentProfile}」の設定を削除しますか？`)) return;
    const updated = JSON.parse(JSON.stringify(settings));
    delete updated.profiles[currentProfile];
    await saveProfiles(updated, "削除しました");
    refreshAppList();
  });

  function renderAssigned() {
    document.querySelectorAll("[data-target]").forEach((el) => {
      const [section, slot] = el.dataset.target.split(":");
      const action = effectiveAction(section, slot);
      el.classList.toggle("inherited", !!currentProfile && !overrideFor(section, slot));
      const btn = el.closest(".jc-btn");
      const modeLabel = MODE_SHORT_LABELS[action.mode];
      if (btn) btn.classList.toggle("assigned", !!(modeLabel || action.text || (action.keys && action.keys.length)));
      if (modeLabel) {
        el.textContent = modeLabel;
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

  // ---- 全ボタンの振動をまとめて切り替え ----
  async function setAllRumble(enabled) {
    const updated = JSON.parse(JSON.stringify(settings));
    Object.values(updated.buttons).forEach((action) => { action.rumble = enabled; });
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
    showToast(`全ボタンの振動を${enabled ? "ON" : "OFF"}にしました`);
  }

  document.querySelectorAll("[data-rumble-all]").forEach((btn) => {
    btn.addEventListener("click", () => setAllRumble(btn.dataset.rumbleAll === "on"));
  });

  // ---- ダイヤル設定 ----
  const dialStepEl = document.getElementById("dial-step");
  const dialStepValueEl = document.getElementById("dial-step-value");

  function renderDialStepValue() {
    const deg = Number(dialStepEl.value);
    dialStepValueEl.textContent = `${deg}°（1周で約${Math.floor(360 / deg)}目盛り）`;
  }

  function renderDial() {
    dialStepEl.value = (settings.dial && settings.dial.step_deg) || 24;
    renderDialStepValue();
  }

  async function saveDialStep() {
    const updated = JSON.parse(JSON.stringify(settings));
    updated.dial = { ...updated.dial, step_deg: Number(dialStepEl.value) };
    const res = await fetch("/api/config", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(updated),
    });
    const data = await res.json();
    if (!res.ok || !data.ok) {
      showToast(data.error || "保存に失敗しました", true);
      renderDial();
      return;
    }
    settings = data.settings;
    renderDial();
    showToast("目盛りの細かさを保存しました");
  }

  const DIAL_PRESETS = {
    brush: { label: "ブラシサイズ", cw: ["]"], ccw: ["["] },
    zoom: { label: "ズーム", cw: ["cmd", "shift", ";"], ccw: ["cmd", "-"] },
    scroll: { label: "スクロール", cw: ["scroll_down"], ccw: ["scroll_up"] },
    timeline: { label: "タイムライン送り", cw: ["right"], ccw: ["left"] },
    volume: { label: "音量", cw: ["volume_up"], ccw: ["volume_down"] },
  };

  async function applyDialPreset(name) {
    const preset = DIAL_PRESETS[name];
    const updated = JSON.parse(JSON.stringify(settings));
    const actions = {
      cw: { label: preset.label, keys: preset.cw, text: "" },
      ccw: { label: preset.label, keys: preset.ccw, text: "" },
    };
    // アプリを選んでいるときは、そのアプリの上書きとして保存する
    if (currentProfile) updated.profiles[currentProfile].dial_actions = actions;
    else updated.dial_actions = actions;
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
    showToast(`ダイヤルを「${preset.label}」に設定しました`);
  }

  document.querySelectorAll("[data-dial-preset]").forEach((btn) => {
    btn.addEventListener("click", () => applyDialPreset(btn.dataset.dialPreset));
  });

  // ドラッグ中は表示だけ更新し、離したときに保存する
  dialStepEl.addEventListener("input", renderDialStepValue);
  dialStepEl.addEventListener("change", saveDialStep);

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

  // ---- 入力ログ(0.3秒ごとに新しい行だけ取得) ----
  const logListEl = document.getElementById("log-list");
  const logStickEl = document.getElementById("log-stick");
  const LOG_MAX_ROWS = 200;
  let lastLogId = 0;
  let logSession = null;

  async function refreshLog() {
    try {
      const res = await fetch("/api/log?after=" + lastLogId, { cache: "no-store" });
      const data = await res.json();
      if (logSession !== null && logSession !== data.session) {
        // サーバーが再起動したので最初から取り直す
        logSession = data.session;
        lastLogId = 0;
        logListEl.innerHTML = "";
      } else {
        logSession = data.session;
        data.entries.forEach((entry) => {
          const row = document.createElement("li");
          row.className = "log-" + entry.kind;
          row.textContent = new Date(entry.time * 1000).toLocaleTimeString("ja-JP") + "  " + entry.message;
          logListEl.prepend(row); // 新しい行を上に出す
          lastLogId = entry.id;
        });
        while (logListEl.children.length > LOG_MAX_ROWS) logListEl.lastChild.remove();
        const s = data.stick;
        logStickEl.textContent = s.angle === null
          ? "スティック: 中央"
          : `スティック: 角度 ${s.angle}° / 倒し量 ${s.magnitude} (x ${s.x}, y ${s.y})`;
      }
    } catch (err) {
      // サーバー停止中は何もしない(接続状態の表示側で分かる)
    }
    // 前の取得が終わってから次を予約し、同じ行が二重に並ばないようにする
    setTimeout(refreshLog, 300);
  }

  document.getElementById("log-clear-btn").addEventListener("click", () => { logListEl.innerHTML = ""; });

  async function loadSchema() {
    const res = await fetch("/api/schema");
    const data = await res.json();
    displayNames = data.display_names || {};
    modeSlots = data.mode_slots || {};
  }

  async function loadConfig() {
    const res = await fetch("/api/config");
    settings = await res.json();
    renderProfiles();
    renderAssigned();
    renderRingMode();
    renderDial();
    refreshAppList();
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

  const textClearedHint = document.getElementById("text-cleared-hint");

  // 貼り付けテキストはキーより優先されるため、キーを入れ直したら欄を空にする。
  // 反映されるのは保存したときだけなので、キャンセルすれば元の文章は残る。
  function clearTextForKeys() {
    if (!modalTextEl.value) return;
    modalTextEl.value = "";
    textClearedHint.hidden = false;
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
      clearTextForKeys();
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
    const action = effectiveAction(section, slot);
    if (currentProfile && isSpecialMode(action)) {
      showToast("切り替えボタンはアプリごとに変えられません（共通で変更してください）", true);
      return;
    }
    modalSection = section;
    modalSlot = slot;
    modalKeys = [...(action.keys || [])];
    modalLabel.value = action.label || "";
    modalTextEl.value = action.text || "";
    modalTitle.textContent = (currentProfile ? `[${currentProfile}] ` : "") + (displayNames[slot] || slot);
    // ダイヤルは連続で実行するため、テキスト貼り付けは対象外
    document.getElementById("modal-text-field").hidden = section === "dial_actions";
    const hasMode = !currentProfile && section === "buttons" && !!modeSlots[slot];
    modalModeField.hidden = !hasMode;
    modalMode.replaceChildren(...(hasMode ? modeSlots[slot] : []).map((m) => new Option(MODE_OPTION_LABELS[m] || m, m)));
    modalMode.value = hasMode ? (action.mode || modeSlots[slot][0]) : "";
    document.getElementById("modal-rumble").checked = !!action.rumble;
    updateModeVisibility();
    renderModalKeys();
    textClearedHint.hidden = true;
    modal.hidden = false;
  }

  function updateModeVisibility() {
    // 専用アクションのときは、ショートカット入力欄を隠す
    modalCustom.hidden = !modalModeField.hidden && modalMode.value !== "shortcut";
    // 振動の設定はボタンだけ。ダイヤル切り替えは専用の振動があるので出さない
    document.getElementById("modal-rumble-field").hidden =
      !!currentProfile || modalSection !== "buttons" || (!modalModeField.hidden && modalMode.value === "dial_toggle");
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
    if (currentProfile) {
      const profile = updated.profiles[currentProfile];
      profile[modalSection] = profile[modalSection] || {};
      // キーもテキストも空なら、サーバー側で上書きが消えて共通の設定に戻る
      profile[modalSection][modalSlot] = {
        label: modalLabel.value.trim(), keys: modalKeys, text: modalTextEl.value,
      };
      if (await saveProfiles(updated, "保存しました")) closeModal();
      return;
    }
    updated[modalSection][modalSlot] = {
      label: modalLabel.value.trim(),
      keys: modalKeys,
      text: modalTextEl.value,
    };
    if (!modalModeField.hidden) {
      updated[modalSection][modalSlot].mode = modalMode.value;
    }
    if (modalSection === "buttons") {
      updated.buttons[modalSlot].rumble = document.getElementById("modal-rumble").checked;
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
      // マウス・音量の操作は1つだけ。別のものを選んだら置き換える
      modalKeys = modalKeys.filter((k) => !CLICK_LABELS[k]);
      modalKeys.push(btn.dataset.click);
      clearTextForKeys();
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
  refreshLog();

  loadSchema().then(loadConfig).catch((err) => showToast("読み込みに失敗しました: " + err, true));
})();
