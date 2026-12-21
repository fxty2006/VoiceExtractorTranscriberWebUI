/**
 * UI状態管理モジュール (static/js/ui_state.js)
 * ボタンの暗転（disabled）状態遷移、パスプリフィックスプレビュー、Temp状態表示、トースト通知を一元管理する。
 */
(function (global) {
  const state = {
    sessionId: null,
    currentProjectId: null,
    currentProjectName: "",
    originalFilename: "",
    baseName: "sample_video",
    hasVideo: false,
    duration: 0,
    separated: false,
    transcribed: false,
    busy: false,
    busyText: "",
    gpuLabel: "確認中...",
    ffmpegOk: true,
    plainText: "",
    timestampText: "",
    srtText: "",
    transcriptEdited: false,
    segments: [],
    baseSegments: [],
    translatedSegments: [],
    plainJaText: "",
    timestampJaText: "",
    srtJaText: "",
    srtBilingualText: "",
    lastDetectedLang: "",
    timingOffsetSec: 0,
    subtitlePreviewMode: "off",
  };

  let toastTimer = null;

  function showToast(msg, isError = false) {
    const el = document.getElementById("toast");
    if (!el) return;
    clearTimeout(toastTimer);
    el.textContent = "";
    el.classList.toggle("error", Boolean(isError));

    const textNode = document.createElement("div");
    textNode.className = "toast-msg";
    textNode.textContent = String(msg ?? "");
    el.appendChild(textNode);

    if (isError) {
      const actions = document.createElement("div");
      actions.className = "toast-actions";

      const copyBtn = document.createElement("button");
      copyBtn.type = "button";
      copyBtn.className = "toast-btn";
      copyBtn.textContent = "📋 コピー";
      copyBtn.addEventListener("click", async () => {
        const raw = String(msg ?? "");
        try {
          await navigator.clipboard.writeText(raw);
          copyBtn.textContent = "✅ コピー済";
        } catch (_) {
          copyBtn.textContent = "コピー不可";
        }
      });

      const closeBtn = document.createElement("button");
      closeBtn.type = "button";
      closeBtn.className = "toast-btn toast-btn-close";
      closeBtn.textContent = "✕ 閉じる";
      closeBtn.addEventListener("click", () => {
        el.classList.remove("show");
      });

      actions.appendChild(copyBtn);
      actions.appendChild(closeBtn);
      el.appendChild(actions);
    }

    el.classList.add("show");
    if (!isError) {
      toastTimer = setTimeout(() => el.classList.remove("show"), 3400);
    }
  }

  function formatDuration(sec) {
    const total = Math.max(0, Math.floor(Number(sec) || 0));
    const m = String(Math.floor(total / 60)).padStart(2, "0");
    const s = String(total % 60).padStart(2, "0");
    return `${m}:${s}`;
  }

  function formatDisplayTime(seconds) {
    const sec = Math.max(0, Number(seconds) || 0);
    const mins = Math.floor(sec / 60);
    const rem = sec - mins * 60;
    const remStr = rem.toFixed(2).padStart(5, "0");
    return `${String(mins).padStart(2, "0")}:${remStr}`;
  }

  function formatSrtTime(seconds) {
    const msTotal = Math.max(0, Math.round((Number(seconds) || 0) * 1000));
    const hours = Math.floor(msTotal / 3600000);
    const remH = msTotal % 3600000;
    const mins = Math.floor(remH / 60000);
    const remM = remH % 60000;
    const secs = Math.floor(remM / 1000);
    const millis = remM % 1000;
    return `${String(hours).padStart(2, "0")}:${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")},${String(millis).padStart(3, "0")}`;
  }

  function parseTimeToken(token) {
    const cleaned = String(token || "").trim().replace(",", ".");
    const parts = cleaned.split(":");
    if (parts.length === 2) {
      const m = Number(parts[0]);
      const s = Number(parts[1]);
      if (Number.isFinite(m) && Number.isFinite(s) && m >= 0 && s >= 0) {
        return m * 60 + s;
      }
      return null;
    }
    if (parts.length === 3) {
      const h = Number(parts[0]);
      const m = Number(parts[1]);
      const s = Number(parts[2]);
      if (Number.isFinite(h) && Number.isFinite(m) && Number.isFinite(s) && h >= 0 && m >= 0 && s >= 0) {
        return h * 3600 + m * 60 + s;
      }
      return null;
    }
    return null;
  }

  function cloneSegments(list) {
    if (!Array.isArray(list)) return [];
    return list
      .map((s) => {
        const start = Math.max(0, Number(s?.start) || 0);
        const end = Math.max(start, Number(s?.end) || start);
        const text = String(s?.text ?? "").trim();
        return { start: Math.round(start * 1000) / 1000, end: Math.round(end * 1000) / 1000, text };
      })
      .filter((s) => s.text.length > 0);
  }

  function parseTranscriptText(rawText) {
    const lines = String(rawText || "").split(/\r?\n/);
    const re = /^\[\s*(\d{1,3}:\d{2}(?::\d{2})?(?:[.,]\d{1,3})?)\s*-->\s*(\d{1,3}:\d{2}(?::\d{2})?(?:[.,]\d{1,3})?)\s*\]\s*(.*)$/;
    const parsed = [];
    for (const line of lines) {
      const m = line.trim().match(re);
      if (!m) continue;
      const start = parseTimeToken(m[1]);
      const end = parseTimeToken(m[2]);
      const text = String(m[3] || "").trim();
      if (start === null || end === null || !text) continue;
      const safeStart = Math.max(0, start);
      const safeEnd = Math.max(safeStart, end);
      parsed.push({
        start: Math.round(safeStart * 1000) / 1000,
        end: Math.round(safeEnd * 1000) / 1000,
        text,
      });
    }
    return parsed;
  }

  function segmentsToTimestampText(segments) {
    return cloneSegments(segments)
      .map((s) => `[${formatDisplayTime(s.start)} --> ${formatDisplayTime(s.end)}] ${s.text}`)
      .join("\n");
  }

  function segmentsToPlainText(segments) {
    return cloneSegments(segments)
      .map((s) => s.text)
      .join("\n");
  }

  function segmentsToSrt(segments) {
    const list = cloneSegments(segments);
    if (list.length === 0) return "";
    const blocks = list.map((s, idx) => `${idx + 1}\n${formatSrtTime(s.start)} --> ${formatSrtTime(s.end)}\n${s.text}`);
    return `${blocks.join("\n\n")}\n`;
  }

  function segmentsToBilingualSrt(origSegments, jaSegments) {
    const origList = Array.isArray(origSegments) ? origSegments : [];
    const jaList = Array.isArray(jaSegments) ? jaSegments : [];
    const count = Math.max(origList.length, jaList.length);
    const blocks = [];
    let idx = 1;
    for (let i = 0; i < count; i++) {
      const orig = origList[i] || null;
      const ja = jaList[i] || null;
      const base = ja || orig;
      if (!base) continue;
      const origTxt = String(orig?.text ?? "").trim();
      const jaTxt = String(ja?.text ?? "").trim();
      if (!origTxt && !jaTxt) continue;
      const lines = [origTxt, jaTxt].filter(Boolean);
      blocks.push(`${idx}\n${formatSrtTime(base.start)} --> ${formatSrtTime(base.end)}\n${lines.join("\n")}`);
      idx += 1;
    }
    return blocks.length > 0 ? `${blocks.join("\n\n")}\n` : "";
  }

  function applyTimingOffset(deltaSec, reset = false) {
    if (!Array.isArray(state.baseSegments) || state.baseSegments.length === 0) {
      return false;
    }
    const nextOffset = reset
      ? 0
      : Math.round(((Number(state.timingOffsetSec) || 0) + Number(deltaSec || 0)) * 1000) / 1000;
    state.timingOffsetSec = nextOffset;

    const shifted = state.baseSegments.map((s) => {
      const start = Math.max(0, Math.round((s.start + nextOffset) * 1000) / 1000);
      const end = Math.max(start, Math.round((s.end + nextOffset) * 1000) / 1000);
      return { start, end, text: s.text };
    });

    state.segments = shifted;
    state.timestampText = segmentsToTimestampText(shifted);
    state.plainText = segmentsToPlainText(shifted);
    state.srtText = segmentsToSrt(shifted);

    const area = document.getElementById("transcriptArea");
    const tsCheck = document.getElementById("timestampCheck");
    if (area && (!tsCheck || tsCheck.checked)) {
      area.value = state.timestampText;
    }
    return true;
  }

  function sanitizeFilenamePart(name) {
    return String(name || "")
      .replace(/[<>:"/\\|?*\x00-\x1f]/g, "_")
      .replace(/^[ .]+|[ .]+$/g, "")
      .replace(/__+/g, "_");
  }

  function getSelectedMode() {
    const radio = document.querySelector('input[name="processMode"]:checked');
    return radio ? radio.value : "vocal_extract";
  }

  function setBusy(busy, message = "") {
    state.busy = Boolean(busy);
    state.busyText = message;
    renderHeaderStatus();
    refreshButtons();
  }

  function renderHeaderStatus() {
    const badge = document.getElementById("systemStatusBadge");
    const badgeText = document.getElementById("systemStatusText");
    const gpuMeta = document.getElementById("gpuDeviceMeta");
    if (gpuMeta) {
      gpuMeta.textContent = `推論エンジン: ${state.gpuLabel}`;
    }
    if (!badge || !badgeText) return;

    badge.classList.remove("busy", "warn", "err");
    if (state.busy) {
      badge.classList.add("busy");
      badgeText.textContent = state.busyText || "処理実行中...";
    } else if (!state.ffmpegOk) {
      badge.classList.add("err");
      badgeText.textContent = "ffmpeg未検出（PATHを確認してください）";
    } else {
      badgeText.textContent = `稼働中 (${state.gpuLabel})`;
    }
  }

  function updateVideoPanelVisibility() {
    const inputTypeBadge = document.getElementById("inputTypeBadge");
    const videoStage = document.getElementById("videoStage");
    const videoPlayer = document.getElementById("syncVideoPlayer");
    const videoPlaceholder = document.getElementById("videoPlaceholder");
    const videoNotice = document.getElementById("videoAudioOnlyNotice");
    const syncLabel = document.getElementById("syncTrackLabel");
    const videoFileHud = document.getElementById("videoFileHud");

    if (!state.sessionId) {
      if (inputTypeBadge) inputTypeBadge.textContent = "ファイル待機中";
      if (videoStage) videoStage.style.display = "flex";
      if (videoPlayer) videoPlayer.style.display = "none";
      if (videoPlaceholder) videoPlaceholder.style.display = "block";
      if (videoNotice) videoNotice.style.display = "none";
      if (syncLabel) syncLabel.textContent = "🔗 ファイル読み込み待ち";
      if (videoFileHud) videoFileHud.textContent = "ファイル未読込";
      return;
    }

    if (videoFileHud) {
      videoFileHud.textContent = state.hasVideo
        ? `${state.originalFilename} (映像無音・下のトラック音声と同期)`
        : `${state.originalFilename} (音声ファイル)`;
    }

    if (!state.hasVideo) {
      if (inputTypeBadge) inputTypeBadge.textContent = "音声のみモード";
      if (videoStage) videoStage.style.display = "none";
      if (videoPlayer) videoPlayer.style.display = "none";
      if (videoNotice) videoNotice.style.display = "block";
      if (syncLabel) syncLabel.textContent = "音声のみ入力";
    } else {
      if (inputTypeBadge) inputTypeBadge.textContent = "動画モード";
      if (videoStage) videoStage.style.display = "flex";
      if (videoNotice) videoNotice.style.display = "none";
      if (videoPlayer && videoPlayer.getAttribute("src")) {
        videoPlayer.style.display = "block";
        if (videoPlaceholder) videoPlaceholder.style.display = "none";
      } else {
        if (videoPlayer) videoPlayer.style.display = "none";
        if (videoPlaceholder) videoPlaceholder.style.display = "block";
      }
      if (syncLabel) {
        syncLabel.textContent = state.separated
          ? "🔗 音声再生・シーク連動 ON"
          : "🔗 音声再生・シーク連動（分離待ち）";
      }
    }
  }

  function refreshButtons() {
    const hasFile = Boolean(state.sessionId);
    const separated = Boolean(state.separated);
    const hasVideo = Boolean(state.hasVideo);
    const transcriptArea = document.getElementById("transcriptArea");
    const hasText = Boolean(transcriptArea && transcriptArea.value.trim());
    const translatedArea = document.getElementById("translatedArea");
    const hasJaText = Boolean(translatedArea && translatedArea.value.trim());
    const textReady = separated && (state.transcribed || hasText);
    const locked = state.busy;

    const btnSeparate = document.getElementById("btnSeparate");
    if (btnSeparate) {
      btnSeparate.disabled = locked || !hasFile;
    }

    const previewBadge = document.getElementById("previewStatusBadge");
    const unprocessedNote = document.getElementById("unprocessedPreviewNote");
    if (previewBadge && unprocessedNote) {
      if (!hasFile) {
        previewBadge.textContent = "未分離（ファイル読込待ち）";
        previewBadge.classList.remove("ready");
        unprocessedNote.style.display = "block";
      } else if (!separated) {
        previewBadge.textContent = "未分離（分離実行待ち）";
        previewBadge.classList.remove("ready");
        unprocessedNote.style.display = "block";
      } else if (!hasVideo) {
        previewBadge.textContent = state.transcribed
          ? "一時プレビュー中（音声のみ・文字起こし完了）"
          : "一時プレビュー中（音声のみ入力）";
        previewBadge.classList.add("ready");
        unprocessedNote.style.display = "none";
      } else {
        previewBadge.textContent = state.transcribed
          ? "一時プレビュー中（文字起こし完了）"
          : "一時プレビュー中（保存ボタン押下時のみ本保存）";
        previewBadge.classList.add("ready");
        unprocessedNote.style.display = "none";
      }
    }

    const btnTranscribe = document.getElementById("btnTranscribe");
    const noteTranscribe = document.getElementById("noteTranscribe");
    const btnCopy = document.getElementById("btnCopyTranscript");
    const btnSaveAll = document.getElementById("btnSaveAll");
    const subSaveAll = document.getElementById("subSaveAll");
    const btnTrackA = document.getElementById("btnSaveTrackA") || document.getElementById("btnSaveWav");
    const subTrackA = document.getElementById("subSaveTrackA") || document.getElementById("subSaveWav");
    const btnTrackB = document.getElementById("btnSaveTrackB");
    const subTrackB = document.getElementById("subSaveTrackB");
    const btnRepMp4 = document.getElementById("btnSaveReplacedMp4");
    const subRepMp4 = document.getElementById("subSaveReplacedMp4");
    const btnVidOnly = document.getElementById("btnSaveVideoOnlyMp4");
    const subVidOnly = document.getElementById("subSaveVideoOnlyMp4");
    const btnTxt = document.getElementById("btnSaveTxt");
    const subTxt = document.getElementById("subSaveTxt");

    if (!separated) {
      if (btnTranscribe) btnTranscribe.disabled = true;
      if (noteTranscribe) {
        noteTranscribe.style.display = "inline-block";
        noteTranscribe.textContent = "🔒 音声分離が未実行のため無効";
      }
      if (btnCopy) btnCopy.disabled = !hasText;

      if (btnSaveAll) btnSaveAll.disabled = true;
      if (subSaveAll) subSaveAll.textContent = "🔒 音声分離が未処理のため暗転（無効）";

      if (btnTrackA) btnTrackA.disabled = true;
      if (subTrackA) subTrackA.textContent = "🔒 音声分離が未処理のため暗転（無効）";

      if (btnTrackB) btnTrackB.disabled = true;
      if (subTrackB) subTrackB.textContent = "🔒 音声分離が未処理のため暗転（無効）";

      if (btnRepMp4) btnRepMp4.disabled = true;
      if (subRepMp4) subRepMp4.textContent = "🔒 音声分離が未処理のため暗転（無効）";

      if (btnVidOnly) btnVidOnly.disabled = true;
      if (subVidOnly) subVidOnly.textContent = "🔒 動画処理待ちのため暗転（無効）";

      if (btnTxt) btnTxt.disabled = true;
      if (subTxt) subTxt.textContent = "🔒 文字起こし未実行のため暗転（無効）";
    } else {
      if (btnTranscribe) btnTranscribe.disabled = locked;
      if (noteTranscribe) noteTranscribe.style.display = "none";
      if (btnCopy) btnCopy.disabled = !hasText;

      if (btnSaveAll) {
        btnSaveAll.disabled = locked;
        if (hasVideo && textReady && hasText) {
          if (subSaveAll) subSaveAll.textContent = "✨ 音声（A/B）・動画差し替え・映像のみ・字幕テキストを一括書き出し";
        } else if (hasVideo) {
          if (subSaveAll) subSaveAll.textContent = "✨ 音声（A/B）・動画差し替え・映像のみを一括書き出し";
        } else if (textReady && hasText) {
          if (subSaveAll) subSaveAll.textContent = "✨ 音声（A/B）・字幕テキストを一括書き出し";
        } else {
          if (subSaveAll) subSaveAll.textContent = "✨ 音声（トラックA・B）を一括書き出し";
        }
      }

      if (btnTrackA) btnTrackA.disabled = locked;
      if (subTrackA) subTrackA.textContent = "24bit / 48kHz WAV（抽出された声のみ保存）";

      if (btnTrackB) btnTrackB.disabled = locked;
      if (subTrackB) subTrackB.textContent = "24bit / 48kHz WAV（抽出された背景音/BGMのみ保存）";

      if (hasVideo) {
        if (btnRepMp4) btnRepMp4.disabled = locked;
        if (subRepMp4) subRepMp4.textContent = "映像無劣化コピー（-c:v copy）";
        if (btnVidOnly) btnVidOnly.disabled = locked;
        if (subVidOnly) subVidOnly.textContent = "映像無劣化・音声完全除去（-an）";
      } else {
        if (btnRepMp4) btnRepMp4.disabled = true;
        if (subRepMp4) subRepMp4.textContent = "🔒 音声ファイル入力のため対象外（暗転）";
        if (btnVidOnly) btnVidOnly.disabled = true;
        if (subVidOnly) subVidOnly.textContent = "🔒 音声ファイル入力のため対象外（暗転）";
      }

      if (textReady && hasText) {
        if (btnTxt) btnTxt.disabled = locked;
        if (subTxt) subTxt.textContent = "テキスト / DaVinci用字幕 (.txt / .srt)";
      } else {
        if (btnTxt) btnTxt.disabled = true;
        if (subTxt) subTxt.textContent = "🔒 文字起こし未実行のため暗転（無効）";
      }
    }

    // プレビュー再生系ボタンの有効化（⏮ / ▶ / ⏹）
    const playA = document.getElementById("playBtnA");
    const playB = document.getElementById("playBtnB");
    const playMix = document.getElementById("playBtnMix");
    const restartA = document.getElementById("restartBtnA");
    const restartB = document.getElementById("restartBtnB");
    const restartMix = document.getElementById("restartBtnMix");
    const stopA = document.getElementById("stopBtnA");
    const stopB = document.getElementById("stopBtnB");
    const stopMix = document.getElementById("stopBtnMix");
    const fsRestart = document.getElementById("fsRestartBtn");
    const fsPlay = document.getElementById("fsPlayBtn");
    const fsStop = document.getElementById("fsStopBtn");
    [playA, playB, playMix, restartA, restartB, restartMix, stopA, stopB, stopMix, fsRestart, fsPlay, fsStop].forEach((btn) => {
      if (btn) btn.disabled = !separated;
    });

    const btnFullscreen = document.getElementById("btnVideoFullscreen");
    if (btnFullscreen) btnFullscreen.disabled = !(hasFile && hasVideo);

    const origPlay = document.getElementById("origPlayBtn");
    const origRestart = document.getElementById("origRestartBtn");
    const origStop = document.getElementById("origStopBtn");
    [origPlay, origRestart, origStop].forEach((btn) => {
      if (btn) btn.disabled = !hasFile;
    });

    // 翻訳ボタン・日本語訳コピーボタン制御
    const btnTranslate = document.getElementById("btnTranslate");
    const btnCopyTranslated = document.getElementById("btnCopyTranslated");
    if (btnTranslate) btnTranslate.disabled = locked || !hasText;
    if (btnCopyTranslated) btnCopyTranslated.disabled = !hasJaText;

    // 全体タイミング補正ボタンの有効化 & オフセットバッジ更新
    const hasTimedSegments = Array.isArray(state.baseSegments) && state.baseSegments.length > 0;
    ["btnOffsetM05", "btnOffsetM01", "btnOffsetReset", "btnOffsetP01", "btnOffsetP05"].forEach((id) => {
      const btn = document.getElementById(id);
      if (btn) btn.disabled = locked || !hasTimedSegments;
    });
    const offsetBadge = document.getElementById("offsetBadge");
    if (offsetBadge) {
      const off = Number(state.timingOffsetSec) || 0;
      const sign = off > 0 ? "+" : "";
      offsetBadge.textContent = `${sign}${off.toFixed(1)}s`;
    }

    updateVideoPanelVisibility();
  }

  function updateTempStatus(tempStatus) {
    if (!tempStatus) return;
    const box = document.getElementById("tempManageBox");
    const alertEl = document.getElementById("tempAlertText");
    const metaEl = document.getElementById("tempMetaText");
    const clearBtn = document.getElementById("btnClearTemp");

    if (alertEl) {
      alertEl.textContent = tempStatus.alert_text || "";
    }
    if (box) {
      box.classList.remove("clean", "info");
      if (!tempStatus.has_any_files && !tempStatus.has_past_files && !tempStatus.has_protected_files) {
        box.classList.add("clean");
      } else if (!tempStatus.has_past_files && (tempStatus.has_any_files || tempStatus.has_protected_files)) {
        box.classList.add("info");
      }
    }
    if (metaEl) {
      if (tempStatus.has_past_files) {
        const protectNote = tempStatus.has_protected_files
          ? "（※保存済みプロジェクト参照中は保護され、削除されません）"
          : "";
        metaEl.textContent = `※ 自動削除は行われません。格納先: ${tempStatus.temp_dir} ${protectNote}`;
      } else if (tempStatus.has_protected_files) {
        metaEl.textContent = `※ 保存済みプロジェクトが参照中のプレビューは保護されています。不要になったら「💾 プロジェクト」履歴から削除できます。格納先: ${tempStatus.temp_dir}`;
      } else if (tempStatus.has_any_files) {
        metaEl.textContent = `※ 現在の作業中プレビューは保持されています。格納先: ${tempStatus.temp_dir}`;
      } else {
        metaEl.textContent = `格納先: ${tempStatus.temp_dir}`;
      }
    }
    if (clearBtn) {
      clearBtn.disabled = !tempStatus.has_past_files;
    }
  }

  function updatePathPreview() {
    const dirEl = document.getElementById("outputDir");
    const patternEl = document.getElementById("prefixPattern");
    const targetEl = document.getElementById("wavTarget");
    const previewEl = document.getElementById("pathPreview");
    if (!dirEl || !patternEl || !targetEl || !previewEl) return;

    const dir = (dirEl.value.trim() || "outputs").replace(/[\\\/]+$/, "");
    const pattern = patternEl.value.trim() || "%date%\\%time%_%filename%";
    const wavTarget = targetEl.value || "vocal";
    const modeVal = getSelectedMode();

    const now = new Date();
    const yyyy = String(now.getFullYear());
    const mm = String(now.getMonth() + 1).padStart(2, "0");
    const dd = String(now.getDate()).padStart(2, "0");
    const hh = String(now.getHours()).padStart(2, "0");
    const mi = String(now.getMinutes()).padStart(2, "0");
    const ss = String(now.getSeconds()).padStart(2, "0");
    const dateStr = `${yyyy}-${mm}-${dd}`;
    const timeStr = `${hh}-${mi}-${ss}`;

    const suffixMap = {
      vocal: "_vocal.wav",
      mixed: "_mixed.wav",
      bgm: "_bgm.wav",
      both: "_vocal.wav (+ _bgm.wav)",
    };

    const resolved = pattern
      .replaceAll("%datetime%", `${dateStr}_${timeStr}`)
      .replaceAll("%date%", dateStr)
      .replaceAll("%time%", timeStr)
      .replaceAll("%YYYY%", yyyy)
      .replaceAll("%MM%", mm)
      .replaceAll("%DD%", dd)
      .replaceAll("%hh%", hh)
      .replaceAll("%mm%", mi)
      .replaceAll("%ss%", ss)
      .replaceAll("%filename%", sanitizeFilenamePart(state.baseName) || "sample_video")
      .replaceAll("%mode%", sanitizeFilenamePart(modeVal));

    previewEl.textContent = `出力例: ${dir}\\${resolved}${suffixMap[wavTarget] || "_vocal.wav"}`;
  }

  function insertVar(token) {
    const input = document.getElementById("prefixPattern");
    if (!input) return;
    const start = input.selectionStart ?? input.value.length;
    const end = input.selectionEnd ?? input.value.length;
    input.value = input.value.slice(0, start) + token + input.value.slice(end);
    input.focus();
    const pos = start + token.length;
    input.setSelectionRange(pos, pos);
    updatePathPreview();
    input.dispatchEvent(new Event("input", { bubbles: true }));
  }

  function showExportResult(paths) {
    const box = document.getElementById("exportResultBox");
    const pathsEl = document.getElementById("exportResultPaths");
    if (!box || !pathsEl || !Array.isArray(paths) || paths.length === 0) return;
    state.lastExportedPath = paths[0];
    pathsEl.innerHTML = paths.map((p) => `<div>・${p}</div>`).join("");
    box.classList.add("visible");
  }

  function clearExportResult() {
    const box = document.getElementById("exportResultBox");
    const pathsEl = document.getElementById("exportResultPaths");
    if (box) box.classList.remove("visible");
    if (pathsEl) pathsEl.innerHTML = "";
  }

  global.AppState = {
    state,
    showToast,
    formatDuration,
    formatDisplayTime,
    formatSrtTime,
    parseTimeToken,
    cloneSegments,
    parseTranscriptText,
    segmentsToTimestampText,
    segmentsToPlainText,
    segmentsToSrt,
    segmentsToBilingualSrt,
    applyTimingOffset,
    getSelectedMode,
    setBusy,
    renderHeaderStatus,
    refreshButtons,
    updateTempStatus,
    updatePathPreview,
    insertVar,
    showExportResult,
    clearExportResult,
  };
})(window);
