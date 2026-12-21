"""
掛け声・吐息・非言語音補完モジュール (app/asr_aux.py)
・Whisper の正確な SRT タイムスタンプを破壊せず、取りこぼした空白区間だけを別モデルで補完するハイブリッド方式
・対応バックエンド:
  1. SenseVoice (config.yaml + model.pt / funasr) — 軽量・感情/笑い/ため息タグ検出
  2. 音声 LLM (Qwen2-Audio 等 / .safetensors + config.json / transformers) — 自由な掛け声・吐息・擬音補完
・絶対ルール: 自動ダウンロード・自動インストール禁止（ローカル取得済みモデルのみ使用）
・VRAM動的メモリ制御（auto / swap / resident）＋ OOM 時 CPU 自動フォールバック
"""

from __future__ import annotations

import gc
import json
import re
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import numpy as np
import soundfile as sf
import torch

from app.model_registry import (
    ASR_CATALOG_PATH,
    _find_installed_repo_dir,
    _load_json_catalog,
    _repo_to_hf_cache_dirname,
    _resolve_hf_cache_snapshot,
    _safe_local_dirname,
    validate_asr_aux_dir,
)
from app.paths import ASR_AUX_MODELS_DIR, ensure_directories
from app.transcriber import unload_transcriber_model
from app.translator import should_swap_memory, unload_translator_model

_ASR_AUX_INSTANCE: Optional[Dict[str, Any]] = None

TARGET_AUX_SR = 16000

_SENSEVOICE_EVENT_MAP: Dict[str, str] = {
    "laughter": "[笑い]",
    "cry": "[泣き]",
    "sigh": "[ため息]",
    "applause": "[拍手]",
    "cough": "[咳]",
    "sneeze": "[くしゃみ]",
    "snort": "[鼻息]",
}

_SPECIAL_TAG_RE = re.compile(r"<\|([^|>]+)\|>")

_AUDIO_LLM_PROMPT = (
    "この短い音声区間に含まれる、短い掛け声・気合の声・吐息・ため息・うめき・笑い声・叫び声・"
    "短いセリフがあれば日本語または原文で簡潔に文字起こししてください。"
    "無音・BGM・環境ノイズのみの場合は NONE とだけ出力してください。"
    "解説や前置きは出力しないでください。"
)


def unload_asr_aux_model() -> None:
    """メモリ・VRAM解放用にロード済み非言語音補完モデルをアンロードする。"""
    global _ASR_AUX_INSTANCE
    if _ASR_AUX_INSTANCE is None:
        return
    _ASR_AUX_INSTANCE = None
    gc.collect()
    if torch.cuda.is_available():
        try:
            torch.cuda.empty_cache()
        except Exception:
            pass


def _infer_aux_engine_from_dir(model_dir: Path) -> str:
    """配置フォルダ構成からバックエンド種別（sensevoice / audio-llm）を判定する。"""
    cfg_json = model_dir / "config.json"
    if cfg_json.is_file():
        try:
            cfg = json.loads(cfg_json.read_text(encoding="utf-8", errors="ignore"))
            mtype = str(cfg.get("model_type", "")).lower()
            archs = " ".join(str(a).lower() for a in (cfg.get("architectures") or []))
            if "sensevoice" in mtype or "sense_voice" in mtype or "sensevoice" in archs:
                return "sensevoice"
        except Exception:
            pass
        return "audio-llm"
    if (model_dir / "config.yaml").is_file() and (model_dir / "model.pt").is_file():
        return "sensevoice"
    return "audio-llm"


