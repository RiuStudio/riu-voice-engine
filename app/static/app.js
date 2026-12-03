(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const state = { settings: null, voices: [], dict: { revision: 0, entries: [] }, audio: null };

  const SPEED_PRESETS = [
    { label: "Chậm", value: 0.85 },
    { label: "Chuẩn", value: 1 },
    { label: "Nhanh", value: 1.15 },
  ];

  async function responseError(response, fallback) {
    try {
      const body = await response.json();
      if (body && typeof body.detail === "string") return body.detail;
    } catch {
      /* not JSON */
    }
    return fallback || `Lỗi ${response.status}`;
  }

  async function api(path, options = {}) {
    const response = await fetch(path, {
      headers: { "Content-Type": "application/json", ...(options.headers || {}) },
      ...options,
    });
    if (!response.ok) {
      let detail = `Lỗi ${response.status}`;
      try {
        const body = await response.json();
        if (body && body.detail) detail = typeof body.detail === "string" ? body.detail : detail;
      } catch {
        /* not JSON */
      }
      throw new Error(detail);
    }
    if (response.status === 204) return null;
    const type = response.headers.get("content-type") || "";
    return type.includes("application/json") ? response.json() : response.text();
  }

  let toastTimer = null;
  function toast(message, tone = "info") {
    const el = $("toast");
    el.textContent = message;
    el.dataset.tone = tone;
    el.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.hidden = true; }, 3200);
  }

  function confirmDialog(title, body, options = {}) {
    const { okLabel = "Xoá", danger = true } = options;
    return new Promise((resolve) => {
      $("confirm-title").textContent = title;
      $("confirm-body").textContent = body;
      const ok = $("confirm-ok");
      ok.textContent = okLabel;
      ok.className = danger ? "danger solid" : "primary";
      $("confirm").hidden = false;
      const done = (value) => {
        $("confirm").hidden = true;
        $("confirm-ok").onclick = null;
        $("confirm-cancel").onclick = null;
        resolve(value);
      };
      $("confirm-ok").onclick = () => done(true);
      $("confirm-cancel").onclick = () => done(false);
    });
  }

  function playBlob(blob) {
    if (state.audio) {
      state.audio.pause();
      URL.revokeObjectURL(state.audio.src);
    }
    state.audio = new Audio(URL.createObjectURL(blob));
    state.audio.play().catch(() => toast("Không phát được âm thanh", "error"));
  }

  // ------------------------------------------------------------------ tabs

  function activateTab(name) {
    for (const tab of document.querySelectorAll("[data-tab]")) {
      tab.setAttribute("aria-selected", String(tab.dataset.tab === name));
    }
    $("panel-voice").hidden = name !== "voice";
    $("panel-dictionary").hidden = name !== "dictionary";
    if (name === "dictionary") loadDictionary();
  }

  // -------------------------------------------------------------- engine info

  async function loadEngine() {
    try {
      const [health, status, info] = await Promise.all([
        api("/health"),
        api("/api/engine/status"),
        api("/api/system/info"),
      ]);
      state.health = health;
      if (health.ready) {
        $("engine-status").textContent = "Sẵn sàng — giọng đọc chạy trên máy";
      } else if (health.loading) {
        $("engine-status").textContent = health.progress || "Đang tải model…";
      } else if (health.error) {
        $("engine-status").textContent = `Không tải được model: ${health.error}`;
      } else {
        $("engine-status").textContent = "Chưa sẵn sàng";
      }
      $("device-badge").hidden = false;
      $("device-badge").textContent = String(health.device || "cpu").toUpperCase();
      $("kv-device").textContent = String(health.device || "cpu").toUpperCase();
      $("kv-model").textContent = `${health.model || "v3turbo"} · ${health.precision || "fp32"}`;
      $("kv-autostart").textContent =
        status.autostart === "none"
          ? "Chưa bật"
          : status.autostart === "launchagent"
            ? "LaunchAgent (macOS)"
            : status.autostart === "linux-autostart"
              ? "Autostart (Linux)"
              : "Shortcut Startup (Windows)";
      $("toggle-autostart").textContent = status.autostart === "none" ? "Bật tự khởi động" : "Tắt tự khởi động";
      $("toggle-autostart").dataset.enabled = status.autostart === "none" ? "false" : "true";
      $("kv-url").textContent = `${location.origin}`;
      const commit = info.commit ? ` · ${info.commit}` : "";
      $("version").textContent = `Phát hành ${info.version || "1.0.0"}${commit}`;
      $("engine-status").title = info.autostart || "";
      return true;
    } catch (error) {
      $("engine-status").textContent = "Không kết nối được engine.";
      toast(error.message || "Không kết nối được engine", "error");
      return false;
    }
  }

  async function loadSettings() {
    const payload = await api("/settings/api");
    state.settings = payload.settings;
    if (payload.build) {
      state.build = payload.build;
      const commit = payload.build.commit ? ` · ${payload.build.commit}` : "";
      $("version").textContent = `Phát hành ${payload.build.version}${commit}`;
    }
    $("speed-range").value = String(payload.settings.speed);
    $("speed-value").textContent = `${(payload.settings.speed).toFixed(2)}×`;
    renderSpeedPresets();
  }

  function renderSpeedPresets() {
    const holder = $("speed-presets");
    holder.replaceChildren();
    const current = Number(state.settings?.speed ?? 1);
    for (const preset of SPEED_PRESETS) {
      const button = document.createElement("button");
      button.type = "button";
      button.textContent = preset.label;
      button.setAttribute("aria-pressed", String(Math.abs(current - preset.value) < 0.026));
      button.onclick = () => setSpeed(preset.value);
      holder.appendChild(button);
    }
  }

  async function setSpeed(value) {
    const speed = Math.min(1.4, Math.max(0.6, Number(value)));
    $("speed-range").value = String(speed);
    $("speed-value").textContent = `${speed.toFixed(2)}×`;
    await api("/settings/api", { method: "POST", body: JSON.stringify({ speed }) });
    state.settings = { ...(state.settings || {}), speed };
    renderSpeedPresets();
  }

  async function loadVoices() {
    const select = $("voice-select");
    select.disabled = true;
    try {
      const payload = await api("/voices");
      state.voices = payload.value || [];
      select.replaceChildren();
      if (!state.voices.length) {
        const option = new Option("Chưa có giọng", "");
        select.add(option);
        return;
      }
      const saved = state.settings?.voice_id || "";
      let found = false;
      for (const voice of state.voices) {
        const label = voice.description ? `${voice.name} — ${voice.description}` : voice.name;
        const option = new Option(label, voice.id);
        option.selected = voice.id === saved;
        if (option.selected) found = true;
        select.add(option);
      }
      if (!found && saved) {
        select.add(new Option(`${saved} (đã lưu)`, saved));
        select.value = saved;
      }
    } catch (error) {
      toast(error.message || "Không tải được danh sách giọng", "error");
    } finally {
      select.disabled = false;
    }
  }

  // ----------------------------------------------------------- dictionary CRUD

  function renderDictionary() {
    const body = $("dict-body");
    body.replaceChildren();
    const entries = state.dict.entries || [];
    $("dict-empty").hidden = entries.length > 0;
    $("dict-meta").textContent = entries.length ? `${entries.length} mục` : "Chưa có mục nào";
    $("dict-revision").textContent = `Bản sửa đổi ${state.dict.revision || 0}`;

    for (const entry of entries) {
      const tr = document.createElement("tr");

      const term = document.createElement("td");
      const code = document.createElement("code");
      code.textContent = entry.term;
      term.appendChild(code);

      const read = document.createElement("td");
      read.textContent = entry.replacement;

      const mode = document.createElement("td");
      mode.textContent = entry.mode === "phoneme" ? "Phiên âm" : "Thay thế";

      const caseCell = document.createElement("td");
      caseCell.textContent = entry.case_sensitive ? "Có" : "—";

      const enabled = document.createElement("td");
      const switchLabel = document.createElement("label");
      switchLabel.className = "switch";
      const checkbox = document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.checked = Boolean(entry.enabled);
      checkbox.onchange = async () => {
        try {
          await api(`/api/dictionary/${entry.id}/enabled?enabled=${checkbox.checked}`, { method: "PATCH" });
          entry.enabled = checkbox.checked;
          toast(checkbox.checked ? "Đã bật mục" : "Đã tắt mục");
        } catch (error) {
          checkbox.checked = !checkbox.checked;
          toast(error.message, "error");
        }
      };
      const track = document.createElement("span");
      switchLabel.append(checkbox, track);
      enabled.appendChild(switchLabel);

      const actions = document.createElement("td");
      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "link danger";
      remove.textContent = "Xoá";
      remove.onclick = async () => {
        const ok = await confirmDialog(`Xoá “${entry.term}”?`, "Mục này sẽ bị xoá khỏi từ điển trên máy bạn.");
        if (!ok) return;
        try {
          await api(`/api/dictionary/${entry.id}`, { method: "DELETE" });
          toast("Đã xoá mục");
          await loadDictionary();
        } catch (error) {
          toast(error.message, "error");
        }
      };
      actions.appendChild(remove);

      tr.append(term, read, mode, caseCell, enabled, actions);
      body.appendChild(tr);
    }
  }

  async function loadDictionary() {
    try {
      state.dict = await api("/api/dictionary");
      renderDictionary();
      await updatePreview();
    } catch (error) {
      toast(error.message || "Không tải được từ điển", "error");
    }
  }

  async function addEntry() {
    const term = $("entry-term").value.trim();
    const replacement = $("entry-read").value.trim();
    if (!term || !replacement) {
      toast("Nhập đủ từ và cách đọc", "error");
      return;
    }
    try {
      await api("/api/dictionary", {
        method: "POST",
        body: JSON.stringify({
          term,
          replacement,
          mode: $("entry-mode").value,
          case_sensitive: $("entry-case").checked,
        }),
      });
      $("entry-term").value = "";
      $("entry-read").value = "";
      $("entry-term").focus();
      toast("Đã thêm vào từ điển");
      await loadDictionary();
    } catch (error) {
      toast(error.message, "error");
    }
  }

  async function updatePreview() {
    const text = $("preview-input").value;
    $("preview-before").textContent = text || "—";
    try {
      const result = await api("/api/dictionary/apply-preview", {
        method: "POST",
        body: JSON.stringify({ text }),
      });
      const after = $("preview-after");
      after.replaceChildren();
      const normalized = result.normalized || "—";
      if (!result.hits || !result.hits.length) {
        after.textContent = normalized;
        return;
      }
      let cursor = 0;
      const sorted = [...result.hits].sort((a, b) => a.start - b.start);
      for (const hit of sorted) {
        if (hit.start > cursor) after.append(document.createTextNode(normalized.slice(cursor, hit.start)));
        const mark = document.createElement("mark");
        mark.textContent = normalized.slice(hit.start, hit.end);
        mark.title = `${hit.term} → ${hit.replacement}`;
        after.append(mark);
        cursor = hit.end;
      }
      if (cursor < normalized.length) after.append(document.createTextNode(normalized.slice(cursor)));
    } catch (error) {
      $("preview-after").textContent = error.message;
    }
  }

  async function playPreview(useDictionary) {
    const text = $("preview-input").value.trim();
    if (!text) {
      toast("Nhập câu để nghe thử", "error");
      return;
    }
    try {
      const response = await fetch("/api/tts/preview", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text, use_dictionary: useDictionary }),
      });
      if (!response.ok) throw new Error(await responseError(response));
      playBlob(await response.blob());
    } catch (error) {
      toast(error.message, "error");
    }
  }

  // ------------------------------------------------------------------ update

  const UPDATE_LABELS = {
    preparing: "Đang chuẩn bị cập nhật…",
    verifying: "Đang kiểm tra gói tải về…",
    extracting: "Đang giải nén…",
    installing: "Đang cài bản mới…",
    stopping: "Đang dừng engine…",
    copying: "Đang cài bản mới…",
    starting: "Đang khởi động lại…",
    restarting: "Đang khởi động lại…",
  };

  function updateButton(busy) {
    const button = $("update-install");
    button.disabled = Boolean(busy);
    button.textContent = busy ? "Đang cập nhật…" : "Cập nhật ngay";
  }

  function updateProgress(text) {
    const el = $("update-progress");
    el.textContent = text || "";
    el.hidden = !text;
  }

  async function loadUpdate() {
    let info;
    try {
      info = await api("/api/update/check");
    } catch (error) {
      $("update-hint").textContent = `Không kiểm tra được bản mới: ${error.message}`;
      $("update-install").hidden = true;
      return;
    }
    state.update = info;
    $("update-version").textContent = `v${info.current || "—"}`;
    $("update-notes").hidden = true;
    $("update-install").hidden = true;

    if (info.error) {
      $("update-hint").textContent = info.error;
      return;
    }
    if (info.hasUpdate) {
      $("update-hint").textContent =
        `Có bản mới v${info.latest} — bạn đang dùng v${info.current}. ` +
        "Bấm cập nhật để tải về và cài đè; cài đặt và từ điển được giữ nguyên.";
      $("update-install").hidden = false;
      if (info.notes) {
        $("update-notes").hidden = false;
        $("update-notes-body").textContent = info.notes;
      }
      return;
    }
    $("update-hint").textContent = `Bạn đang dùng bản mới nhất (v${info.current}).`;
  }

  async function pollUpdate() {
    let status;
    try {
      status = await api("/api/update/status");
    } catch {
      // The engine is down while update.ps1/update.sh swaps the files.
      updateProgress("Engine đang khởi động lại…");
      return;
    }
    const st = status.state || "idle";
    if (st === "idle") {
      stopUpdatePoll();
      updateButton(false);
      updateProgress("");
      return;
    }
    if (st === "done") {
      stopUpdatePoll();
      updateButton(false);
      updateProgress(`Đã cập nhật lên v${status.version || ""}.`);
      toast("Đã cập nhật Riu Voice Engine", "success");
      api("/api/update/status/clear", { method: "POST" }).catch(() => {});
      if (state.updateStarted) {
        // Only reload the page when this tab started the update, so a stale
        // "done" file can never put the page in a reload loop.
        setTimeout(() => location.reload(), 1500);
      } else {
        await loadUpdate();
      }
      return;
    }
    if (st === "error") {
      stopUpdatePoll();
      updateButton(false);
      updateProgress(status.message || "Cập nhật thất bại.");
      toast(status.message || "Cập nhật thất bại", "error");
      api("/api/update/status/clear", { method: "POST" }).catch(() => {});
      return;
    }
    updateButton(true);
    const label = UPDATE_LABELS[st] || "Đang cập nhật…";
    const percent = Number(status.percent) > 0 ? ` ${status.percent}%` : "";
    updateProgress(st === "downloading" ? `${label}${percent}` : label);
  }

  let updateTimer = null;
  function stopUpdatePoll() {
    if (updateTimer) {
      clearInterval(updateTimer);
      updateTimer = null;
    }
  }

  function startUpdatePoll() {
    stopUpdatePoll();
    void pollUpdate();
    updateTimer = setInterval(pollUpdate, 1200);
  }

  async function installUpdate() {
    const version = state.update?.latest || "mới";
    const ok = await confirmDialog(
      `Cập nhật lên v${version}?`,
      "Engine sẽ tải bản mới, cài đè lên bản hiện tại rồi khởi động lại trong vài giây. " +
        "Cài đặt, từ điển và dữ liệu của bạn được giữ nguyên.",
      { okLabel: "Cập nhật", danger: false },
    );
    if (!ok) return;
    updateButton(true);
    try {
      const result = await api("/api/update/install", { method: "POST" });
      if (!result.started) {
        updateButton(false);
        updateProgress(result.message || "Không bắt đầu được cập nhật.");
        return;
      }
      state.updateStarted = true;
      updateProgress(`Đang tải bản ${result.version}…`);
      toast(`Đang tải bản ${result.version}…`);
      startUpdatePoll();
    } catch (error) {
      updateButton(false);
      updateProgress(error.message);
      toast(error.message, "error");
    }
  }

  // -------------------------------------------------------------- event wiring

  function wire() {
    for (const tab of document.querySelectorAll("[data-tab]")) {
      tab.onclick = () => activateTab(tab.dataset.tab);
    }

    $("reload-voices").onclick = async () => {
      await loadVoices();
      toast("Đã quét lại giọng");
    };

    $("voice-select").onchange = async (event) => {
      const voice_id = event.target.value;
      try {
        await api("/settings/api", { method: "POST", body: JSON.stringify({ voice_id }) });
        state.settings = { ...(state.settings || {}), voice_id };
        toast("Đã chọn giọng đọc");
      } catch (error) {
        toast(error.message, "error");
      }
    };

    $("speed-range").oninput = (event) => {
      $("speed-value").textContent = `${Number(event.target.value).toFixed(2)}×`;
    };
    $("speed-range").onchange = (event) => setSpeed(event.target.value);

    $("test-button").onclick = async () => {
      const text = $("test-text").value.trim();
      if (!text) return;
      try {
        const response = await fetch("/api/tts/preview", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text, use_dictionary: true }),
        });
        if (!response.ok) throw new Error(await responseError(response));
        playBlob(await response.blob());
      } catch (error) {
        toast(error.message, "error");
      }
    };

    $("toggle-autostart").onclick = async (event) => {
      const enabled = event.currentTarget.dataset.enabled !== "true";
      try {
        const result = await api("/api/engine/autostart", {
          method: "POST",
          body: JSON.stringify({ enabled }),
        });
        toast(result.message || "Đã cập nhật");
        await loadEngine();
      } catch (error) {
        toast(error.message, "error");
      }
    };

    $("update-install").onclick = installUpdate;

    $("cleanup-autostart").onclick = async (event) => {
      const button = event.currentTarget;
      button.disabled = true;
      try {
        const result = await api("/api/engine/cleanup", { method: "POST" });
        toast(result.message || "Đã gỡ khởi động cùng máy");
        await loadEngine();
      } catch (error) {
        toast(error.message, "error");
      } finally {
        button.disabled = false;
      }
    };

    $("entry-add").onclick = addEntry;
    for (const id of ["entry-term", "entry-read"]) {
      $(id).addEventListener("keydown", (event) => {
        if (event.key === "Enter") {
          event.preventDefault();
          addEntry();
        }
      });
    }
    $("entry-term").addEventListener("keydown", (event) => {
      if (event.key === "Enter") $("entry-read").focus();
    });

    $("preview-input").addEventListener("input", () => {
      clearTimeout(wire._previewTimer);
      wire._previewTimer = setTimeout(updatePreview, 250);
    });
    $("preview-without").onclick = () => playPreview(false);
    $("preview-with").onclick = () => playPreview(true);

    $("import-file").addEventListener("change", async (event) => {
      const file = event.target.files?.[0];
      if (!file) return;
      const text = await file.text();
      const format = file.name.endsWith(".json") ? "json" : file.name.endsWith(".csv") ? "csv" : "txt";
      try {
        const result = await api("/api/dictionary/import", {
          method: "POST",
          body: JSON.stringify({ text, format }),
        });
        toast(`Đã nhập ${result.added} mục` + (result.skipped ? `, bỏ qua ${result.skipped}` : ""));
        event.target.value = "";
        await loadDictionary();
      } catch (error) {
        toast(error.message, "error");
      }
    });

    $("export-csv").onclick = () => {
      window.location.href = "/api/dictionary/export";
    };

    $("reset-dict").onclick = async () => {
      const ok = await confirmDialog(
        "Khôi phục từ điển mặc định?",
        "Tất cả mục bạn đã thêm sẽ bị xoá. Bộ từ điển có sẵn của ứng dụng vẫn được giữ.",
      );
      if (!ok) return;
      try {
        await api("/api/dictionary/reset", { method: "POST" });
        toast("Đã khôi phục mặc định");
        await loadDictionary();
      } catch (error) {
        toast(error.message, "error");
      }
    };

    $("shutdown").onclick = async () => {
      const ok = await confirmDialog(
        "Thoát engine?",
        "Video sẽ không có giọng đọc cho đến khi bạn mở lại Riu Voice Engine.",
      );
      if (!ok) return;
      try {
        await api("/api/engine/shutdown", { method: "POST" });
        $("engine-status").textContent = "Đã thoát. Mở lại bằng “Riu Voice Engine”.";
      } catch (error) {
        toast(error.message, "error");
      }
    };
  }

  async function boot() {
    wire();
    const ok = await loadEngine();
    if (!ok) return;
    await loadSettings();
    await loadVoices();
    await loadUpdate();
    // An update started before a reload keeps running on the server: resume
    // watching it instead of showing "no update" while files are being swapped.
    try {
      const status = await api("/api/update/status");
      if (status.state === "done") {
        updateProgress(`Đã cập nhật lên v${status.version || ""}.`);
        api("/api/update/status/clear", { method: "POST" }).catch(() => {});
      } else if (status.state && status.state !== "idle") {
        startUpdatePoll();
      }
    } catch {
      /* older engine without the update routes */
    }
    if (location.hash === "#dictionary") activateTab("dictionary");
    setInterval(() => {
      if (!$("engine-status").textContent.includes("Đã thoát")) loadEngine();
    }, 15000);
  }

  document.addEventListener("DOMContentLoaded", boot);
})();
