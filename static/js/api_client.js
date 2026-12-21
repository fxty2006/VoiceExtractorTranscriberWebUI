/**
 * バックエンドAPIクライアントモジュール (static/js/api_client.js)
 * FastAPI との通信（ヘルスチェック・設定永続化・アップロード・分離・文字起こし・保存・Temp管理）を統括する。
 */
(function (global) {
  let configSaveTimer = null;
  let defaultGgufSystemPrompt = "";

  const PRESET_PROMPTS = {
    laughter_emotion: "あははは、ふふふ、ははは、えー、あのー、やだもう。",
    sigh_gasp_shout: "ふぅ…、はぁ…、ぐぬぬ…、あっ…、んっ…、きゃー！、うわぁ！、息遣い、ため息、叫び。",
    action_shouts: "えい！、やぁ！、とぅ！、うんしょ！、はっ！、よっ！、うおっ！、あっ！、せーの！",
    standard: "",
  };

  async function apiJson(url, options = {}) {
    const res = await fetch(url, options);
    const contentType = res.headers.get("content-type") || "";
    const payload = contentType.includes("application/json")
      ? await res.json()
      : { detail: await res.text() };

    if (!res.ok) {
      const msg = payload?.detail || `HTTPエラー (${res.status})`;
      throw new Error(msg);
    }
    return payload;
  }

  function applyConfigToUi(cfg) {
    if (!cfg) return;
    const outputDir = document.getElementById("outputDir");
    const prefixPattern = document.getElementById("prefixPattern");
    const wavTarget = document.getElementById("wavTarget");
    const modelSelect = document.getElementById("modelSelect");
    const strengthSlider = document.getElementById("strengthSlider");
    const strengthValue = document.getElementById("strengthValue");
    const langSelect = document.getElementById("langSelect");
    const timestampCheck = document.getElementById("timestampCheck");
    const disableVadCheck = document.getElementById("disableVadCheck");
    const promptPresetSelect = document.getElementById("promptPresetSelect");
    const customPromptInput = document.getElementById("customPromptInput");
    const whisperModelSelect = document.getElementById("whisperModelSelect");
    const asrAuxModelSelect = document.getElementById("asrAuxModelSelect");
    const asrAuxMinGapInput = document.getElementById("asrAuxMinGapInput");
    const asrAuxTagCheck = document.getElementById("asrAuxTagCheck");
    const translatorModelSelect = document.getElementById("translatorModelSelect");
    const vramModeSelect = document.getElementById("vramModeSelect");
    const autoTranslateCheck = document.getElementById("autoTranslateCheck");
    const ggufSystemPromptInput = document.getElementById("ggufSystemPromptInput");
    const ggufTemperatureInput = document.getElementById("ggufTemperatureInput");
    const ggufRepeatPenaltyInput = document.getElementById("ggufRepeatPenaltyInput");
    const ggufMaxTokensInput = document.getElementById("ggufMaxTokensInput");
    const subtitlePreviewSelect = document.getElementById("subtitlePreviewSelect");
    const exportBilingualCheck = document.getElementById("exportBilingualCheck");
    const sliderVolA = document.getElementById("sliderVolA");
    const valA = document.getElementById("volA");
    const sliderVolB = document.getElementById("sliderVolB");
    const valB = document.getElementById("volB");

    if (outputDir && cfg.output_dir) outputDir.value = cfg.output_dir;
    if (prefixPattern && cfg.filename_pattern) prefixPattern.value = cfg.filename_pattern;
    if (wavTarget && cfg.wav_target) wavTarget.value = cfg.wav_target;
    if (modelSelect && cfg.model_name) modelSelect.value = cfg.model_name;
    if (strengthSlider && cfg.strength !== undefined) {
      strengthSlider.value = String(cfg.strength);
      if (strengthValue) strengthValue.textContent = `${cfg.strength}%`;
    }
    if (sliderVolA && cfg.slider_vol_a !== undefined) {
      sliderVolA.value = String(cfg.slider_vol_a);
      if (valA) valA.textContent = `${cfg.slider_vol_a}%`;
    }
    if (sliderVolB && cfg.slider_vol_b !== undefined) {
      sliderVolB.value = String(cfg.slider_vol_b);
      if (valB) valB.textContent = `${cfg.slider_vol_b}%`;
    }
    if (langSelect && cfg.language) langSelect.value = cfg.language;
    if (timestampCheck && cfg.use_timestamps !== undefined) {
      timestampCheck.checked = Boolean(cfg.use_timestamps);
    }
    if (disableVadCheck && cfg.disable_vad !== undefined) {
      disableVadCheck.checked = Boolean(cfg.disable_vad);
    }
    if (promptPresetSelect && cfg.prompt_preset) {
      promptPresetSelect.value = cfg.prompt_preset;
    }
    if (customPromptInput && cfg.custom_prompt !== undefined) {
      customPromptInput.value = cfg.custom_prompt;
    }
    if (whisperModelSelect && cfg.whisper_model_id) {
      whisperModelSelect.value = cfg.whisper_model_id;
    }
    if (asrAuxModelSelect && cfg.asr_aux_model_id) {
      asrAuxModelSelect.value = cfg.asr_aux_model_id;
      if (global.ModelManager && global.ModelManager.syncAsrAuxOptionState) {
        global.ModelManager.syncAsrAuxOptionState();
      }
    }
    if (asrAuxMinGapInput && cfg.asr_aux_min_gap_sec !== undefined) {
      asrAuxMinGapInput.value = String(cfg.asr_aux_min_gap_sec);
    }
    if (asrAuxTagCheck && cfg.asr_aux_tag_prefix !== undefined) {
      asrAuxTagCheck.checked = Boolean(cfg.asr_aux_tag_prefix);
    }
    if (translatorModelSelect && cfg.translator_model_id) {
      translatorModelSelect.value = cfg.translator_model_id;
    }
    if (vramModeSelect && cfg.vram_mode) {
      vramModeSelect.value = cfg.vram_mode;
    }
    if (autoTranslateCheck && cfg.auto_translate !== undefined) {
      autoTranslateCheck.checked = Boolean(cfg.auto_translate);
      updateAutoTranslateHighlight();
    }
    if (ggufSystemPromptInput && cfg.gguf_system_prompt !== undefined) {
      ggufSystemPromptInput.value = String(cfg.gguf_system_prompt ?? "");
    }
    if (ggufTemperatureInput && cfg.gguf_temperature !== undefined) {
      ggufTemperatureInput.value = String(cfg.gguf_temperature);
    }
    if (ggufRepeatPenaltyInput && cfg.gguf_repeat_penalty !== undefined) {
      ggufRepeatPenaltyInput.value = String(cfg.gguf_repeat_penalty);
    }
    if (ggufMaxTokensInput && cfg.gguf_max_tokens !== undefined) {
      ggufMaxTokensInput.value = String(cfg.gguf_max_tokens);
    }
    if (subtitlePreviewSelect && cfg.subtitle_preview_mode) {
      subtitlePreviewSelect.value = cfg.subtitle_preview_mode;
      global.AppState.state.subtitlePreviewMode = cfg.subtitle_preview_mode;
    }
    if (exportBilingualCheck && cfg.export_bilingual_srt !== undefined) {
      exportBilingualCheck.checked = Boolean(cfg.export_bilingual_srt);
    }
    if (cfg.process_mode) {
      const radio = document.querySelector(`input[name="processMode"][value="${cfg.process_mode}"]`);
      if (radio) radio.checked = true;
    }
    if (global.AudioVideoSync && global.AudioVideoSync.setMuteStates) {
      global.AudioVideoSync.setMuteStates(Boolean(cfg.mute_a), Boolean(cfg.mute_b));
    }
    global.AppState.updatePathPreview();
  }

  function collectConfigValues() {
    const outputDir = document.getElementById("outputDir");
    const prefixPattern = document.getElementById("prefixPattern");
    const wavTarget = document.getElementById("wavTarget");
    const modelSelect = document.getElementById("modelSelect");
    const strengthSlider = document.getElementById("strengthSlider");
    const langSelect = document.getElementById("langSelect");
    const timestampCheck = document.getElementById("timestampCheck");
    const disableVadCheck = document.getElementById("disableVadCheck");
    const promptPresetSelect = document.getElementById("promptPresetSelect");
    const customPromptInput = document.getElementById("customPromptInput");
    const whisperModelSelect = document.getElementById("whisperModelSelect");
    const asrAuxModelSelect = document.getElementById("asrAuxModelSelect");
    const asrAuxMinGapInput = document.getElementById("asrAuxMinGapInput");
    const asrAuxTagCheck = document.getElementById("asrAuxTagCheck");
    const translatorModelSelect = document.getElementById("translatorModelSelect");
    const vramModeSelect = document.getElementById("vramModeSelect");
    const autoTranslateCheck = document.getElementById("autoTranslateCheck");
    const ggufSystemPromptInput = document.getElementById("ggufSystemPromptInput");
    const ggufTemperatureInput = document.getElementById("ggufTemperatureInput");
    const ggufRepeatPenaltyInput = document.getElementById("ggufRepeatPenaltyInput");
    const ggufMaxTokensInput = document.getElementById("ggufMaxTokensInput");
    const subtitlePreviewSelect = document.getElementById("subtitlePreviewSelect");
    const exportBilingualCheck = document.getElementById("exportBilingualCheck");
    const sliderVolA = document.getElementById("sliderVolA");
    const sliderVolB = document.getElementById("sliderVolB");
    const mixer =
      global.AudioVideoSync && global.AudioVideoSync.getExportParams
        ? global.AudioVideoSync.getExportParams()
        : {};

    const rawTemp = ggufTemperatureInput ? Number(ggufTemperatureInput.value) : 0.1;
    const rawRep = ggufRepeatPenaltyInput ? Number(ggufRepeatPenaltyInput.value) : 1.15;
    const rawMax = ggufMaxTokensInput ? Number(ggufMaxTokensInput.value) : 256;
    const ggufTemp = Number.isFinite(rawTemp) ? Math.max(0, Math.min(1.5, rawTemp)) : 0.1;
    const ggufRep = Number.isFinite(rawRep) ? Math.max(1, Math.min(2, rawRep)) : 1.15;
    const ggufMax = Number.isFinite(rawMax) ? Math.max(32, Math.min(1024, Math.round(rawMax))) : 256;

    const rawGap = asrAuxMinGapInput ? Number(asrAuxMinGapInput.value) : 0.4;
    const asrAuxMinGap = Number.isFinite(rawGap) ? Math.max(0.15, Math.min(5.0, rawGap)) : 0.4;

    const presetVal = promptPresetSelect ? promptPresetSelect.value : "standard";
    return {
      output_dir: outputDir ? outputDir.value.trim() : "outputs",
      filename_pattern: prefixPattern ? prefixPattern.value.trim() : "%date%\\%time%_%filename%",
      process_mode: global.AppState.getSelectedMode(),
      model_name: modelSelect ? modelSelect.value : "uvr_mdx_net_inst_hq_5",
      strength: strengthSlider ? Number(strengthSlider.value) : 85,
      wav_target: wavTarget ? wavTarget.value : "vocal",
      slider_vol_a: sliderVolA ? Number(sliderVolA.value) : 100,
      slider_vol_b: sliderVolB ? Number(sliderVolB.value) : 100,
      mute_a: Boolean(mixer.mute_a),
      mute_b: Boolean(mixer.mute_b),
      language: langSelect ? langSelect.value : "ja",
      use_timestamps: timestampCheck ? Boolean(timestampCheck.checked) : true,
      disable_vad: disableVadCheck ? Boolean(disableVadCheck.checked) : false,
      include_laughs: presetVal !== "standard",
      prompt_preset: presetVal,
      custom_prompt: customPromptInput ? customPromptInput.value.trim() : "",
      whisper_model_id: whisperModelSelect ? whisperModelSelect.value : "large-v3-turbo",
      asr_aux_model_id: asrAuxModelSelect ? asrAuxModelSelect.value : "off",
      asr_aux_min_gap_sec: asrAuxMinGap,
      asr_aux_tag_prefix: asrAuxTagCheck ? Boolean(asrAuxTagCheck.checked) : true,
      translator_model_id: translatorModelSelect ? translatorModelSelect.value : "nllb-200-600m",
      vram_mode: vramModeSelect ? vramModeSelect.value : "auto",
      auto_translate: autoTranslateCheck ? Boolean(autoTranslateCheck.checked) : false,
      gguf_system_prompt: ggufSystemPromptInput ? ggufSystemPromptInput.value.trim() : "",
      gguf_temperature: ggufTemp,
      gguf_repeat_penalty: ggufRep,
      gguf_max_tokens: ggufMax,
      subtitle_preview_mode: subtitlePreviewSelect ? subtitlePreviewSelect.value : "off",
      export_bilingual_srt: exportBilingualCheck ? Boolean(exportBilingualCheck.checked) : false,
    };
  }

  function scheduleConfigSave() {
    clearTimeout(configSaveTimer);
    configSaveTimer = setTimeout(async () => {
      try {
        await apiJson("/api/config", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ values: collectConfigValues() }),
        });
      } catch (_) {
        // ignore background config save error
      }
    }, 500);
  }

  async function initHealth() {
    try {
      const health = await apiJson("/api/health");
      global.AppState.state.gpuLabel = health.cuda_available
        ? `CUDA (${health.gpu_name})`
        : "CPU Mode";
      global.AppState.state.ffmpegOk = Boolean(health.ffmpeg_available);
      if (typeof health.default_gguf_system_prompt === "string") {
        defaultGgufSystemPrompt = health.default_gguf_system_prompt;
        const ggufPromptEl = document.getElementById("ggufSystemPromptInput");
        if (ggufPromptEl && defaultGgufSystemPrompt) {
          ggufPromptEl.placeholder = `空欄時は標準プロンプトを自動適用:\n${defaultGgufSystemPrompt}`;
        }
      }
      applyConfigToUi(health.config);
      global.AppState.updateTempStatus(health.temp_status);
      global.AppState.renderHeaderStatus();
      global.AppState.refreshButtons();
      if (global.ModelManager && global.ModelManager.refreshModels) {
        await global.ModelManager.refreshModels(
          false,
          health.config?.whisper_model_id || null,
          health.config?.translator_model_id || null,
          health.config?.asr_aux_model_id || "off"
        );
      }
    } catch (err) {
      global.AppState.state.gpuLabel = "接続エラー";
      global.AppState.renderHeaderStatus();
      global.AppState.showToast(`サーバー初期化エラー: ${err.message}`, true);
    }
  }

  async function uploadFile(file) {
    if (!file) return;
    const dropzone = document.getElementById("dropzone");
    if (dropzone) dropzone.classList.add("uploading");

    global.AudioVideoSync.stopOriginalPlayer();
    global.AudioVideoSync.stopSyncedPlay(true);
    global.AppState.clearExportResult();
    global.AppState.setBusy(true, `ファイルを解析中 (${file.name})...`);

    const formData = new FormData();
    formData.append("file", file);

    try {
      const res = await apiJson("/api/upload", {
        method: "POST",
        body: formData,
      });

      const st = global.AppState.state;
      st.sessionId = res.session_id;
      st.currentProjectId = null;
      st.currentProjectName = "";
      st.originalFilename = res.original_filename;
      st.baseName = res.original_filename.replace(/\.[^/.]+$/, "");
      st.hasVideo = Boolean(res.has_video);
      st.duration = Number(res.duration) || 0;
      st.separated = false;
      st.transcribed = false;
      st.plainText = "";
      st.timestampText = "";
      st.srtText = "";
      st.transcriptEdited = false;
      st.segments = [];
      st.baseSegments = [];
      st.translatedSegments = [];
      st.plainJaText = "";
      st.timestampJaText = "";
      st.srtJaText = "";
      st.srtBilingualText = "";
      st.lastDetectedLang = "";
      st.timingOffsetSec = 0;
      const transArea = document.getElementById("translatedArea");
      if (transArea) transArea.value = "";
      if (global.AudioVideoSync && global.AudioVideoSync.refreshSubtitle) {
        global.AudioVideoSync.refreshSubtitle();
      }

      const area = document.getElementById("transcriptArea");
      if (area) area.value = "";

      const nameEl = document.getElementById("selectedFileName");
      const metaEl = document.getElementById("selectedFileMeta");
      if (nameEl) nameEl.textContent = res.original_filename;
      if (metaEl) {
        const durStr = global.AppState.formatDuration(res.duration);
        const videoTxt = res.has_video ? `映像 ${res.video_codec || "video"}` : "映像なし";
        metaEl.textContent = `長さ ${durStr} / ${res.file_size_mb} MB / 音声 ${res.audio_sr || "-"}Hz / ${videoTxt}`;
      }

      global.AudioVideoSync.loadOriginalMedia(
        res.original_audio_url,
        res.video_preview_url,
        res.duration
      );
      global.AppState.updatePathPreview();
      global.AppState.updateTempStatus(res.temp_status);
      global.AppState.showToast(`読み込み完了: ${res.original_filename}（「音声分離・ノイズ除去を実行」を押してください）`);
    } catch (err) {
      global.AppState.showToast(`ファイル読み込み失敗: ${err.message}`, true);
    } finally {
      if (dropzone) dropzone.classList.remove("uploading");
      global.AppState.setBusy(false);
    }
  }

  function formatElapsed(sec) {
    const s = Math.floor(sec || 0);
    const m = Math.floor(s / 60);
    const r = s % 60;
    return `経過時間: ${String(m).padStart(2, "0")}:${String(r).padStart(2, "0")}`;
  }

  function openProgressModal(title, icon = "⚡") {
    const overlay = document.getElementById("progressModalOverlay");
    const titleEl = document.getElementById("progressModalTitle");
    const iconEl = document.getElementById("progressModalIcon");
    const fillEl = document.getElementById("progressBarFill");
    const stageEl = document.getElementById("progressStageText");
    const pctEl = document.getElementById("progressPercentText");
    const elapsedEl = document.getElementById("progressElapsedText");

    if (titleEl) titleEl.textContent = title;
    if (iconEl) iconEl.textContent = icon;
    if (fillEl) fillEl.style.width = "0%";
    if (stageEl) stageEl.textContent = "準備中...";
    if (pctEl) pctEl.textContent = "0%";
    if (elapsedEl) elapsedEl.textContent = "経過時間: 00:00";

    if (overlay) {
      overlay.style.display = "flex";
      void overlay.offsetWidth;
      overlay.classList.add("active");
    }
  }

  function updateProgressModal(percent, stage, elapsedSec) {
    const fillEl = document.getElementById("progressBarFill");
    const stageEl = document.getElementById("progressStageText");
    const pctEl = document.getElementById("progressPercentText");
    const elapsedEl = document.getElementById("progressElapsedText");

    const pct = Math.max(0, Math.min(100, Math.round(percent || 0)));
    if (fillEl) fillEl.style.width = `${pct}%`;
    if (stageEl && stage) stageEl.textContent = stage;
    if (pctEl) pctEl.textContent = `${pct}%`;
    if (elapsedEl) elapsedEl.textContent = formatElapsed(elapsedSec);
  }

  function closeProgressModal() {
    const overlay = document.getElementById("progressModalOverlay");
    if (overlay) {
      overlay.classList.remove("active");
      setTimeout(() => {
        if (!overlay.classList.contains("active")) {
          overlay.style.display = "none";
        }
      }, 250);
    }
  }

  async function pollJob(jobId, title, icon = "⚡") {
    openProgressModal(title, icon);
    try {
      while (true) {
        const res = await apiJson(`/api/job/${jobId}`);
        updateProgressModal(res.percent, res.stage, res.elapsed_sec);

        if (res.status === "completed") {
          updateProgressModal(100, "完了", res.elapsed_sec);
          await new Promise((r) => setTimeout(r, 300));
          return res.result;
        }
        if (res.status === "failed") {
          throw new Error(res.error || "処理に失敗しました");
        }
        await new Promise((r) => setTimeout(r, 300));
      }
    } finally {
      closeProgressModal();
    }
  }

  async function runSeparate() {
    const st = global.AppState.state;
    if (!st.sessionId) {
      global.AppState.showToast("先に動画または音声ファイルを選択してください。", true);
      return;
    }

    const mode = global.AppState.getSelectedMode();
    const modelEl = document.getElementById("modelSelect");
    const strengthEl = document.getElementById("strengthSlider");

    global.AudioVideoSync.stopOriginalPlayer();
    global.AudioVideoSync.stopSyncedPlay(true);
    global.AppState.setBusy(true, "AI音声分離・ノイズ除去を実行中...");

    try {
      const startRes = await apiJson("/api/separate/start", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: st.sessionId,
          mode,
          model_name: modelEl ? modelEl.value : "uvr_mdx_net_inst_hq_5",
          strength: strengthEl ? Number(strengthEl.value) : 85,
        }),
      });

      const res = await pollJob(startRes.job_id, "🎙️ 音声分離・ノイズ除去を実行中...", "🎙️");

      st.separated = true;
      global.AudioVideoSync.loadSeparatedTracks(
        res.track_a_url,
        res.track_b_url,
        res.peaks_a,
        res.peaks_b,
        res.duration
      );
      global.AppState.updateTempStatus(res.temp_status);
      global.AppState.showToast(`音声分離が完了しました（推論: ${res.device_used}）`);
    } catch (err) {
      global.AppState.showToast(`音声分離エラー: ${err.message}`, true);
    } finally {
      global.AppState.setBusy(false);
    }
  }

  async function runTranscribe() {
    const st = global.AppState.state;
    if (!st.sessionId || !st.separated) {
      global.AppState.showToast("先に音声分離を実行してください。", true);
      return;
    }

    const langEl = document.getElementById("langSelect");
    const tsEl = document.getElementById("timestampCheck");
    const disableVadEl = document.getElementById("disableVadCheck");
    const presetEl = document.getElementById("promptPresetSelect");
    const customPromptEl = document.getElementById("customPromptInput");
    const whisperModelEl = document.getElementById("whisperModelSelect");
    const vramModeEl = document.getElementById("vramModeSelect");
    const autoTransEl = document.getElementById("autoTranslateCheck");
    const area = document.getElementById("transcriptArea");

    const selectedModelEntry =
      global.ModelManager && global.ModelManager.getSelectedWhisperModelEntry
        ? global.ModelManager.getSelectedWhisperModelEntry()
        : null;
    if (selectedModelEntry && selectedModelEntry.status !== "installed") {
      global.AppState.showToast(
        `選択モデル「${selectedModelEntry.name}」は未取得または非対応です。自動ダウンロードは無効のため、「📖 ガイド・🔎 検索」から取得または手動配置してください。`,
        true
      );
      return;
    }

    const selectedAuxEntry =
      global.ModelManager && global.ModelManager.getSelectedAsrAuxModelEntry
        ? global.ModelManager.getSelectedAsrAuxModelEntry()
        : null;
    if (selectedAuxEntry && selectedAuxEntry.status !== "installed") {
      global.AppState.showToast(
        `選択中の非言語音補完モデル「${selectedAuxEntry.name}」は未取得または非対応です。自動ダウンロードは無効のため、「📖 ガイド・🔎 検索」から取得するか「OFF」を選んでください。`,
        true
      );
      return;
    }

    let shouldAutoTranslate = false;
    global.AppState.setBusy(true, "トラックAから文字起こしを実行中...");
    try {
      const cfg = collectConfigValues();
      const presetVal = presetEl ? presetEl.value : "standard";
      const startRes = await apiJson("/api/transcribe/start", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: st.sessionId,
          language: langEl ? langEl.value : "ja",
          use_timestamps: tsEl ? Boolean(tsEl.checked) : true,
          disable_vad: disableVadEl ? Boolean(disableVadEl.checked) : false,
          include_laughs: presetVal !== "standard",
          prompt_preset: presetVal,
          custom_prompt: customPromptEl ? customPromptEl.value.trim() : "",
          whisper_model_id: whisperModelEl ? whisperModelEl.value : "large-v3-turbo",
          asr_aux_model_id: cfg.asr_aux_model_id,
          asr_aux_min_gap_sec: cfg.asr_aux_min_gap_sec,
          asr_aux_tag_prefix: cfg.asr_aux_tag_prefix,
          vram_mode: vramModeEl ? vramModeEl.value : "auto",
        }),
      });

      const res = await pollJob(startRes.job_id, "📝 文字起こし推論を実行中...", "📝");

      st.transcribed = true;
      st.plainText = res.plain_text || "";
      st.timestampText = res.timestamp_text || "";
      st.srtText = res.srt_text || "";
      st.lastDetectedLang = res.language || "";
      st.transcriptEdited = false;
      const rawSegs =
        Array.isArray(res.segments) && res.segments.length > 0
          ? global.AppState.cloneSegments(res.segments)
          : global.AppState.parseTranscriptText(res.timestamp_text || "");
      st.baseSegments = global.AppState.cloneSegments(rawSegs);
      st.segments = global.AppState.cloneSegments(rawSegs);
      st.timingOffsetSec = 0;

      if (area) {
        area.value = res.text || "";
      }
      if (global.AudioVideoSync && global.AudioVideoSync.refreshSubtitle) {
        global.AudioVideoSync.refreshSubtitle();
      }
      const auxNote =
        Number(res.aux_added_count || 0) > 0
          ? ` / 非言語音補完: +${res.aux_added_count}件`
          : "";
      global.AppState.showToast(`文字起こし完了（${res.engine} / 言語: ${res.language}${auxNote}）`);
      shouldAutoTranslate = Boolean(autoTransEl && autoTransEl.checked && (area?.value || "").trim());
    } catch (err) {
      global.AppState.showToast(`文字起こしエラー: ${err.message}`, true);
    } finally {
      global.AppState.setBusy(false);
    }

    if (shouldAutoTranslate) {
      await runTranslate();
    }
  }

  function updateAutoTranslateHighlight() {
    const chk = document.getElementById("autoTranslateCheck");
    const box = document.getElementById("autoTranslateBox");
    const label = document.getElementById("autoTranslateLabel");
    if (!chk || !box || !label) return;
    const on = Boolean(chk.checked);
    box.classList.toggle("is-active", on);
    label.textContent = on
      ? "⚠ 文字起こし完了後、自動で日本語訳を実行します"
      : "文字起こし完了後に続けて自動で日本語訳まで実行（通常は OFF 推奨）";
  }

  function collectSegmentsForTranslation() {
    const st = global.AppState.state;
    const area = document.getElementById("transcriptArea");
    const raw = area ? area.value : "";
    if (!raw.trim()) return [];
    const parsed = global.AppState.parseTranscriptText(raw);
    if (parsed.length > 0) {
      return parsed;
    }
    const lines = raw
      .split(/\r?\n/)
      .map((x) => x.trim())
      .filter(Boolean);
    return lines.map((line, i) => {
      const ref = Array.isArray(st.segments) && st.segments[i] ? st.segments[i] : null;
      return {
        start: ref ? ref.start : 0,
        end: ref ? ref.end : 0,
        text: line,
      };
    });
  }

  async function runTranslate() {
    const st = global.AppState.state;
    const segs = collectSegmentsForTranslation();
    if (segs.length === 0) {
      global.AppState.showToast("先に文字起こしを行うか、原文テキスト欄へ文章を入力してください。", true);
      return;
    }

    const transModelEntry =
      global.ModelManager && global.ModelManager.getSelectedTranslatorModelEntry
        ? global.ModelManager.getSelectedTranslatorModelEntry()
        : null;
    if (transModelEntry && transModelEntry.status !== "installed") {
      global.AppState.showToast(
        `選択中の翻訳モデル「${transModelEntry.name}」は未取得または非対応です。自動ダウンロードは無効のため、「📖 ガイド・🔎 検索」から取得または手動配置してください。`,
        true
      );
      return;
    }

    const langEl = document.getElementById("langSelect");
    const tsEl = document.getElementById("timestampCheck");
    const transModelEl = document.getElementById("translatorModelSelect");
    const vramModeEl = document.getElementById("vramModeSelect");
    const transArea = document.getElementById("translatedArea");

    const selectedLang = langEl ? langEl.value : "ja";
    const srcLang = selectedLang === "auto" ? (st.lastDetectedLang || "en") : selectedLang;

    global.AppState.setBusy(true, "日本語翻訳を実行中...");
    try {
      const cfg = collectConfigValues();
      const startRes = await apiJson("/api/translate/start", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          session_id: st.sessionId,
          segments: segs,
          source_lang: srcLang,
          translator_model_id: transModelEl ? transModelEl.value : "nllb-200-600m",
          vram_mode: vramModeEl ? vramModeEl.value : "auto",
          use_timestamps: tsEl ? Boolean(tsEl.checked) : true,
          gguf_system_prompt: cfg.gguf_system_prompt,
          gguf_temperature: cfg.gguf_temperature,
          gguf_repeat_penalty: cfg.gguf_repeat_penalty,
          gguf_max_tokens: cfg.gguf_max_tokens,
        }),
      });

      const res = await pollJob(startRes.job_id, "🌐 日本語翻訳を実行中...", "🌐");

      st.translatedSegments = global.AppState.cloneSegments(res.translated_segments || []);
      st.plainJaText = res.plain_text_ja || "";
      st.timestampJaText = res.timestamp_text_ja || "";
      st.srtJaText = res.srt_text_ja || "";
      st.srtBilingualText = res.srt_text_bilingual || "";

      if (transArea) {
        transArea.value = res.text_ja || "";
      }
      if (global.AudioVideoSync && global.AudioVideoSync.refreshSubtitle) {
        global.AudioVideoSync.refreshSubtitle();
      }
      global.AppState.showToast(`日本語翻訳完了（${res.engine} / ${res.device_used} / ${res.model_id}）`);
    } catch (err) {
      global.AppState.showToast(`翻訳エラー: ${err.message}`, true);
    } finally {
      global.AppState.setBusy(false);
    }
  }

  function buildExportPayload() {
    const st = global.AppState.state;
    const outputDir = document.getElementById("outputDir");
    const prefixPattern = document.getElementById("prefixPattern");
    const wavTarget = document.getElementById("wavTarget");
    const mixer = global.AudioVideoSync.getExportParams();

    return {
      session_id: st.sessionId,
      output_dir: outputDir ? outputDir.value.trim() : "outputs",
      filename_pattern: prefixPattern ? prefixPattern.value.trim() : "%date%\\%time%_%filename%",
      wav_target: wavTarget ? wavTarget.value : "vocal",
      vol_a_pct: mixer.vol_a_pct,
      vol_b_pct: mixer.vol_b_pct,
      mute_a: mixer.mute_a,
      mute_b: mixer.mute_b,
      solo_a: mixer.solo_a,
      solo_b: mixer.solo_b,
    };
  }

  async function runExport(endpoint, label, overrideWavTarget = null) {
    const st = global.AppState.state;
    if (!st.sessionId || !st.separated) return;

    global.AppState.setBusy(true, `${label} を書き出し中...`);
    try {
      let payload;
      if (endpoint === "/api/export/transcript") {
        const outputDir = document.getElementById("outputDir");
        const prefixPattern = document.getElementById("prefixPattern");
        const area = document.getElementById("transcriptArea");
        const transArea = document.getElementById("translatedArea");
        const biChk = document.getElementById("exportBilingualCheck");
        const jaText = transArea ? transArea.value : "";
        const wantBi = Boolean(biChk && biChk.checked && jaText.trim());
        payload = {
          session_id: st.sessionId,
          output_dir: outputDir ? outputDir.value.trim() : "outputs",
          filename_pattern: prefixPattern ? prefixPattern.value.trim() : "%date%\\%time%_%filename%",
          text_content: area ? area.value : "",
          srt_content: st.srtText || "",
          text_ja_content: jaText,
          srt_ja_content: jaText.trim() ? (st.srtJaText || "") : "",
          srt_bilingual_content: wantBi
            ? (st.srtBilingualText || global.AppState.segmentsToBilingualSrt(st.segments, st.translatedSegments))
            : "",
        };
      } else {
        payload = buildExportPayload();
        if (overrideWavTarget) {
          payload.wav_target = overrideWavTarget;
        }
      }

      const res = await apiJson(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      const paths = res.saved_paths || [];
      global.AppState.showExportResult(paths);
      global.AppState.showToast(`${label} を保存しました（${paths.length}件）`);
    } catch (err) {
      global.AppState.showToast(`${label} エラー: ${err.message}`, true);
    } finally {
      global.AppState.setBusy(false);
    }
  }

  async function runExportAll() {
    const st = global.AppState.state;
    if (!st.sessionId || !st.separated) return;

    const outputDir = document.getElementById("outputDir");
    const prefixPattern = document.getElementById("prefixPattern");
    const area = document.getElementById("transcriptArea");
    const mixer = global.AudioVideoSync.getExportParams();

    global.AppState.setBusy(true, "全ファイルを一括書き出し中...");
    try {
      const transArea = document.getElementById("translatedArea");
      const biChk = document.getElementById("exportBilingualCheck");
      const jaText = transArea ? transArea.value : "";
      const wantBi = Boolean(biChk && biChk.checked && jaText.trim());
      const payload = {
        session_id: st.sessionId,
        output_dir: outputDir ? outputDir.value.trim() : "outputs",
        filename_pattern: prefixPattern ? prefixPattern.value.trim() : "%date%\\%time%_%filename%",
        vol_a_pct: mixer.vol_a_pct,
        vol_b_pct: mixer.vol_b_pct,
        mute_a: mixer.mute_a,
        mute_b: mixer.mute_b,
        solo_a: mixer.solo_a,
        solo_b: mixer.solo_b,
        text_content: (st.transcribed && area) ? area.value : "",
        srt_content: st.transcribed ? (st.srtText || "") : "",
        text_ja_content: jaText,
        srt_ja_content: jaText.trim() ? (st.srtJaText || "") : "",
        srt_bilingual_content: wantBi
          ? (st.srtBilingualText || global.AppState.segmentsToBilingualSrt(st.segments, st.translatedSegments))
          : "",
      };

      const res = await apiJson("/api/export/all", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });

      const paths = res.saved_paths || [];
      global.AppState.showExportResult(paths);
      global.AppState.showToast(`全ファイルを一括保存しました（計 ${paths.length} 件）`);
    } catch (err) {
      global.AppState.showToast(`一括保存エラー: ${err.message}`, true);
    } finally {
      global.AppState.setBusy(false);
    }
  }

  async function openOutputDir(targetPath = null) {
    const input = document.getElementById("outputDir");
    const outDir = input ? input.value.trim() : "outputs";
    try {
      const res = await apiJson("/api/export/open", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          output_dir: outDir,
          target_path: targetPath || global.AppState.state.lastExportedPath || null,
        }),
      });
      if (res.opened) {
        global.AppState.showToast(`保存先フォルダを開きました: ${res.path}`);
      }
    } catch (err) {
      global.AppState.showToast(`フォルダ表示エラー: ${err.message}`, true);
    }
  }

  async function clearTemp() {
    const st = global.AppState.state;
    const qs = st.sessionId ? `?session_id=${encodeURIComponent(st.sessionId)}` : "";
    try {
      const res = await apiJson(`/api/temp/clear${qs}`, { method: "POST" });
      global.AppState.updateTempStatus(res);
      global.AppState.showToast(`過去のTempファイルを ${res.deleted_count} 件削除しました。`);
    } catch (err) {
      global.AppState.showToast(`Temp削除エラー: ${err.message}`, true);
    }
  }

  async function openTempFolder() {
    try {
      const res = await apiJson("/api/temp/open", { method: "POST" });
      if (!res.opened) {
        global.AppState.showToast("フォルダを開けませんでした。", true);
      }
    } catch (err) {
      global.AppState.showToast(`フォルダ表示エラー: ${err.message}`, true);
    }
  }

  async function browseOutputDir() {
    const input = document.getElementById("outputDir");
    const cur = input ? input.value.trim() : "";
    try {
      const res = await apiJson("/api/config/select-dir", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ current_dir: cur }),
      });
      if (res.selected_dir && input) {
        input.value = res.selected_dir;
        global.AppState.updatePathPreview();
        scheduleConfigSave();
      }
    } catch (err) {
      global.AppState.showToast(`フォルダ選択エラー: ${err.message}`, true);
    }
  }

  function bindUiEvents() {
    const dropzone = document.getElementById("dropzone");
    const fileInput = document.getElementById("fileInput");

    if (dropzone && fileInput) {
      dropzone.addEventListener("click", () => fileInput.click());
      dropzone.addEventListener("dragover", (e) => {
        e.preventDefault();
        dropzone.classList.add("dragover");
      });
      dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
      dropzone.addEventListener("drop", (e) => {
        e.preventDefault();
        dropzone.classList.remove("dragover");
        if (e.dataTransfer.files.length > 0) {
          uploadFile(e.dataTransfer.files[0]);
        }
      });
      fileInput.addEventListener("change", (e) => {
        if (e.target.files.length > 0) {
          uploadFile(e.target.files[0]);
          fileInput.value = "";
        }
      });
    }

    const strengthSlider = document.getElementById("strengthSlider");
    const strengthValue = document.getElementById("strengthValue");
    if (strengthSlider) {
      strengthSlider.addEventListener("input", () => {
        if (strengthValue) strengthValue.textContent = `${strengthSlider.value}%`;
        scheduleConfigSave();
      });
    }

    document.querySelectorAll('input[name="processMode"]').forEach((r) => {
      r.addEventListener("change", () => {
        global.AppState.updatePathPreview();
        scheduleConfigSave();
      });
    });

    ["modelSelect", "wavTarget", "langSelect"].forEach((id) => {
      const el = document.getElementById(id);
      if (el) {
        el.addEventListener("change", () => {
          global.AppState.updatePathPreview();
          scheduleConfigSave();
        });
      }
    });

    ["outputDir", "prefixPattern"].forEach((id) => {
      const el = document.getElementById(id);
      if (el) {
        el.addEventListener("input", () => {
          global.AppState.updatePathPreview();
          scheduleConfigSave();
        });
      }
    });

    const timestampCheck = document.getElementById("timestampCheck");
    const disableVadCheck = document.getElementById("disableVadCheck");
    const promptPresetSelect = document.getElementById("promptPresetSelect");
    const customPromptBox = document.getElementById("customPromptBox");
    const customPromptInput = document.getElementById("customPromptInput");
    const transcriptArea = document.getElementById("transcriptArea");

    if (timestampCheck) {
      timestampCheck.addEventListener("change", () => {
        const st = global.AppState.state;
        if (st.transcribed && !st.transcriptEdited && transcriptArea) {
          transcriptArea.value = timestampCheck.checked ? st.timestampText : st.plainText;
        }
        if (global.AudioVideoSync && global.AudioVideoSync.refreshSubtitle) {
          global.AudioVideoSync.refreshSubtitle();
        }
        scheduleConfigSave();
      });
    }

    if (disableVadCheck) {
      disableVadCheck.addEventListener("change", () => {
        scheduleConfigSave();
      });
    }

    if (promptPresetSelect) {
      promptPresetSelect.addEventListener("change", () => {
        const val = promptPresetSelect.value;
        if (PRESET_PROMPTS[val] !== undefined && customPromptInput) {
          customPromptInput.value = PRESET_PROMPTS[val];
        }
        if (disableVadCheck) {
          if (val === "action_shouts") {
            disableVadCheck.checked = true;
          } else if (val === "standard") {
            disableVadCheck.checked = false;
          }
        }
        scheduleConfigSave();
      });
    }

    if (customPromptInput) {
      customPromptInput.addEventListener("input", () => {
        if (promptPresetSelect) {
          promptPresetSelect.value = "custom";
        }
        scheduleConfigSave();
      });
    }

    if (global.AudioVideoSync && global.AudioVideoSync.setOnMixerChange) {
      global.AudioVideoSync.setOnMixerChange(() => {
        scheduleConfigSave();
      });
    }

    const btnResetDefaults = document.getElementById("btnResetDefaults");
    if (btnResetDefaults) {
      btnResetDefaults.addEventListener("click", async () => {
        const ok = window.confirm("すべての設定（保存先、命名規則、音量バランス、プロンプト等）を出荷時の推奨初期状態に戻しますか？");
        if (!ok) return;
        try {
          const res = await apiJson("/api/config/reset", { method: "POST" });
          if (res && res.saved) {
            applyConfigToUi(res.saved);
            global.AppState.showToast("全設定を出荷時初期値にリセットしました");
          }
        } catch (err) {
          global.AppState.showToast(`リセット失敗: ${err.message}`, true);
        }
      });
    }

    if (transcriptArea) {
      transcriptArea.addEventListener("input", () => {
        const st = global.AppState.state;
        st.transcriptEdited = true;
        const parsed = global.AppState.parseTranscriptText(transcriptArea.value);
        if (parsed.length > 0) {
          st.baseSegments = global.AppState.cloneSegments(parsed);
          st.segments = global.AppState.cloneSegments(parsed);
          st.timingOffsetSec = 0;
          st.timestampText = global.AppState.segmentsToTimestampText(parsed);
          st.plainText = global.AppState.segmentsToPlainText(parsed);
          st.srtText = global.AppState.segmentsToSrt(parsed);
        }
        if (global.AudioVideoSync && global.AudioVideoSync.refreshSubtitle) {
          global.AudioVideoSync.refreshSubtitle();
        }
        global.AppState.refreshButtons();
      });
    }

    const subtitlePreviewSelect = document.getElementById("subtitlePreviewSelect");
    if (subtitlePreviewSelect) {
      subtitlePreviewSelect.addEventListener("change", () => {
        global.AppState.state.subtitlePreviewMode = subtitlePreviewSelect.value || "off";
        if (global.AudioVideoSync && global.AudioVideoSync.refreshSubtitle) {
          global.AudioVideoSync.refreshSubtitle();
        }
        scheduleConfigSave();
      });
    }

    const vramModeSelect = document.getElementById("vramModeSelect");
    if (vramModeSelect) vramModeSelect.addEventListener("change", scheduleConfigSave);

    const autoTranslateCheck = document.getElementById("autoTranslateCheck");
    if (autoTranslateCheck) {
      autoTranslateCheck.addEventListener("change", () => {
        updateAutoTranslateHighlight();
        scheduleConfigSave();
      });
    }

    const exportBilingualCheck = document.getElementById("exportBilingualCheck");
    if (exportBilingualCheck) exportBilingualCheck.addEventListener("change", scheduleConfigSave);

    ["asrAuxMinGapInput", "asrAuxTagCheck"].forEach((id) => {
      const el = document.getElementById(id);
      if (el) {
        el.addEventListener("input", scheduleConfigSave);
        el.addEventListener("change", scheduleConfigSave);
      }
    });

    [
      "ggufSystemPromptInput",
      "ggufTemperatureInput",
      "ggufRepeatPenaltyInput",
      "ggufMaxTokensInput",
    ].forEach((id) => {
      const el = document.getElementById(id);
      if (el) {
        el.addEventListener("input", scheduleConfigSave);
        el.addEventListener("change", scheduleConfigSave);
      }
    });

    const btnFillDefaultGgufPrompt = document.getElementById("btnFillDefaultGgufPrompt");
    if (btnFillDefaultGgufPrompt) {
      btnFillDefaultGgufPrompt.addEventListener("click", () => {
        const el = document.getElementById("ggufSystemPromptInput");
        if (!el || !defaultGgufSystemPrompt) return;
        el.value = defaultGgufSystemPrompt;
        scheduleConfigSave();
        global.AppState.showToast("標準の翻訳システムプロンプトを入力欄へ挿入しました。");
      });
    }

    const btnResetGgufParams = document.getElementById("btnResetGgufParams");
    if (btnResetGgufParams) {
      btnResetGgufParams.addEventListener("click", () => {
        const promptEl = document.getElementById("ggufSystemPromptInput");
        const tempEl = document.getElementById("ggufTemperatureInput");
        const repEl = document.getElementById("ggufRepeatPenaltyInput");
        const maxEl = document.getElementById("ggufMaxTokensInput");
        if (promptEl) promptEl.value = "";
        if (tempEl) tempEl.value = "0.1";
        if (repEl) repEl.value = "1.15";
        if (maxEl) maxEl.value = "256";
        scheduleConfigSave();
        global.AppState.showToast("GGUF 翻訳の詳細設定を初期値に戻しました。");
      });
    }

    const btnTranslate = document.getElementById("btnTranslate");
    if (btnTranslate) btnTranslate.addEventListener("click", runTranslate);

    const translatedArea = document.getElementById("translatedArea");
    if (translatedArea) {
      translatedArea.addEventListener("input", () => {
        const st = global.AppState.state;
        const parsed = global.AppState.parseTranscriptText(translatedArea.value);
        if (parsed.length > 0) {
          st.translatedSegments = global.AppState.cloneSegments(parsed);
          st.timestampJaText = global.AppState.segmentsToTimestampText(parsed);
          st.plainJaText = global.AppState.segmentsToPlainText(parsed);
          st.srtJaText = global.AppState.segmentsToSrt(parsed);
          st.srtBilingualText = global.AppState.segmentsToBilingualSrt(st.segments, st.translatedSegments);
        } else if (!translatedArea.value.trim()) {
          st.translatedSegments = [];
          st.timestampJaText = "";
          st.plainJaText = "";
          st.srtJaText = "";
          st.srtBilingualText = "";
        }
        if (global.AudioVideoSync && global.AudioVideoSync.refreshSubtitle) {
          global.AudioVideoSync.refreshSubtitle();
        }
        global.AppState.refreshButtons();
      });
    }

    const btnCopyTranslated = document.getElementById("btnCopyTranslated");
    if (btnCopyTranslated && translatedArea) {
      btnCopyTranslated.addEventListener("click", async () => {
        if (!translatedArea.value.trim()) return;
        try {
          await navigator.clipboard.writeText(translatedArea.value);
          global.AppState.showToast("日本語訳をクリップボードにコピーしました。");
        } catch (_) {
          translatedArea.select();
          document.execCommand("copy");
          global.AppState.showToast("日本語訳をコピーしました。");
        }
      });
    }

    const offsetButtons = [
      ["btnOffsetM05", -0.5, false],
      ["btnOffsetM01", -0.1, false],
      ["btnOffsetReset", 0, true],
      ["btnOffsetP01", 0.1, false],
      ["btnOffsetP05", 0.5, false],
    ];
    offsetButtons.forEach(([id, delta, isReset]) => {
      const btn = document.getElementById(id);
      if (!btn) return;
      btn.addEventListener("click", () => {
        if (!global.AppState.applyTimingOffset(delta, isReset)) return;
        if (global.AudioVideoSync && global.AudioVideoSync.refreshSubtitle) {
          global.AudioVideoSync.refreshSubtitle();
        }
        global.AppState.refreshButtons();
      });
    });

    document.querySelectorAll(".var-chip[data-var]").forEach((chip) => {
      chip.addEventListener("click", () => {
        global.AppState.insertVar(chip.dataset.var || "");
      });
    });

    const btnSeparate = document.getElementById("btnSeparate");
    if (btnSeparate) btnSeparate.addEventListener("click", runSeparate);

    const btnTranscribe = document.getElementById("btnTranscribe");
    if (btnTranscribe) btnTranscribe.addEventListener("click", runTranscribe);

    const btnCopy = document.getElementById("btnCopyTranscript");
    if (btnCopy && transcriptArea) {
      btnCopy.addEventListener("click", async () => {
        if (!transcriptArea.value.trim()) return;
        try {
          await navigator.clipboard.writeText(transcriptArea.value);
          global.AppState.showToast("テキストをクリップボードにコピーしました。");
        } catch (_) {
          transcriptArea.select();
          document.execCommand("copy");
          global.AppState.showToast("テキストをコピーしました。");
        }
      });
    }

    const btnSaveAll = document.getElementById("btnSaveAll");
    if (btnSaveAll) {
      btnSaveAll.addEventListener("click", runExportAll);
    }

    const btnTrackA = document.getElementById("btnSaveTrackA") || document.getElementById("btnSaveWav");
    if (btnTrackA) {
      btnTrackA.addEventListener("click", () => runExport("/api/export/wav", "トラックA音声 (WAV)", "vocal"));
    }

    const btnTrackB = document.getElementById("btnSaveTrackB");
    if (btnTrackB) {
      btnTrackB.addEventListener("click", () => runExport("/api/export/wav", "トラックB音声 (WAV)", "bgm"));
    }

    const btnRepMp4 = document.getElementById("btnSaveReplacedMp4");
    if (btnRepMp4) {
      btnRepMp4.addEventListener("click", () => runExport("/api/export/video-replaced", "音声差し替え動画 (MP4)"));
    }

    const btnVidOnly = document.getElementById("btnSaveVideoOnlyMp4");
    if (btnVidOnly) {
      btnVidOnly.addEventListener("click", () => runExport("/api/export/video-only", "映像のみ動画 (MP4)"));
    }

    const btnTxt = document.getElementById("btnSaveTxt");
    if (btnTxt) {
      btnTxt.addEventListener("click", () => runExport("/api/export/transcript", "文字起こしテキスト (TXT / SRT)"));
    }

    const btnClearTemp = document.getElementById("btnClearTemp");
    if (btnClearTemp) btnClearTemp.addEventListener("click", clearTemp);

    const btnOpenTemp = document.getElementById("btnOpenTemp");
    if (btnOpenTemp) btnOpenTemp.addEventListener("click", openTempFolder);

    const btnBrowseDir = document.getElementById("btnBrowseDir");
    if (btnBrowseDir) btnBrowseDir.addEventListener("click", browseOutputDir);

    const btnOpenOutputDir = document.getElementById("btnOpenOutputDir");
    if (btnOpenOutputDir) btnOpenOutputDir.addEventListener("click", () => openOutputDir());

    const btnOpenSavedFolder = document.getElementById("btnOpenSavedFolder");
    if (btnOpenSavedFolder) {
      btnOpenSavedFolder.addEventListener("click", () => openOutputDir(global.AppState.state.lastExportedPath));
    }
  }

  global.AppApi = {
    apiJson,
    pollJob,
    scheduleConfigSave,
    applyConfigToUi,
    collectConfigValues,
    updateAutoTranslateHighlight,
  };

  document.addEventListener("DOMContentLoaded", () => {
    global.AppTheme.initTheme();
    global.AudioVideoSync.bindEvents();
    if (global.ModelManager && global.ModelManager.bindEvents) {
      global.ModelManager.bindEvents();
    }
    if (global.ProjectManager && global.ProjectManager.bindEvents) {
      global.ProjectManager.bindEvents();
    }
    bindUiEvents();
    global.AppState.refreshButtons();
    global.AppState.updatePathPreview();
    initHealth();
  });
})(window);