def resolve_local_asr_aux_model(model_id: str) -> Tuple[Path, str, str]:
    """
    指定 model_id をオフライン専用で解決する。
    戻り値: (local_path, engine['sensevoice'|'audio-llm'], resolved_id)
    未取得の場合は絶対にダウンロードせず FileNotFoundError を送出する。
    """
    ensure_directories()
    target_id = (model_id or "").strip()
    if not target_id or target_id.lower() == "off":
        raise ValueError("非言語音補完が OFF です。")

    catalog = _load_json_catalog(ASR_CATALOG_PATH, "asr_aux")
    for entry in catalog:
        if entry.get("id") == target_id or entry.get("repo_id") == target_id:
            repo_id = str(entry.get("repo_id", ""))
            eng = str(entry.get("engine", "audio-llm"))
            found = _find_installed_repo_dir(ASR_AUX_MODELS_DIR, repo_id, validate_asr_aux_dir)
            if found:
                return found, eng, str(entry.get("id", target_id))
            raise FileNotFoundError(
                f"選択された非言語音補完モデル「{entry.get('name', target_id)}」は未取得です。"
                "「📖 ガイド・🔎 検索」から明示的にダウンロードするか、models/asr_aux/ へ手動配置してください。"
            )

    stripped = target_id[6:] if target_id.startswith("local:") else target_id
    for cand in (
        ASR_AUX_MODELS_DIR / stripped,
        ASR_AUX_MODELS_DIR / _repo_to_hf_cache_dirname(stripped),
        ASR_AUX_MODELS_DIR / _safe_local_dirname(stripped),
    ):
        if cand.is_dir():
            snap = _resolve_hf_cache_snapshot(cand) if cand.name.startswith("models--") else cand
            if snap:
                ok, reason = validate_asr_aux_dir(snap)
                if ok:
                    return snap, _infer_aux_engine_from_dir(snap), target_id
                raise FileNotFoundError(f"ローカル音声補完モデル「{stripped}」は非対応または破損しています: {reason}")

    raise FileNotFoundError(
        f"非言語音補完モデル「{target_id}」はローカルに存在しません。"
        "自動ダウンロードは無効化されています。「📖 ガイド・🔎 検索」から取得するか、models/asr_aux/ へ配置してください。"
    )


def _load_asr_aux_engine(
    model_id: str,
    vram_mode: str = "auto",
    force_device: Optional[str] = None,
) -> Dict[str, Any]:
    global _ASR_AUX_INSTANCE
    model_path, engine, resolved_id = resolve_local_asr_aux_model(model_id)
    device = force_device or ("cuda" if torch.cuda.is_available() else "cpu")

    if (
        _ASR_AUX_INSTANCE is not None
        and force_device is None
        and _ASR_AUX_INSTANCE.get("model_path") == str(model_path)
        and _ASR_AUX_INSTANCE.get("engine") == engine
    ):
        return _ASR_AUX_INSTANCE

    if _ASR_AUX_INSTANCE is not None:
        unload_asr_aux_model()

    if should_swap_memory(vram_mode):
        unload_transcriber_model()
        unload_translator_model()

    if engine == "sensevoice":
        try:
            from funasr import AutoModel  # type: ignore
        except ImportError as e:
            raise RuntimeError(
                "SenseVoice を実行するには任意パッケージ `funasr` が必要です。"
                "フォルダ直下の `setup_asr_aux.bat` を実行して導入するか、非言語音補完を `OFF` にしてください。"
            ) from e

        model = AutoModel(
            model=str(model_path),
            device=device,
            disable_update=True,
        )
        _ASR_AUX_INSTANCE = {
            "engine": "sensevoice",
            "model": model,
            "device": device,
            "model_id": resolved_id,
            "model_path": str(model_path),
        }
        return _ASR_AUX_INSTANCE

    # audio-llm (Qwen2-Audio 等の .safetensors / transformers 形式)
    try:
        from transformers import AutoProcessor, Qwen2AudioForConditionalGeneration  # type: ignore
    except ImportError as e:
        raise RuntimeError(
            "音声 LLM（Qwen2-Audio 等）を実行するには任意パッケージ `transformers` / `accelerate` / `librosa` が必要です。"
            "フォルダ直下の `setup_asr_aux.bat` を実行して導入するか、非言語音補完を `OFF` にしてください。"
        ) from e

    dtype = torch.bfloat16 if (device == "cuda" and torch.cuda.is_bf16_supported()) else (
        torch.float16 if device == "cuda" else torch.float32
    )
    processor = AutoProcessor.from_pretrained(str(model_path), local_files_only=True)
    model = Qwen2AudioForConditionalGeneration.from_pretrained(
        str(model_path),
        torch_dtype=dtype,
        local_files_only=True,
    )
    model = model.to(device)
    model.eval()
    _ASR_AUX_INSTANCE = {
        "engine": "audio-llm",
        "model": model,
        "processor": processor,
        "device": device,
        "model_id": resolved_id,
        "model_path": str(model_path),
    }
    return _ASR_AUX_INSTANCE


