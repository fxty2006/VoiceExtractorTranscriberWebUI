/**
 * プロジェクト保存・再開・履歴管理モジュール (static/js/project_manager.js)
 * 軽量 JSON 方式で作業状態（編集後テキスト・翻訳・タイムスタンプ補正・各種設定）を保存/復元し、
 * 履歴リストからの削除時に関連 Temp フォルダを安全ガード付きで同時削除する。
 */
(function (global) {
  let cachedProjects = [];

  function els() {
    return {
      btnOpen: document.getElementById("btnOpenProjectModal"),
      overlay: document.getElementById("projectModalOverlay"),
      btnClose: document.getElementById("btnCloseProjectModal"),
      btnOpenFolder: document.getElementById("btnOpenProjectsFolder"),
      currentBanner: document.getElementById("projectCurrentBanner"),
      nameInput: document.getElementById("projectNameInput"),
      btnOverwrite: document.getElementById("btnOverwriteProject"),
      btnSaveNew: document.getElementById("btnSaveNewProject"),
      btnRefresh: document.getElementById("btnRefreshProjects"),
      deleteTempCheck: document.getElementById("projectDeleteTempCheck"),
      historyList: document.getElementById("projectHistoryList"),
    };
  }

  function formatDateTime(isoStr) {
    if (!isoStr) return "-";
    const d = new Date(isoStr);
    if (Number.isNaN(d.getTime())) return String(isoStr).replace("T", " ");
    const yyyy = d.getFullYear();
    const mm = String(d.getMonth() + 1).padStart(2, "0");
    const dd = String(d.getDate()).padStart(2, "0");
    const hh = String(d.getHours()).padStart(2, "0");
    const mi = String(d.getMinutes()).padStart(2, "0");
    return `${yyyy}/${mm}/${dd} ${hh}:${mi}`;
  }

  function makeBadge(text, variant = "") {
    const span = document.createElement("span");
    span.className = variant ? `project-badge ${variant}` : "project-badge";
    span.textContent = text;
    return span;
  }

  function updateHeaderBanner() {
    const { currentBanner, btnOverwrite, nameInput } = els();
    const st = global.AppState.state;
    const hasCurrent = Boolean(st.currentProjectId);

    if (currentBanner) {
      currentBanner.classList.toggle("has-project", hasCurrent);
      if (hasCurrent) {
        const label = st.currentProjectName || st.currentProjectId;
        const fileNote = st.originalFilename ? ` / 元ファイル: ${st.originalFilename}` : "";
        currentBanner.textContent = `編集中プロジェクト: 「${label}」${fileNote}`;
      } else if (st.sessionId) {
        currentBanner.textContent = `現在の状態: 未保存（元ファイル: ${st.originalFilename || "読込済"}）`;
      } else {
        currentBanner.textContent = "現在の状態: 未保存（ファイルを読み込むかテキストを入力すると保存できます）";
      }
    }

    if (btnOverwrite) {
      btnOverwrite.disabled = !hasCurrent || st.busy;
    }

    if (nameInput && !nameInput.value.trim()) {
      nameInput.value = st.currentProjectName || st.baseName || "";
    }
  }

  function renderHistoryList() {
    const { historyList, deleteTempCheck } = els();
    if (!historyList) return;
    historyList.textContent = "";

    const st = global.AppState.state;
    const delTempOn = Boolean(!deleteTempCheck || deleteTempCheck.checked);

    if (!Array.isArray(cachedProjects) || cachedProjects.length === 0) {
      const empty = document.createElement("div");
      empty.className = "hf-detail-loading";
      empty.textContent = "保存済みのプロジェクト履歴はまだありません。上の「✨ 新規保存」から作業状態を保存できます。";
      historyList.appendChild(empty);
      return;
    }

    cachedProjects.forEach((item) => {
      const isCurrentProject = Boolean(st.currentProjectId && st.currentProjectId === item.project_id);
      const isCurrentSession = Boolean(st.sessionId && item.session_id && st.sessionId === item.session_id);

      const card = document.createElement("div");
      card.className = isCurrentProject ? "project-history-card is-current" : "project-history-card";

      const main = document.createElement("div");
      main.className = "project-history-main";

      const titleRow = document.createElement("div");
      titleRow.className = "project-history-title-row";

      const nameEl = document.createElement("span");
      nameEl.className = "project-history-name";
      nameEl.textContent = item.name || "無題プロジェクト";
      titleRow.appendChild(nameEl);

      if (isCurrentProject) {
        titleRow.appendChild(makeBadge("編集中", "project-badge-accent"));
      }
      main.appendChild(titleRow);

      const metaEl = document.createElement("div");
      metaEl.className = "project-history-meta";
      const filePart = item.original_filename || "元ファイル未記録";
      const durPart = item.duration > 0 ? global.AppState.formatDuration(item.duration) : "--:--";
      metaEl.textContent = `更新: ${formatDateTime(item.updated_at)} / ${filePart} (${durPart})`;
      main.appendChild(metaEl);

      const badges = document.createElement("div");
      badges.className = "project-history-badges";
      if (item.separated) badges.appendChild(makeBadge("分離済", "project-badge-ok"));
      if (item.transcribed) badges.appendChild(makeBadge("文字起こし済", "project-badge-ok"));
      if (item.translated) badges.appendChild(makeBadge("翻訳済", "project-badge-ok"));

      if (item.session_exists) {
        badges.appendChild(
          makeBadge(`Temp: ${Number(item.temp_mb || 0).toFixed(1)} MB (${item.temp_files || 0}件)`, "project-badge-accent")
        );
      } else if (item.session_id) {
        badges.appendChild(makeBadge("⚠ Tempなし（テキストのみ復元可）", "project-badge-danger"));
      }

      if (item.shared_session && item.session_exists) {
        badges.appendChild(makeBadge("共有Temp（削除保護）", "project-badge-warn"));
      } else if (isCurrentSession && item.session_exists) {
        badges.appendChild(makeBadge("作業中Temp（削除保護）", "project-badge-warn"));
      }
      main.appendChild(badges);

      const actions = document.createElement("div");
      actions.className = "project-history-actions";

      const btnLoad = document.createElement("button");
      btnLoad.type = "button";
      btnLoad.className = "btn btn-primary btn-xs";
      btnLoad.textContent = "📂 再開";
      btnLoad.disabled = st.busy;
      btnLoad.addEventListener("click", () => loadProject(item.project_id));

      const btnDel = document.createElement("button");
      btnDel.type = "button";
      btnDel.className = "btn btn-secondary btn-xs";
      const canRemoveTemp = delTempOn && item.session_exists && !item.shared_session && !isCurrentSession;
      btnDel.textContent = canRemoveTemp ? "🗑 削除（Tempも削除）" : "🗑 履歴を削除";
      btnDel.disabled = st.busy;
      btnDel.addEventListener("click", () => removeProject(item));

      actions.appendChild(btnLoad);
      actions.appendChild(btnDel);

      card.appendChild(main);
      card.appendChild(actions);
      historyList.appendChild(card);
    });
  }

  async function refreshList() {
    const { historyList } = els();
    if (historyList) {
      historyList.textContent = "";
      const loading = document.createElement("div");
      loading.className = "hf-detail-loading";
      loading.textContent = "履歴を読み込み中...";
      historyList.appendChild(loading);
    }
    try {
      const res = await global.AppApi.apiJson("/api/projects");
      cachedProjects = Array.isArray(res.projects) ? res.projects : [];
      renderHistoryList();
    } catch (err) {
      if (historyList) {
        historyList.textContent = "";
        const errDiv = document.createElement("div");
        errDiv.className = "hf-warn-box";
        errDiv.textContent = `履歴取得エラー: ${err.message}`;
        historyList.appendChild(errDiv);
      }
    }
  }

  function openModal() {
    const { overlay, nameInput } = els();
    if (!overlay) return;
    if (nameInput) {
      const st = global.AppState.state;
      nameInput.value = st.currentProjectName || (st.sessionId ? st.baseName : "");
    }
    updateHeaderBanner();
    overlay.style.display = "flex";
    void overlay.offsetWidth;
    overlay.classList.add("active");
    refreshList();
  }

  function closeModal() {
    const { overlay } = els();
    if (!overlay) return;
    overlay.classList.remove("active");
    setTimeout(() => {
      if (!overlay.classList.contains("active")) {
        overlay.style.display = "none";
      }
    }, 220);
  }

  function buildProjectPayload(overwrite = false) {
    const st = global.AppState.state;
    const { nameInput } = els();
    const transcriptArea = document.getElementById("transcriptArea");
    const translatedArea = document.getElementById("translatedArea");
    const cfg =
      global.AppApi && global.AppApi.collectConfigValues
        ? global.AppApi.collectConfigValues()
        : {};
    const mixer =
      global.AudioVideoSync && global.AudioVideoSync.getExportParams
        ? global.AudioVideoSync.getExportParams()
        : {};

    const rawName = nameInput ? nameInput.value.trim() : "";
    const fallbackName = st.originalFilename ? st.baseName : "無題プロジェクト";

    return {
      project_id: overwrite && st.currentProjectId ? st.currentProjectId : null,
      name: rawName || fallbackName,
      session_id: st.sessionId || "",
      original_filename: st.originalFilename || "",
      has_video: Boolean(st.hasVideo),
      duration: Number(st.duration) || 0,
      separated: Boolean(st.separated),
      transcribed: Boolean(st.transcribed),
      process_mode: cfg.process_mode || global.AppState.getSelectedMode(),
      model_name: cfg.model_name || "uvr_mdx_net_inst_hq_5",
      strength: Number(cfg.strength ?? 85),
      mixer: {
        vol_a_pct: Number(mixer.vol_a_pct ?? 100),
        vol_b_pct: Number(mixer.vol_b_pct ?? 100),
        mute_a: Boolean(mixer.mute_a),
        mute_b: Boolean(mixer.mute_b),
        solo_a: Boolean(mixer.solo_a),
        solo_b: Boolean(mixer.solo_b),
      },
      transcript: {
        text_area: transcriptArea ? transcriptArea.value : "",
        plain_text: st.plainText || "",
        timestamp_text: st.timestampText || "",
        srt_text: st.srtText || "",
        transcript_edited: Boolean(st.transcriptEdited),
        segments: global.AppState.cloneSegments(st.segments || []),
        base_segments: global.AppState.cloneSegments(st.baseSegments || []),
        timing_offset_sec: Number(st.timingOffsetSec) || 0,
        last_detected_lang: st.lastDetectedLang || "",
      },
      translation: {
        translated_area: translatedArea ? translatedArea.value : "",
        plain_ja_text: st.plainJaText || "",
        timestamp_ja_text: st.timestampJaText || "",
        srt_ja_text: st.srtJaText || "",
        srt_bilingual_text: st.srtBilingualText || "",
        translated_segments: global.AppState.cloneSegments(st.translatedSegments || []),
      },
      settings: cfg,
    };
  }

  async function saveProject(overwrite = false) {
    const st = global.AppState.state;
    const transcriptArea = document.getElementById("transcriptArea");
    const translatedArea = document.getElementById("translatedArea");
    const hasAnyContent = Boolean(
      st.sessionId ||
        (transcriptArea && transcriptArea.value.trim()) ||
        (translatedArea && translatedArea.value.trim())
    );
    if (!hasAnyContent) {
      global.AppState.showToast("保存するデータがありません。先にファイルを読み込むかテキストを入力してください。", true);
      return;
    }

    try {
      const payload = buildProjectPayload(overwrite);
      const res = await global.AppApi.apiJson("/api/projects/save", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      const savedProj = res.project || {};
      st.currentProjectId = savedProj.project_id || null;
      st.currentProjectName = savedProj.name || payload.name;
      cachedProjects = Array.isArray(res.projects) ? res.projects : cachedProjects;

      const { nameInput } = els();
      if (nameInput) nameInput.value = st.currentProjectName;

      updateHeaderBanner();
      renderHistoryList();
      if (res.temp_status) {
        global.AppState.updateTempStatus(res.temp_status);
      }
      global.AppState.showToast(
        overwrite
          ? `プロジェクトを上書き保存しました: 「${st.currentProjectName}」`
          : `プロジェクトを新規保存しました: 「${st.currentProjectName}」`
      );
    } catch (err) {
      global.AppState.showToast(`プロジェクト保存エラー: ${err.message}`, true);
    }
  }

  async function loadProject(projectId) {
    const st = global.AppState.state;
    global.AudioVideoSync.stopOriginalPlayer();
    global.AudioVideoSync.stopSyncedPlay(true);
    global.AppState.clearExportResult();

    try {
      const res = await global.AppApi.apiJson(`/api/projects/${encodeURIComponent(projectId)}`);
      const proj = res.project || {};
      const media = res.media || {};
      const tr = proj.transcript || {};
      const tl = proj.translation || {};
      const settings = proj.settings || {};
      const mixer = proj.mixer || {};

      // 設定とミキサー状態を先に適用
      const mergedCfg = Object.assign({}, settings, {
        process_mode: proj.process_mode || settings.process_mode,
        model_name: proj.model_name || settings.model_name,
        strength: proj.strength ?? settings.strength,
        slider_vol_a: mixer.vol_a_pct ?? settings.slider_vol_a,
        slider_vol_b: mixer.vol_b_pct ?? settings.slider_vol_b,
        mute_a: mixer.mute_a ?? settings.mute_a,
        mute_b: mixer.mute_b ?? settings.mute_b,
      });
      if (global.AppApi && global.AppApi.applyConfigToUi) {
        global.AppApi.applyConfigToUi(mergedCfg);
      }

      const sessionExists = Boolean(res.session_exists && media.session_exists);
      const origName = proj.original_filename || "";
      st.currentProjectId = proj.project_id || projectId;
      st.currentProjectName = proj.name || "";
      st.sessionId = sessionExists ? (proj.session_id || null) : null;
      st.originalFilename = origName;
      st.baseName = origName ? origName.replace(/\.[^/.]+$/, "") : (proj.name || "sample_video");
      st.hasVideo = Boolean(media.has_video ?? proj.has_video);
      st.duration = Number(media.duration ?? proj.duration) || 0;
      st.separated = Boolean(sessionExists && proj.separated && media.separated_files_exist);
      st.transcribed = Boolean(proj.transcribed || (tr.text_area && String(tr.text_area).trim()));

      st.plainText = tr.plain_text || "";
      st.timestampText = tr.timestamp_text || "";
      st.srtText = tr.srt_text || "";
      st.transcriptEdited = Boolean(tr.transcript_edited);
      st.segments = global.AppState.cloneSegments(tr.segments || []);
      st.baseSegments = global.AppState.cloneSegments(tr.base_segments || tr.segments || []);
      st.timingOffsetSec = Number(tr.timing_offset_sec) || 0;
      st.lastDetectedLang = tr.last_detected_lang || "";

      st.translatedSegments = global.AppState.cloneSegments(tl.translated_segments || []);
      st.plainJaText = tl.plain_ja_text || "";
      st.timestampJaText = tl.timestamp_ja_text || "";
      st.srtJaText = tl.srt_ja_text || "";
      st.srtBilingualText = tl.srt_bilingual_text || "";

      const transcriptArea = document.getElementById("transcriptArea");
      if (transcriptArea) transcriptArea.value = tr.text_area || "";
      const translatedArea = document.getElementById("translatedArea");
      if (translatedArea) translatedArea.value = tl.translated_area || "";

      const nameEl = document.getElementById("selectedFileName");
      const metaEl = document.getElementById("selectedFileMeta");
      if (nameEl) {
        nameEl.textContent = origName || `${st.currentProjectName}（テキストのみ）`;
      }
      if (metaEl) {
        const durStr = global.AppState.formatDuration(st.duration);
        if (sessionExists) {
          const videoTxt = st.hasVideo ? `映像 ${media.video_codec || "video"}` : "映像なし";
          const sizeTxt = media.file_size_mb ? ` / ${media.file_size_mb} MB` : "";
          metaEl.textContent = `長さ ${durStr}${sizeTxt} / 音声 ${media.audio_sr || "-"}Hz / ${videoTxt}`;
        } else {
          metaEl.textContent = "⚠ 関連 Temp ファイルが見つかりません（テキスト・翻訳・設定のみ復元）";
        }
      }

      if (sessionExists && media.original_audio_url) {
        global.AudioVideoSync.loadOriginalMedia(
          media.original_audio_url,
          media.video_preview_url || null,
          st.duration
        );
      } else {
        ["origAudioEl", "syncVideoPlayer"].forEach((id) => {
          const el = document.getElementById(id);
          if (el) {
            el.removeAttribute("src");
            if (typeof el.load === "function") el.load();
          }
        });
      }
      if (st.separated && media.track_a_url && media.track_b_url) {
        global.AudioVideoSync.loadSeparatedTracks(
          media.track_a_url,
          media.track_b_url,
          media.peaks_a || [],
          media.peaks_b || [],
          st.duration
        );
      } else {
        ["trackAAudioEl", "trackBAudioEl"].forEach((id) => {
          const el = document.getElementById(id);
          if (el) {
            el.removeAttribute("src");
            if (typeof el.load === "function") el.load();
          }
        });
        if (global.AudioVideoSync && global.AudioVideoSync.redrawWaveforms) {
          global.AudioVideoSync.redrawWaveforms(0);
        }
      }

      if (global.AudioVideoSync && global.AudioVideoSync.refreshSubtitle) {
        global.AudioVideoSync.refreshSubtitle();
      }
      global.AppState.updatePathPreview();
      if (res.temp_status) {
        global.AppState.updateTempStatus(res.temp_status);
      }
      global.AppState.refreshButtons();
      updateHeaderBanner();
      closeModal();

      if (sessionExists) {
        global.AppState.showToast(`プロジェクトを再開しました: 「${st.currentProjectName}」`);
      } else {
        global.AppState.showToast(
          `プロジェクト「${st.currentProjectName}」のテキスト・設定を復元しました（Tempファイルが存在しないため音声・映像再生は無効です）`,
          true
        );
      }
    } catch (err) {
      global.AppState.showToast(`プロジェクト再開エラー: ${err.message}`, true);
    }
  }

  async function removeProject(item) {
    const st = global.AppState.state;
    const { deleteTempCheck } = els();
    const wantDeleteTemp = Boolean(!deleteTempCheck || deleteTempCheck.checked);
    const isCurrentSession = Boolean(st.sessionId && item.session_id && st.sessionId === item.session_id);

    let msg = `プロジェクト履歴「${item.name}」を削除しますか？`;
    if (wantDeleteTemp && item.session_exists) {
      if (isCurrentSession) {
        msg += "\n（※現在画面で開いているセッションのため、Tempファイルは保持され履歴のみ削除されます）";
      } else if (item.shared_session) {
        msg += "\n（※他の保存済みプロジェクトと同じセッションを共有しているため、Tempファイルは保持され履歴のみ削除されます）";
      } else {
        msg += `\n\n関連する Temp ファイル（${item.temp_files || 0}件 / ${Number(item.temp_mb || 0).toFixed(1)} MB）も一緒に完全削除します。`;
      }
    } else {
      msg += "\n（※履歴 JSON のみ削除し、Temp ファイルは残します）";
    }

    if (!window.confirm(msg)) return;

    try {
      const qs = new URLSearchParams({
        delete_temp: wantDeleteTemp ? "true" : "false",
      });
      if (st.sessionId) {
        qs.set("current_session_id", st.sessionId);
      }
      const res = await global.AppApi.apiJson(
        `/api/projects/${encodeURIComponent(item.project_id)}?${qs.toString()}`,
        { method: "DELETE" }
      );

      if (st.currentProjectId === item.project_id) {
        st.currentProjectId = null;
        st.currentProjectName = "";
      }

      cachedProjects = Array.isArray(res.projects) ? res.projects : [];
      updateHeaderBanner();
      renderHistoryList();
      if (res.temp_status) {
        global.AppState.updateTempStatus(res.temp_status);
      }

      if (res.temp_deleted) {
        global.AppState.showToast(
          `履歴「${res.deleted_name}」と関連 Temp（${res.deleted_temp_files}件 / ${Number(res.deleted_temp_mb).toFixed(1)} MB）を削除しました。`
        );
      } else if (res.temp_skipped_reason === "current_session") {
        global.AppState.showToast(
          `履歴「${res.deleted_name}」を削除しました（現在作業中のため Temp は保護・保持）。`
        );
      } else if (res.temp_skipped_reason === "shared_session") {
        global.AppState.showToast(
          `履歴「${res.deleted_name}」を削除しました（他履歴と共有中のため Temp は保護・保持）。`
        );
      } else {
        global.AppState.showToast(`履歴「${res.deleted_name}」を削除しました。`);
      }
    } catch (err) {
      global.AppState.showToast(`履歴削除エラー: ${err.message}`, true);
    }
  }

  async function openFolder() {
    try {
      const res = await global.AppApi.apiJson("/api/projects/open-folder", { method: "POST" });
      if (!res.opened) {
        global.AppState.showToast("projects フォルダを開けませんでした。", true);
      }
    } catch (err) {
      global.AppState.showToast(`フォルダ表示エラー: ${err.message}`, true);
    }
  }

  function bindEvents() {
    const {
      btnOpen,
      overlay,
      btnClose,
      btnOpenFolder,
      btnOverwrite,
      btnSaveNew,
      btnRefresh,
      deleteTempCheck,
    } = els();

    if (btnOpen) btnOpen.addEventListener("click", openModal);
    if (btnClose) btnClose.addEventListener("click", closeModal);
    if (btnOpenFolder) btnOpenFolder.addEventListener("click", openFolder);
    if (btnOverwrite) btnOverwrite.addEventListener("click", () => saveProject(true));
    if (btnSaveNew) btnSaveNew.addEventListener("click", () => saveProject(false));
    if (btnRefresh) btnRefresh.addEventListener("click", refreshList);
    if (deleteTempCheck) deleteTempCheck.addEventListener("change", renderHistoryList);

    if (overlay) {
      overlay.addEventListener("click", (e) => {
        if (e.target === overlay) closeModal();
      });
    }

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && overlay && overlay.classList.contains("active")) {
        closeModal();
      }
    });
  }

  global.ProjectManager = {
    bindEvents,
    openModal,
    closeModal,
    refreshList,
  };
})(window);
