/**
 * 統一モデル管理・無料 Hugging Face 検索モーダル制御 (static/js/model_manager.js)
 * ・勝手なダウンロード禁止（検索・一覧表示では一切 DL しない）
 * ・明示的な確認ダイアログ（モデル名・正確な容量 GB・保存先）承認時のみ DL 実行
 * ・手動配置モデルの非対応グレーアウト表示（disabled + 理由表示）
 */
(function (global) {
  let latestModelData = null;

  const PRESET_KEYWORDS = {
    whisper: ["faster-whisper", "large-v3", "kotoba-whisper", "whisper-japanese"],
    asr_aux: ["SenseVoice", "Qwen2-Audio", "audio", "emotion"],
    translator_ct2: ["nllb ct2", "nllb-200", "opus-mt ja", "translation ct2"],
    translator_gguf: ["japanese", "qwen2.5", "qwen3", "sakura", "abliterated"],
  };

  function el(id) {
    return document.getElementById(id);
  }

  function setDownloadStatus(kind, message) {
    const box = el("modalDlStatus");
    if (!box) return;
    if (!message) {
      box.style.display = "none";
      box.textContent = "";
      box.classList.remove("busy", "ok", "err");
      return;
    }
    box.textContent = String(message);
    box.classList.remove("busy", "ok", "err");
    if (kind === "busy" || kind === "ok" || kind === "err") {
      box.classList.add(kind);
    }
    box.style.display = "block";
  }

  function makeElem(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function formatDownloads(num) {
    const n = Number(num) || 0;
    if (n >= 1000000) return `${(n / 1000000).toFixed(1)}M`;
    if (n >= 1000) return `${(n / 1000).toFixed(1)}K`;
    return String(n);
  }

  function getSelectedWhisperModelEntry() {
    const select = el("whisperModelSelect");
    const targetId = select ? select.value : "large-v3-turbo";
    const list = latestModelData?.categories?.whisper || [];
    return list.find((m) => m.id === targetId) || null;
  }

  function getSelectedTranslatorModelEntry() {
    const select = el("translatorModelSelect");
    const targetId = select ? select.value : "nllb-200-600m";
    const list = latestModelData?.categories?.translator || [];
    return list.find((m) => m.id === targetId) || null;
  }

  function getSelectedAsrAuxModelEntry() {
    const select = el("asrAuxModelSelect");
    const targetId = select ? select.value : "off";
    if (!targetId || targetId === "off") return null;
    const list = latestModelData?.categories?.asr_aux || [];
    return list.find((m) => m.id === targetId) || null;
  }

  function syncAsrAuxOptionState() {
    const select = el("asrAuxModelSelect");
    const active = Boolean(select && select.value && select.value !== "off");
    const gapEl = el("asrAuxMinGapInput");
    const tagEl = el("asrAuxTagCheck");
    if (gapEl) gapEl.disabled = !active;
    if (tagEl) tagEl.disabled = !active;
  }

  function renderWhisperHeaderLabel(entry) {
    const meta = el("whisperEngineMeta");
    if (!meta) return;
    if (!entry) {
      meta.textContent = "Whisper ローカル推論";
      return;
    }
    const badge = entry.status === "installed" ? "✅" : entry.status === "unsupported" ? "⛔" : "⬇";
    meta.textContent = `${badge} ${entry.id} (${entry.size_gb ? `${entry.size_gb.toFixed(2)} GB` : "-"})`;
  }

  function renderTranslatorHeaderLabel(entry) {
    const meta = el("translatorEngineMeta");
    if (!meta) return;
    if (!entry) {
      meta.textContent = "NLLB-200 / GGUF";
      return;
    }
    const badge = entry.status === "installed" ? "✅" : entry.status === "unsupported" ? "⛔" : "⬇";
    meta.textContent = `${badge} ${entry.id} (${entry.size_gb ? `${entry.size_gb.toFixed(2)} GB` : "-"})`;
  }

  function populateCategorySelect(selectId, list, desiredId, fallbackId) {
    const select = el(selectId);
    if (!select) return;
    const prev = desiredId || select.value || fallbackId;
    select.textContent = "";

    if (!list || list.length === 0) {
      const opt = makeElem("option", "", "モデル情報なし");
      opt.value = fallbackId;
      select.appendChild(opt);
      return;
    }

    for (const item of list) {
      const opt = document.createElement("option");
      opt.value = item.id;
      const sz = item.size_gb > 0 ? `${item.size_gb.toFixed(2)} GB` : "容量不明";
      const fit = item.vram_fit?.label ? ` / ${item.vram_fit.label}` : "";
      if (item.status === "installed") {
        opt.textContent = `✅ [取得済] ${item.name} (${sz}${fit})`;
        opt.disabled = false;
      } else if (item.status === "available") {
        opt.textContent = `⬇ [未取得] ${item.name} (${sz}${fit})`;
        opt.disabled = false;
        opt.title = "未取得です。「📖 ガイド・🔎 検索」からダウンロードするか、手動配置してください。";
      } else {
        opt.textContent = `⛔ [非対応] ${item.name}（${item.reason || "形式不正"}）`;
        opt.disabled = true;
      }
      select.appendChild(opt);
    }

    const hasExact = list.some((m) => m.id === prev);
    if (hasExact) {
      select.value = prev;
    } else {
      const firstInstalled = list.find((m) => m.status === "installed");
      select.value = firstInstalled ? firstInstalled.id : list[0].id;
    }
  }

  function populateWhisperSelect(desiredId = null) {
    populateCategorySelect(
      "whisperModelSelect",
      latestModelData?.categories?.whisper || [],
      desiredId,
      "large-v3-turbo"
    );
    renderWhisperHeaderLabel(getSelectedWhisperModelEntry());
  }

  function populateTranslatorSelect(desiredId = null) {
    populateCategorySelect(
      "translatorModelSelect",
      latestModelData?.categories?.translator || [],
      desiredId,
      "nllb-200-600m"
    );
    renderTranslatorHeaderLabel(getSelectedTranslatorModelEntry());
  }

  function populateAsrAuxSelect(desiredId = null) {
    const select = el("asrAuxModelSelect");
    if (!select) return;
    const list = latestModelData?.categories?.asr_aux || [];
    const prev = desiredId || select.value || "off";
    select.textContent = "";

    const offOpt = makeElem("option", "", "OFF（標準・Whisperのみ）");
    offOpt.value = "off";
    select.appendChild(offOpt);

    for (const item of list) {
      const opt = document.createElement("option");
      opt.value = item.id;
      const sz = item.size_gb > 0 ? `${item.size_gb.toFixed(2)} GB` : "容量不明";
      const fit = item.vram_fit?.label ? ` / ${item.vram_fit.label}` : "";
      if (item.status === "installed") {
        opt.textContent = `✅ [取得済] ${item.name} (${sz}${fit})`;
        opt.disabled = false;
      } else if (item.status === "available") {
        opt.textContent = `⬇ [未取得] ${item.name} (${sz}${fit})`;
        opt.disabled = false;
        opt.title = "未取得です。「📖 ガイド・🔎 検索」からダウンロードするか、models/asr_aux/ へ手動配置してください。";
      } else {
        opt.textContent = `⛔ [非対応] ${item.name}（${item.reason || "形式不正"}）`;
        opt.disabled = true;
      }
      select.appendChild(opt);
    }

    const hasExact = prev === "off" || list.some((m) => m.id === prev);
    select.value = hasExact ? prev : "off";
    syncAsrAuxOptionState();
  }

  function renderVramDiagnostic(vramInfo) {
    const banner = el("modalVramBanner");
    if (!banner || !vramInfo) return;
    banner.textContent = `${vramInfo.recommended_guide || ""} ／ ${vramInfo.recommended_asr_note || ""}`;
  }

  function renderCatalogStatusList() {
    const container = el("modalCatalogList");
    if (!container || !latestModelData) return;
    container.textContent = "";

    const sections = [
      ["whisper", "📝 文字起こし（faster-whisper）"],
      ["asr_aux", "🔊 非言語音補完 / 音声LLM（Phase 5 連携）"],
      ["translator", "🌐 翻訳・校正モデル（Phase 4 連携）"],
    ];

    for (const [cat, heading] of sections) {
      const items = latestModelData.categories?.[cat] || [];
      const wrap = makeElem("div", "catalog-section");
      wrap.appendChild(makeElem("div", "catalog-section-title", heading));
      for (const item of items) {
        const row = makeElem("div", "catalog-item-row");
        const left = makeElem("div", "catalog-item-info");
        const prefix =
          item.status === "installed" ? "✅ 取得済" : item.status === "unsupported" ? "⛔ 非対応" : "⬇ 未取得";
        const nameLine = makeElem("div", "catalog-item-name", `[${prefix}] ${item.name}`);
        const descLine = makeElem(
          "div",
          "catalog-item-meta",
          `${item.size_gb > 0 ? `${item.size_gb.toFixed(2)} GB` : "容量不明"} / ${item.vram_fit?.label || ""} — ${item.reason || item.description || ""}`
        );
        left.appendChild(nameLine);
        left.appendChild(descLine);
        row.appendChild(left);

        if (item.status === "available" && item.repo_id) {
          const dlBtn = makeElem("button", "btn btn-primary btn-xs", "⬇ ダウンロード");
          dlBtn.type = "button";
          dlBtn.addEventListener("click", () => {
            confirmAndDownload(cat, item.repo_id, item.filename || null, item.size_gb || 0);
          });
          row.appendChild(dlBtn);
        }
        wrap.appendChild(row);
      }
      container.appendChild(wrap);
    }
  }

  async function refreshModels(
    showToastOnDone = false,
    desiredWhisperId = null,
    desiredTranslatorId = null,
    desiredAsrAuxId = null
  ) {
    try {
      const data = await global.AppApi.apiJson("/api/models/list?category=all");
      latestModelData = data;
      populateWhisperSelect(desiredWhisperId);
      populateTranslatorSelect(desiredTranslatorId);
      populateAsrAuxSelect(desiredAsrAuxId);
      renderVramDiagnostic(data.vram_info);
      renderCatalogStatusList();
      if (showToastOnDone) {
        global.AppState.showToast("モデル一覧を再スキャンしました。");
      }
      return data;
    } catch (err) {
      global.AppState.showToast(`モデル一覧取得エラー: ${err.message}`, true);
      return null;
    }
  }

  function renderKeywordChips(category) {
    const box = el("hfKeywordChips");
    const input = el("hfSearchInput");
    if (!box) return;
    box.textContent = "";
    const words = PRESET_KEYWORDS[category] || [];
    for (const w of words) {
      const chip = makeElem("button", "var-chip", w);
      chip.type = "button";
      chip.addEventListener("click", () => {
        if (input) input.value = w;
      });
      box.appendChild(chip);
    }
  }

  async function confirmAndDownload(category, repoId, filename, sizeGb) {
    const folderMap = latestModelData?.folder_paths || {};
    const folderKey = category.startsWith("translator") ? "translator" : category;
    const targetFolder = folderMap[folderKey] || `models/${folderKey}`;
    const sizeLabel = sizeGb > 0 ? `${sizeGb.toFixed(2)} GB` : "容量確認後";
    const filePart = filename ? `\n・ファイル: ${filename}` : "\n・内容: リポジトリ一式";

    const ok = window.confirm(
      `以下のモデルをダウンロードしますか？\n\n` +
      `・リポジトリ: ${repoId}${filePart}\n` +
      `・容量目安: ${sizeLabel}\n` +
      `・保存先: ${targetFolder}\n\n` +
      `※「OK」を押した場合のみダウンロードを開始します。`
    );
    if (!ok) return;

    setDownloadStatus("busy", `⬇ ダウンロード中: ${filename || repoId}（容量目安: ${sizeLabel}）...`);
    global.AppState.setBusy(true, `モデルをダウンロード中 (${repoId})...`);
    try {
      const startRes = await global.AppApi.apiJson("/api/models/download/start", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          category: folderKey,
          repo_id: repoId,
          filename: filename || null,
          confirmed: true,
        }),
      });
      const res = await global.AppApi.pollJob(
        startRes.job_id,
        `⬇ モデルをダウンロード中: ${filename || repoId}`,
        "⬇"
      );
      const okMsg = `✅ ダウンロード完了: ${filename || repoId} (${res.size_gb} GB) → ${res.saved_path}`;
      setDownloadStatus("ok", okMsg);
      global.AppState.showToast(okMsg);
      await refreshModels(false);
    } catch (err) {
      const errMsg = `⛔ ダウンロード失敗 (${filename || repoId}): ${err.message}`;
      setDownloadStatus("err", errMsg);
      global.AppState.showToast(errMsg, true);
    } finally {
      global.AppState.setBusy(false);
    }
  }

  async function inspectAndRenderFiles(repoId, category, detailContainer) {
    detailContainer.textContent = "";
    detailContainer.appendChild(makeElem("div", "hf-detail-loading", "ファイル一覧・正確な容量を確認中（ダウンロードしません）..."));
    try {
      const info = await global.AppApi.apiJson("/api/models/hf-files", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ repo_id: repoId, category }),
      });
      detailContainer.textContent = "";

      if (info.gated) {
        detailContainer.appendChild(
          makeElem("div", "hf-warn-box", "🔒 このモデルは認証（利用規約同意・HFトークン）が必要なため、アプリ内ダウンロード対象外です。")
        );
        return;
      }

      const summary = makeElem(
        "div",
        "hf-detail-summary",
        `全体容量: ${info.total_size_gb.toFixed(2)} GB (${info.file_count} ファイル) / ${info.vram_fit?.label || ""} / 保存先: ${info.target_folder}`
      );
      detailContainer.appendChild(summary);

      if (category === "translator_gguf" || (Array.isArray(info.gguf_files) && info.gguf_files.length > 0)) {
        if (!info.gguf_files || info.gguf_files.length === 0) {
          detailContainer.appendChild(makeElem("div", "hf-warn-box", "⛔ .gguf ファイルが見つかりません。"));
          return;
        }
        if (info.has_fitting_main_gguf === false) {
          const maxGb = Number(info.recommended_max_gb || 0).toFixed(1);
          const vramGb = Number(info.vram_gb || 0).toFixed(1);
          detailContainer.appendChild(
            makeElem(
              "div",
              "hf-warn-box",
              `⚠ このリポジトリには、このPC（VRAM ${vramGb} GB）の推奨容量（${maxGb} GB 以下）に収まる単一本体 GGUF が見つかりません。より小さいモデル（例: 3B〜4B の Q4_K_M）をお探しください。`
            )
          );
        }
        const list = makeElem("div", "hf-file-list");
        for (const f of info.gguf_files) {
          const rowCls = f.is_best_pick
            ? "hf-file-row hf-file-best"
            : (f.is_mmproj || f.is_split || f.is_tiny_unknown ? "hf-file-row hf-file-disabled" : "hf-file-row");
          const row = makeElem("div", rowCls);

          const labelWrap = makeElem("span", "hf-file-name");
          if (f.is_best_pick) {
            labelWrap.appendChild(makeElem("span", "hf-badge hf-badge-best", "🏆 一番おすすめ"));
            labelWrap.appendChild(document.createTextNode(" "));
          } else if (f.is_mmproj) {
            labelWrap.appendChild(makeElem("span", "hf-badge hf-badge-aux", `⛔ 補助(${f.aux_keyword || "aux"})`));
            labelWrap.appendChild(document.createTextNode(" "));
          } else if (f.is_split) {
            labelWrap.appendChild(makeElem("span", "hf-badge hf-badge-warn", "⚠ 分割パート"));
            labelWrap.appendChild(document.createTextNode(" "));
          } else if (f.is_tiny_unknown) {
            labelWrap.appendChild(makeElem("span", "hf-badge hf-badge-warn", "⚠ 極小ファイル"));
            labelWrap.appendChild(document.createTextNode(" "));
          }

          labelWrap.appendChild(
            document.createTextNode(
              `${f.filename}  [${f.quant}]  ${f.size_gb.toFixed(2)} GB  (${f.vram_fit?.label || ""})`
            )
          );

          const btn = makeElem(
            "button",
            f.is_best_pick ? "btn btn-primary btn-xs" : "btn btn-secondary btn-xs",
            f.is_mmproj
              ? "⛔ 単体使用不可"
              : (f.is_split ? "⚠ 単体取得不可" : (f.is_tiny_unknown ? "⚠ 要確認・取得" : "⬇ このファイルを取得"))
          );
          btn.type = "button";
          if (f.is_mmproj || f.is_split) {
            btn.disabled = true;
            btn.title = f.is_mmproj
              ? "補助・差分ファイルであり、翻訳・LLM本体ではないため単体では動作しません。"
              : "複数に分割されたファイルのため、1つだけ取得しても動作しません。";
          } else {
            btn.addEventListener("click", () => {
              if (f.is_tiny_unknown) {
                const warnOk = window.confirm(
                  `⚠ 注意：${f.filename} は ${f.size_gb.toFixed(2)} GB と非常に小さいため、補助・差分ファイル（非本体）である可能性が高いです。\n\nそれでもダウンロード確認へ進みますか？`
                );
                if (!warnOk) return;
              }
              confirmAndDownload("translator", repoId, f.filename, f.size_gb);
            });
          }
          row.appendChild(labelWrap);
          row.appendChild(btn);
          list.appendChild(row);
        }
        detailContainer.appendChild(list);
      } else {
        const compatOk = category === "whisper" || category === "translator_ct2" ? info.has_ct2_format : info.has_weights;
        if (!compatOk) {
          detailContainer.appendChild(
            makeElem("div", "hf-warn-box", "⚠ 必須ファイル（model.bin + config.json 等）が確認できません。公式ページで形式をご確認ください。")
          );
        }
        const dlBtn = makeElem(
          "button",
          "btn btn-primary btn-xs",
          `⬇ 一式をダウンロード (${info.total_size_gb.toFixed(2)} GB)`
        );
        dlBtn.type = "button";
        dlBtn.addEventListener("click", () => {
          confirmAndDownload(category, repoId, null, info.total_size_gb);
        });
        detailContainer.appendChild(dlBtn);
      }
    } catch (err) {
      detailContainer.textContent = "";
      detailContainer.appendChild(makeElem("div", "hf-warn-box", `⚠ ${err.message}`));
    }
  }

  async function runHfSearch() {
    const catEl = el("hfCategorySelect");
    const qEl = el("hfSearchInput");
    const sortEl = el("hfSortSelect");
    const resultBox = el("hfSearchResults");
    if (!resultBox) return;

    const category = catEl ? catEl.value : "translator_gguf";
    const query = qEl ? qEl.value.trim() : "";
    const sort = sortEl ? sortEl.value : "downloads";

    resultBox.textContent = "";
    resultBox.appendChild(makeElem("div", "hf-detail-loading", "Hugging Face を検索中...（ダウンロードは行いません）"));

    try {
      const data = await global.AppApi.apiJson("/api/models/hf-search", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ category, query, sort, limit: 15 }),
      });

      resultBox.textContent = "";
      const items = data.results || [];
      if (items.length === 0) {
        resultBox.appendChild(makeElem("div", "hf-detail-loading", "該当するモデルが見つかりませんでした。検索ワードを変えてお試しください。"));
        return;
      }

      for (const item of items) {
        const card = makeElem("div", "hf-result-card");
        const top = makeElem("div", "hf-result-top");

        const titleWrap = makeElem("div", "hf-result-title-wrap");
        const nameEl = makeElem("strong", "hf-repo-id", item.repo_id);
        titleWrap.appendChild(nameEl);
        if (item.gated) titleWrap.appendChild(makeElem("span", "hf-badge hf-badge-warn", "🔒 認証必須"));
        if (item.is_gguf) titleWrap.appendChild(makeElem("span", "hf-badge hf-badge-ok", "GGUF"));
        if (item.is_ct2) titleWrap.appendChild(makeElem("span", "hf-badge hf-badge-ok", "CT2"));

        const metaEl = makeElem(
          "div",
          "hf-result-meta",
          `更新: ${item.last_modified} / DL: ${formatDownloads(item.downloads)} / いいね: ${formatDownloads(item.likes)}`
        );

        const actions = makeElem("div", "hf-result-actions");
        if (typeof item.url === "string" && item.url.startsWith("https://huggingface.co/")) {
          const link = makeElem("a", "btn btn-secondary btn-xs", "🔗 公式ページ");
          link.href = item.url;
          link.target = "_blank";
          link.rel = "noopener noreferrer";
          actions.appendChild(link);
        }

        const detailArea = makeElem("div", "hf-detail-area");
        const inspectBtn = makeElem("button", "btn btn-secondary btn-xs", "📦 ファイル・容量を確認");
        inspectBtn.type = "button";
        inspectBtn.addEventListener("click", () => {
          inspectAndRenderFiles(item.repo_id, category, detailArea);
        });
        actions.appendChild(inspectBtn);

        top.appendChild(titleWrap);
        top.appendChild(actions);
        card.appendChild(top);
        card.appendChild(metaEl);
        card.appendChild(detailArea);
        resultBox.appendChild(card);
      }
    } catch (err) {
      resultBox.textContent = "";
      resultBox.appendChild(makeElem("div", "hf-warn-box", `⚠ ${err.message}`));
    }
  }

  function openModelModal(initialTab = "search") {
    const overlay = el("modelModalOverlay");
    if (!overlay) return;
    overlay.style.display = "flex";
    void overlay.offsetWidth;
    overlay.classList.add("active");
    switchModalTab(initialTab);
    refreshModels(false);
  }

  function closeModelModal() {
    const overlay = el("modelModalOverlay");
    if (!overlay) return;
    overlay.classList.remove("active");
    setTimeout(() => {
      if (!overlay.classList.contains("active")) {
        overlay.style.display = "none";
      }
    }, 200);
  }

  function switchModalTab(tabName) {
    document.querySelectorAll(".modal-tab-btn[data-modal-tab]").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.modalTab === tabName);
    });
    const searchPane = el("modalTabSearch");
    const guidePane = el("modalTabGuide");
    if (searchPane) searchPane.style.display = tabName === "search" ? "block" : "none";
    if (guidePane) guidePane.style.display = tabName === "guide" ? "block" : "none";
  }

  async function openModelFolder(category = "whisper") {
    try {
      const res = await global.AppApi.apiJson("/api/models/open-folder", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ category }),
      });
      if (res.opened) {
        global.AppState.showToast(`モデルフォルダを開きました: ${res.path}`);
      }
    } catch (err) {
      global.AppState.showToast(`フォルダ表示エラー: ${err.message}`, true);
    }
  }

  async function unloadModels() {
    if (global.AppState.state.busy) {
      global.AppState.showToast("処理実行中のため、完了後にメモリ解放を実行してください。", true);
      return;
    }
    try {
      const res = await global.AppApi.apiJson("/api/models/unload", { method: "POST" });
      global.AppState.showToast(res.message || "メモリ・VRAMを解放しました。");
    } catch (err) {
      global.AppState.showToast(`メモリ解放エラー: ${err.message}`, true);
    }
  }

  function bindEvents() {
    const openBtn = el("btnOpenModelModal");
    if (openBtn) openBtn.addEventListener("click", () => openModelModal("search"));

    const closeBtn = el("btnCloseModelModal");
    if (closeBtn) closeBtn.addEventListener("click", closeModelModal);

    const overlay = el("modelModalOverlay");
    if (overlay) {
      overlay.addEventListener("click", (e) => {
        if (e.target === overlay) closeModelModal();
      });
    }

    document.querySelectorAll(".modal-tab-btn[data-modal-tab]").forEach((btn) => {
      btn.addEventListener("click", () => switchModalTab(btn.dataset.modalTab));
    });

    const folderBtn = el("btnOpenWhisperFolder");
    if (folderBtn) folderBtn.addEventListener("click", () => openModelFolder("whisper"));

    const rescanBtn = el("btnRescanModels");
    if (rescanBtn) rescanBtn.addEventListener("click", () => refreshModels(true));

    const unloadBtn = el("btnUnloadModels");
    if (unloadBtn) unloadBtn.addEventListener("click", unloadModels);

    const whisperSel = el("whisperModelSelect");
    if (whisperSel) {
      whisperSel.addEventListener("change", () => {
        renderWhisperHeaderLabel(getSelectedWhisperModelEntry());
        if (global.AppApi && global.AppApi.scheduleConfigSave) {
          global.AppApi.scheduleConfigSave();
        }
      });
    }

    const transSel = el("translatorModelSelect");
    if (transSel) {
      transSel.addEventListener("change", () => {
        renderTranslatorHeaderLabel(getSelectedTranslatorModelEntry());
        if (global.AppApi && global.AppApi.scheduleConfigSave) {
          global.AppApi.scheduleConfigSave();
        }
      });
    }

    const openTransGuideBtn = el("btnOpenTranslatorGuide");
    if (openTransGuideBtn) openTransGuideBtn.addEventListener("click", () => openModelModal("search"));

    const openTransFolderBtn = el("btnOpenTranslatorFolder");
    if (openTransFolderBtn) openTransFolderBtn.addEventListener("click", () => openModelFolder("translator"));

    const rescanTransBtn = el("btnRescanTranslator");
    if (rescanTransBtn) rescanTransBtn.addEventListener("click", () => refreshModels(true));

    const asrAuxSel = el("asrAuxModelSelect");
    if (asrAuxSel) {
      asrAuxSel.addEventListener("change", () => {
        syncAsrAuxOptionState();
        if (global.AppApi && global.AppApi.scheduleConfigSave) {
          global.AppApi.scheduleConfigSave();
        }
      });
    }

    const openAsrAuxFolderBtn = el("btnOpenAsrAuxFolder");
    if (openAsrAuxFolderBtn) openAsrAuxFolderBtn.addEventListener("click", () => openModelFolder("asr_aux"));

    const rescanAsrAuxBtn = el("btnRescanAsrAux");
    if (rescanAsrAuxBtn) rescanAsrAuxBtn.addEventListener("click", () => refreshModels(true));

    const catSel = el("hfCategorySelect");
    if (catSel) {
      renderKeywordChips(catSel.value);
      catSel.addEventListener("change", () => {
        renderKeywordChips(catSel.value);
      });
    }

    const searchBtn = el("btnRunHfSearch");
    if (searchBtn) searchBtn.addEventListener("click", runHfSearch);

    const searchInput = el("hfSearchInput");
    if (searchInput) {
      searchInput.addEventListener("keydown", (e) => {
        if (e.key === "Enter") {
          e.preventDefault();
          runHfSearch();
        }
      });
    }
  }

  global.ModelManager = {
    bindEvents,
    refreshModels,
    openModelModal,
    getSelectedWhisperModelEntry,
    getSelectedTranslatorModelEntry,
    getSelectedAsrAuxModelEntry,
    syncAsrAuxOptionState,
  };
})(window);