def _to_mono_16k(audio: np.ndarray, sr: int) -> np.ndarray:
    """任意サンプルレート・ステレオ音声を 16kHz モノラル float32 へ変換する。"""
    if audio.ndim > 1:
        mono = np.mean(audio, axis=1).astype(np.float32)
    else:
        mono = audio.astype(np.float32)
    if sr == TARGET_AUX_SR or mono.size == 0:
        return mono
    duration = float(mono.shape[0]) / float(sr)
    target_len = max(1, int(round(duration * TARGET_AUX_SR)))
    x_old = np.linspace(0.0, 1.0, num=mono.shape[0], endpoint=False)
    x_new = np.linspace(0.0, 1.0, num=target_len, endpoint=False)
    return np.interp(x_new, x_old, mono).astype(np.float32)


def _split_active_subranges(
    mono_16k: np.ndarray,
    gap_start: float,
    gap_end: float,
    min_gap_sec: float,
    rms_threshold: float = 0.008,
    max_chunk_sec: float = 10.0,
) -> List[Tuple[float, float]]:
    """
    空白区間から完全無音（背景ノイズのみ）を除外し、有音部分だけを返す。
    長時間空白が連続する場合は max_chunk_sec 以下に分割する。
    """
    sr = TARGET_AUX_SR
    i0 = max(0, int(round(gap_start * sr)))
    i1 = min(mono_16k.shape[0], int(round(gap_end * sr)))
    if i1 <= i0:
        return []
    seg = mono_16k[i0:i1]
    win = max(1, int(0.1 * sr))  # 100ms 窓
    n_wins = max(1, (seg.shape[0] + win - 1) // win)
    active_flags: List[bool] = []
    for k in range(n_wins):
        chunk = seg[k * win : (k + 1) * win]
        rms = float(np.sqrt(np.mean(chunk * chunk))) if chunk.size > 0 else 0.0
        active_flags.append(rms >= rms_threshold)

    if not any(active_flags):
        return []

    ranges: List[Tuple[float, float]] = []
    in_run = False
    run_s = 0
    # 0.3秒以内の短い谷は連結して1区間として扱う
    merged = active_flags[:]
    last_true = -1
    for idx, flag in enumerate(merged):
        if flag:
            if last_true != -1 and (idx - last_true) <= 3:
                for j in range(last_true + 1, idx):
                    merged[j] = True
            last_true = idx

    for idx, flag in enumerate(merged):
        if flag and not in_run:
            in_run = True
            run_s = idx
        elif not flag and in_run:
            in_run = False
            rs = max(gap_start, gap_start + max(0, run_s - 1) * 0.1)
            re_ = min(gap_end, gap_start + (idx + 1) * 0.1)
            if (re_ - rs) >= min_gap_sec:
                ranges.append((round(rs, 3), round(re_, 3)))
    if in_run:
        rs = max(gap_start, gap_start + max(0, run_s - 1) * 0.1)
        re_ = gap_end
        if (re_ - rs) >= min_gap_sec:
            ranges.append((round(rs, 3), round(re_, 3)))

    # max_chunk_sec 超の区間を分割
    final_ranges: List[Tuple[float, float]] = []
    for rs, re_ in ranges:
        cur = rs
        while (re_ - cur) > max_chunk_sec:
            final_ranges.append((round(cur, 3), round(cur + max_chunk_sec, 3)))
            cur += max_chunk_sec
        if (re_ - cur) >= min_gap_sec:
            final_ranges.append((round(cur, 3), round(re_, 3)))
    return final_ranges


def find_speech_gaps(
    segments: List[Dict[str, Any]],
    total_duration: float,
    min_gap_sec: float = 0.4,
    mono_16k: Optional[np.ndarray] = None,
    rms_threshold: float = 0.008,
) -> List[Tuple[float, float]]:
    """Whisper 既存セグメントの隙間（未文字化区間）を抽出する。"""
    min_gap = max(0.15, min(5.0, float(min_gap_sec or 0.4)))
    dur = max(0.0, float(total_duration or 0.0))
    if dur <= 0.0:
        return []

    ordered = sorted(
        (
            (max(0.0, float(s.get("start", 0.0) or 0.0)), max(0.0, float(s.get("end", 0.0) or 0.0)))
            for s in (segments or [])
            if str(s.get("text", "")).strip()
        ),
        key=lambda x: (x[0], x[1]),
    )

    raw_gaps: List[Tuple[float, float]] = []
    cursor = 0.0
    for st, ed in ordered:
        st_c = min(dur, st)
        ed_c = min(dur, max(st_c, ed))
        if (st_c - cursor) >= min_gap:
            raw_gaps.append((round(cursor, 3), round(st_c, 3)))
        if ed_c > cursor:
            cursor = ed_c
    if (dur - cursor) >= min_gap:
        raw_gaps.append((round(cursor, 3), round(dur, 3)))

    if mono_16k is None:
        return raw_gaps

    active_gaps: List[Tuple[float, float]] = []
    for gs, ge in raw_gaps:
        active_gaps.extend(
            _split_active_subranges(mono_16k, gs, ge, min_gap_sec=min_gap, rms_threshold=rms_threshold)
        )
    return active_gaps


def parse_sensevoice_output(raw_text: str) -> str:
    """SenseVoice の特殊タグを日本語イベント表記＋本文へ整形する。"""
    txt = str(raw_text or "").strip()
    if not txt:
        return ""
    events: List[str] = []
    for tag in _SPECIAL_TAG_RE.findall(txt):
        key = tag.strip().lower()
        if key == "nospeech":
            return ""
        mapped = _SENSEVOICE_EVENT_MAP.get(key)
        if mapped and mapped not in events:
            events.append(mapped)
    body = _SPECIAL_TAG_RE.sub("", txt).strip()
    parts = [p for p in (" ".join(events).strip(), body) if p]
    return " ".join(parts).strip()


def _clean_audio_llm_output(raw_text: str) -> str:
    txt = str(raw_text or "").strip()
    if not txt:
        return ""
    first_line = txt.splitlines()[0].strip()
    if not first_line:
        return ""
    norm = re.sub(r"[。.!！?？\"'「」`]", "", first_line).strip().upper()
    if norm in ("NONE", "N/A", "SILENCE", "NO SPEECH", "なし", "無音", "該当なし"):
        return ""
    if len(first_line) >= 2 and ((first_line[0] == '"' and first_line[-1] == '"') or (first_line[0] == "「" and first_line[-1] == "」")):
        first_line = first_line[1:-1].strip()
    return first_line


def _infer_gap_sensevoice(model: Any, slice_16k: np.ndarray) -> str:
    res = model.generate(input=slice_16k, language="auto", use_itn=True)
    if not res:
        return ""
    first = res[0] if isinstance(res, list) else res
    raw = str(first.get("text", "")) if isinstance(first, dict) else str(first)
    return parse_sensevoice_output(raw)


def _infer_gap_audio_llm(model: Any, processor: Any, device: str, slice_16k: np.ndarray) -> str:
    conversation = [
        {
            "role": "user",
            "content": [
                {"type": "audio", "audio": slice_16k},
                {"type": "text", "text": _AUDIO_LLM_PROMPT},
            ],
        }
    ]
    text_prompt = processor.apply_chat_template(conversation, add_generation_prompt=True, tokenize=False)
    inputs = processor(
        text=text_prompt,
        audios=[slice_16k],
        sampling_rate=TARGET_AUX_SR,
        return_tensors="pt",
        padding=True,
    )
    inputs = {k: (v.to(device) if hasattr(v, "to") else v) for k, v in inputs.items()}
    with torch.no_grad():
        generated = model.generate(**inputs, max_new_tokens=64, do_sample=False)
    prompt_len = int(inputs["input_ids"].shape[1]) if "input_ids" in inputs else 0
    gen_ids = generated[:, prompt_len:] if prompt_len > 0 else generated
    decoded = processor.batch_decode(gen_ids, skip_special_tokens=True, clean_up_tokenization_spaces=False)
    return _clean_audio_llm_output(decoded[0] if decoded else "")


def merge_aux_segments(
    base_segments: List[Dict[str, Any]],
    aux_segments: List[Dict[str, Any]],
    add_tag_prefix: bool = True,
) -> Tuple[List[Dict[str, Any]], int]:
    """
    既存 Whisper セグメントを一切破壊せず、補完セグメントを時系列順で安全に挿入する。
    """
    merged: List[Dict[str, Any]] = []
    for s in base_segments or []:
        txt = str(s.get("text", "")).strip()
        if not txt:
            continue
        merged.append({
            "start": round(max(0.0, float(s.get("start", 0.0) or 0.0)), 3),
            "end": round(max(0.0, float(s.get("end", 0.0) or 0.0)), 3),
            "text": txt,
            "_order": 0,
        })

    added = 0
    for a in aux_segments or []:
        txt = str(a.get("text", "")).strip()
        if not txt:
            continue
        if add_tag_prefix and not txt.startswith("["):
            txt = f"[補完] {txt}"
        st = round(max(0.0, float(a.get("start", 0.0) or 0.0)), 3)
        ed = round(max(st, float(a.get("end", st) or st)), 3)
        merged.append({
            "start": st,
            "end": ed,
            "text": txt,
            "_order": 1,
        })
        added += 1

    merged.sort(key=lambda x: (x["start"], x["_order"], x["end"]))
    cleaned = [{"start": x["start"], "end": x["end"], "text": x["text"]} for x in merged]
    return cleaned, added


def supplement_segments_with_aux(
    wav_path: Path,
    base_segments: List[Dict[str, Any]],
    model_id: str,
    vram_mode: str = "auto",
    min_gap_sec: float = 0.4,
    add_tag_prefix: bool = True,
    progress_cb: Optional[Callable[[str, int], None]] = None,
) -> Dict[str, Any]:
    """
    Whisper 結果の空白区間を抽出し、選択された非言語音補完モデルで補完してマージ結果を返す。
    """
    target_id = (model_id or "off").strip()
    if not target_id or target_id.lower() == "off":
        return {
            "segments": list(base_segments or []),
            "added_count": 0,
            "gap_count": 0,
            "engine": "off",
            "model_id": "off",
            "device_used": "-",
        }

    if not wav_path.exists():
        raise FileNotFoundError(f"補完対象の音声ファイルが見つかりません: {wav_path}")

    if progress_cb:
        progress_cb("非言語音補完: 空白区間を解析中...", 91)

    audio_raw, sr = sf.read(str(wav_path), dtype="float32", always_2d=False)
    mono_16k = _to_mono_16k(np.asarray(audio_raw, dtype=np.float32), int(sr))
    total_dur = float(mono_16k.shape[0]) / float(TARGET_AUX_SR) if mono_16k.size > 0 else 0.0

    gaps = find_speech_gaps(
        segments=base_segments,
        total_duration=total_dur,
        min_gap_sec=min_gap_sec,
        mono_16k=mono_16k,
    )
    if not gaps:
        return {
            "segments": list(base_segments or []),
            "added_count": 0,
            "gap_count": 0,
            "engine": "skipped_no_gaps",
            "model_id": target_id,
            "device_used": "-",
        }

    if progress_cb:
        progress_cb(f"非言語音補完モデル準備中 ({len(gaps)} 区間)...", 92)

    try:
        eng_info = _load_asr_aux_engine(model_id=target_id, vram_mode=vram_mode)
    except RuntimeError as gpu_err:
        msg = str(gpu_err)
        if torch.cuda.is_available() and "setup_asr_aux.bat" not in msg:
            unload_asr_aux_model()
            eng_info = _load_asr_aux_engine(model_id=target_id, vram_mode=vram_mode, force_device="cpu")
        else:
            raise

    def _run_gaps(info: Dict[str, Any]) -> List[Dict[str, Any]]:
        found: List[Dict[str, Any]] = []
        total_g = len(gaps)
        for idx, (gs, ge) in enumerate(gaps, start=1):
            i0 = max(0, int(round(gs * TARGET_AUX_SR)))
            i1 = min(mono_16k.shape[0], int(round(ge * TARGET_AUX_SR)))
            if i1 <= i0:
                continue
            slice_16k = mono_16k[i0:i1]
            if info["engine"] == "sensevoice":
                txt = _infer_gap_sensevoice(info["model"], slice_16k)
            else:
                txt = _infer_gap_audio_llm(info["model"], info["processor"], info["device"], slice_16k)
            if txt:
                found.append({"start": gs, "end": ge, "text": txt})
            if progress_cb:
                pct = min(98, 92 + int(6 * (idx / max(1, total_g))))
                progress_cb(f"非言語音補完中 ({idx} / {total_g} 区間)...", pct)
        return found

    try:
        aux_hits = _run_gaps(eng_info)
    except RuntimeError as rt_err:
        if eng_info.get("device") == "cpu":
            raise
        print(f"[AsrAux Warning] GPU補完エラーのためCPUへ自動切替します: {rt_err}")
        unload_asr_aux_model()
        eng_info = _load_asr_aux_engine(model_id=target_id, vram_mode=vram_mode, force_device="cpu")
        aux_hits = _run_gaps(eng_info)

    merged, added_count = merge_aux_segments(base_segments, aux_hits, add_tag_prefix=add_tag_prefix)
    return {
        "segments": merged,
        "added_count": added_count,
        "gap_count": len(gaps),
        "engine": eng_info["engine"],
        "model_id": eng_info["model_id"],
        "device_used": eng_info["device"],
    }
