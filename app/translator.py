"""
完全ローカル日本語翻訳エンジン (app/translator.py)
・外部商用API・Ollama不要（ctranslate2 + tokenizers による NLLB-200 等、および任意依存 llama-cpp-python による .gguf）
・絶対ルール：自動ダウンロード禁止（ローカル取得済みモデルのみロード）
・VRAM動的メモリ管理（auto / swap / resident）＋ OOM 時 CPU 自動フォールバック
・タイムスタンプ厳密保持（原文セグメントの start / end を維持）
"""

from __future__ import annotations

import gc
import json
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import torch

from app.model_registry import (
    TRANSLATOR_CATALOG_PATH,
    _find_installed_repo_dir,
    _load_json_catalog,
    _repo_to_hf_cache_dirname,
    _resolve_hf_cache_snapshot,
    _safe_local_dirname,
    get_gpu_vram_info,
    validate_gguf_file,
    validate_translator_ct2_dir,
)
from app.paths import TRANSLATOR_MODELS_DIR, ensure_directories
from app.transcriber import format_display_time, format_srt_time, unload_transcriber_model

_TRANSLATOR_INSTANCE: Optional[Dict[str, Any]] = None

NLLB_LANG_MAP: Dict[str, str] = {
    "ja": "jpn_Jpan",
    "en": "eng_Latn",
    "zh": "zho_Hans",
    "zh-cn": "zho_Hans",
    "zh-tw": "zho_Hant",
    "ko": "kor_Hang",
    "es": "spa_Latn",
    "fr": "fra_Latn",
    "de": "deu_Latn",
    "ru": "rus_Cyrl",
    "pt": "por_Latn",
    "it": "ita_Latn",
    "th": "tha_Thai",
    "vi": "vie_Latn",
    "id": "ind_Latn",
    "ar": "arb_Arab",
    "hi": "hin_Deva",
}


def should_swap_memory(vram_mode: str = "auto") -> bool:
    """Whisper と翻訳モデルの切替時に VRAM を自動スワップすべきか判定する。"""
    mode = (vram_mode or "auto").strip().lower()
    if mode == "swap":
        return True
    if mode == "resident":
        return False
    info = get_gpu_vram_info()
    if not info.get("cuda_available"):
        return True
    return float(info.get("vram_gb", 0.0)) < 12.0


def unload_translator_model() -> None:
    """VRAM/メモリ解放用にロード済み翻訳モデルをアンロードする。"""
    global _TRANSLATOR_INSTANCE
    if _TRANSLATOR_INSTANCE is None:
        return
    _TRANSLATOR_INSTANCE = None
    gc.collect()
    if torch.cuda.is_available():
        try:
            torch.cuda.empty_cache()
        except Exception:
            pass


def resolve_local_translator_model(model_id: str) -> Tuple[Path, str, str]:
    """
    指定 model_id をオフライン専用で解決する。
    戻り値: (local_path, engine['ctranslate2'|'gguf'], resolved_id)
    未取得の場合は絶対にダウンロードせず FileNotFoundError を送出する。
    """
    ensure_directories()
    target_id = (model_id or "nllb-200-600m").strip()

    catalog = _load_json_catalog(TRANSLATOR_CATALOG_PATH, "translator")
    for entry in catalog:
        if entry.get("id") == target_id or entry.get("repo_id") == target_id:
            eng = str(entry.get("engine", "ctranslate2"))
            repo_id = str(entry.get("repo_id", ""))
            fname = entry.get("filename")
            if eng == "gguf" and fname:
                cand = TRANSLATOR_MODELS_DIR / str(fname)
                if cand.is_file():
                    ok, reason = validate_gguf_file(cand)
                    if ok:
                        return cand, "gguf", str(entry.get("id", target_id))
                    raise FileNotFoundError(f"翻訳モデル「{fname}」は非対応または破損しています: {reason}")
            else:
                found = _find_installed_repo_dir(TRANSLATOR_MODELS_DIR, repo_id, validate_translator_ct2_dir)
                if found:
                    return found, "ctranslate2", str(entry.get("id", target_id))
            raise FileNotFoundError(
                f"選択された翻訳モデル「{entry.get('name', target_id)}」は未取得です。"
                "「📖 ガイド・🔎 検索」から明示的にダウンロードするか、models/translator/ へ手動配置してください。"
            )

    stripped = target_id[6:] if target_id.startswith("local:") else target_id
    cand_file = TRANSLATOR_MODELS_DIR / stripped
    if cand_file.is_file():
        if cand_file.suffix.lower() == ".gguf":
            ok, reason = validate_gguf_file(cand_file)
            if ok:
                return cand_file, "gguf", target_id
            raise FileNotFoundError(f"ローカルGGUF「{stripped}」は非対応または破損しています: {reason}")
        raise FileNotFoundError(f"ローカルファイル「{stripped}」は未対応形式です（.gguf または CT2 フォルダを配置してください）。")

    for cand in (
        TRANSLATOR_MODELS_DIR / stripped,
        TRANSLATOR_MODELS_DIR / _repo_to_hf_cache_dirname(stripped),
        TRANSLATOR_MODELS_DIR / _safe_local_dirname(stripped),
    ):
        if cand.is_dir():
            snap = _resolve_hf_cache_snapshot(cand) if cand.name.startswith("models--") else cand
            if snap:
                ok, reason = validate_translator_ct2_dir(snap)
                if ok:
                    return snap, "ctranslate2", target_id
                raise FileNotFoundError(f"ローカル翻訳フォルダ「{stripped}」は非対応または破損しています: {reason}")

    raise FileNotFoundError(
        f"翻訳モデル「{target_id}」はローカルに存在しません。"
        "自動ダウンロードは無効化されています。「📖 ガイド・🔎 検索」から取得するか、models/translator/ へ配置してください。"
    )


def _load_translator_engine(
    model_id: str,
    vram_mode: str = "auto",
    force_device: Optional[str] = None,
) -> Dict[str, Any]:
    global _TRANSLATOR_INSTANCE
    model_path, engine, resolved_id = resolve_local_translator_model(model_id)
    device = force_device or ("cuda" if torch.cuda.is_available() else "cpu")

    if (
        _TRANSLATOR_INSTANCE is not None
        and force_device is None
        and _TRANSLATOR_INSTANCE.get("model_path") == str(model_path)
        and _TRANSLATOR_INSTANCE.get("engine") == engine
    ):
        return _TRANSLATOR_INSTANCE

    # 切替時に既存翻訳モデルを解放
    if _TRANSLATOR_INSTANCE is not None:
        unload_translator_model()

    # 省メモリモードまたは VRAM 12GB 未満なら Whisper モデルを先に解放
    if should_swap_memory(vram_mode):
        unload_transcriber_model()

    if engine == "ctranslate2":
        import ctranslate2  # type: ignore
        from tokenizers import Tokenizer  # type: ignore

        tok_path = model_path / "tokenizer.json"
        if not tok_path.is_file():
            raise FileNotFoundError(f"tokenizer.json が見つかりません: {model_path}")

        tokenizer = Tokenizer.from_file(str(tok_path))
        ct_device = "cuda" if (device == "cuda" and ctranslate2.get_cuda_device_count() > 0) else "cpu"
        translator = ctranslate2.Translator(
            str(model_path),
            device=ct_device,
            compute_type="default" if ct_device == "cuda" else "int8",
        )
        _TRANSLATOR_INSTANCE = {
            "engine": "ctranslate2",
            "model": translator,
            "tokenizer": tokenizer,
            "device": ct_device,
            "model_id": resolved_id,
            "model_path": str(model_path),
        }
        return _TRANSLATOR_INSTANCE

    # GGUF エンジン（任意依存 llama-cpp-python）
    try:
        from llama_cpp import Llama  # type: ignore
    except ImportError as e:
        raise RuntimeError(
            "`.gguf` 形式の翻訳モデルを実行するには任意パッケージ `llama-cpp-python` が必要です。"
            "フォルダ直下の `setup_gguf.bat` を実行して導入するか、追加パッケージ不要の `NLLB-200-distilled-600M`（CT2 INT8）をお選びください。"
        ) from e

    n_gpu_layers = -1 if device == "cuda" else 0
    llm = Llama(
        model_path=str(model_path),
        n_ctx=2048,
        n_gpu_layers=n_gpu_layers,
        verbose=False,
    )
    _TRANSLATOR_INSTANCE = {
        "engine": "gguf",
        "model": llm,
        "device": device,
        "model_id": resolved_id,
        "model_path": str(model_path),
    }
    return _TRANSLATOR_INSTANCE


def _resolve_nllb_src_lang(source_lang: str, tokenizer: Any) -> str:
    key = (source_lang or "en").strip().lower()
    if key == "auto" or not key:
        key = "en"
    code = NLLB_LANG_MAP.get(key) or NLLB_LANG_MAP.get(key.split("-")[0]) or "eng_Latn"
    if tokenizer.token_to_id(code) is None:
        return "eng_Latn"
    return code


def _translate_single_ct2(
    translator: Any,
    tokenizer: Any,
    text: str,
    src_code: str,
    tgt_code: str,
) -> str:
    cleaned = text.strip()
    if not cleaned:
        return ""
    enc = tokenizer.encode(cleaned, add_special_tokens=False)
    src_tokens = [src_code] + [t for t in enc.tokens if t not in ("</s>", "<unk>")] + ["</s>"]
    res = translator.translate_batch(
        [src_tokens],
        target_prefix=[[tgt_code]],
        beam_size=4,
        max_decoding_length=256,
    )
    out_tokens = list(res[0].hypotheses[0]) if res and res[0].hypotheses else []
    if out_tokens and out_tokens[0] == tgt_code:
        out_tokens = out_tokens[1:]
    out_ids = [tokenizer.token_to_id(t) for t in out_tokens]
    out_ids = [i for i in out_ids if i is not None]
    return str(tokenizer.decode(out_ids, skip_special_tokens=True)).strip()


DEFAULT_GGUF_SYSTEM_PROMPT = (
    "あなたはプロの動画字幕翻訳者です。"
    "与えられた原文の意味・感情・口語・俗語・強い表現も省略や検閲をせず、"
    "自然で忠実な日本語字幕訳のみを出力してください。"
    "解説・注釈・前置き・『日本語訳:』『答案:』『答え:』『解説:』などのラベル・繰り返しは一切出力しないでください。"
)


def _clean_gguf_output(raw_text: str) -> str:
    """GGUF出力から不要なラベルや解説行を除去して字幕訳へ整形する。"""
    import re

    txt = (raw_text or "").strip()
    if not txt:
        return ""
    lines: List[str] = []
    for line in txt.splitlines():
        s = line.strip()
        if not s:
            if lines:
                break
            continue
        if re.match(r"^(解説|注釈|説明|Note|Explanation|答案|答え|翻訳結果|原文)\s*[:：]", s, re.IGNORECASE):
            if lines:
                break
            continue
        s = re.sub(r"^(日本語訳|翻訳|訳文|訳|Translation)\s*[:：]\s*", "", s, flags=re.IGNORECASE).strip()
        if s:
            lines.append(s)
    result = " ".join(lines).strip()
    if len(result) >= 2 and ((result[0] == '"' and result[-1] == '"') or (result[0] == "「" and result[-1] == "」")):
        result = result[1:-1].strip()
    return result


def _translate_single_gguf(
    llm: Any,
    text: str,
    system_prompt: Optional[str] = None,
    temperature: float = 0.1,
    repeat_penalty: float = 1.15,
    max_tokens: int = 256,
) -> str:
    cleaned = text.strip()
    if not cleaned:
        return ""
    sys_p = (system_prompt or "").strip() or DEFAULT_GGUF_SYSTEM_PROMPT
    temp = max(0.0, min(1.5, float(temperature)))
    rep = max(1.0, min(2.0, float(repeat_penalty)))
    mtok = max(32, min(1024, int(max_tokens)))

    # 1. Instructモデル対応: チャットテンプレートを自動適用して停止トークンで正確に止める
    try:
        out = llm.create_chat_completion(
            messages=[
                {"role": "system", "content": sys_p},
                {"role": "user", "content": f"次のセリフを日本語に翻訳してください（訳文のみ出力）：\n{cleaned}"},
            ],
            max_tokens=mtok,
            temperature=temp,
            repeat_penalty=rep,
        )
        choice = (out.get("choices") or [{}])[0]
        msg = choice.get("message") or {}
        raw = str(msg.get("content", "")).strip()
        return _clean_gguf_output(raw)
    except Exception:
        pass

    # 2. フォールバック: チャット非対応の素のcompletionモデル向け
    prompt = f"{sys_p}\n\n原文: {cleaned}\n日本語訳:"
    out = llm(
        prompt,
        max_tokens=mtok,
        temperature=temp,
        repeat_penalty=rep,
        stop=["\n\n", "\n原文:", "\n解説:", "\n答案:", "\n答え:", "\n翻訳結果:"],
    )
    choice = (out.get("choices") or [{}])[0]
    return _clean_gguf_output(str(choice.get("text", "")))


def segments_to_text_ja(segments: List[Dict[str, Any]], use_timestamps: bool = True) -> str:
    lines: List[str] = []
    for seg in segments:
        txt = str(seg.get("text", "")).strip()
        if not txt:
            continue
        if use_timestamps:
            st = format_display_time(seg.get("start", 0.0))
            ed = format_display_time(seg.get("end", 0.0))
            lines.append(f"[{st} --> {ed}] {txt}")
        else:
            lines.append(txt)
    return "\n".join(lines)


def segments_to_srt_ja(segments: List[Dict[str, Any]]) -> str:
    blocks: List[str] = []
    idx = 1
    for seg in segments:
        txt = str(seg.get("text", "")).strip()
        if not txt:
            continue
        st = format_srt_time(seg.get("start", 0.0))
        ed = format_srt_time(seg.get("end", 0.0))
        blocks.append(f"{idx}\n{st} --> {ed}\n{txt}")
        idx += 1
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def segments_to_bilingual_srt(
    orig_segments: List[Dict[str, Any]],
    ja_segments: List[Dict[str, Any]],
) -> str:
    """上段: 原文 / 下段: 日本語訳 の2段SRT字幕を生成する。"""
    blocks: List[str] = []
    count = max(len(orig_segments), len(ja_segments))
    idx = 1
    for i in range(count):
        orig = orig_segments[i] if i < len(orig_segments) else None
        ja = ja_segments[i] if i < len(ja_segments) else None
        base = ja or orig
        if not base:
            continue
        orig_txt = str((orig or {}).get("text", "")).strip()
        ja_txt = str((ja or {}).get("text", "")).strip()
        if not orig_txt and not ja_txt:
            continue
        lines = [x for x in (orig_txt, ja_txt) if x]
        st = format_srt_time(base.get("start", 0.0))
        ed = format_srt_time(base.get("end", 0.0))
        blocks.append(f"{idx}\n{st} --> {ed}\n" + "\n".join(lines))
        idx += 1
    return "\n\n".join(blocks) + ("\n" if blocks else "")


def translate_segments(
    segments: List[Dict[str, Any]],
    source_lang: str = "en",
    model_id: str = "nllb-200-600m",
    vram_mode: str = "auto",
    use_timestamps: bool = True,
    gguf_system_prompt: Optional[str] = None,
    gguf_temperature: float = 0.1,
    gguf_repeat_penalty: float = 1.15,
    gguf_max_tokens: int = 256,
    progress_cb: Optional[Callable[[str, int], None]] = None,
) -> Dict[str, Any]:
    """
    原文セグメント配列をタイムスタンプ厳密保持で日本語翻訳する。
    """
    clean_segs: List[Dict[str, Any]] = []
    for s in segments or []:
        txt = str(s.get("text", "")).strip()
        if not txt:
            continue
        st = max(0.0, float(s.get("start", 0.0) or 0.0))
        ed = max(st, float(s.get("end", st) or st))
        clean_segs.append({"start": round(st, 3), "end": round(ed, 3), "text": txt})

    if not clean_segs:
        raise ValueError("翻訳対象の原文テキストが空です。")

    if progress_cb:
        progress_cb("翻訳モデル準備中...", 5)

    try:
        eng_info = _load_translator_engine(model_id=model_id, vram_mode=vram_mode)
    except RuntimeError as gpu_err:
        if torch.cuda.is_available() and "llama-cpp-python" not in str(gpu_err):
            unload_translator_model()
            eng_info = _load_translator_engine(model_id=model_id, vram_mode=vram_mode, force_device="cpu")
        else:
            raise

    def _run_all(info: Dict[str, Any]) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        total = len(clean_segs)
        if info["engine"] == "ctranslate2":
            tok = info["tokenizer"]
            tr = info["model"]
            src_code = _resolve_nllb_src_lang(source_lang, tok)
            tgt_code = "jpn_Jpan"
            for i, seg in enumerate(clean_segs, start=1):
                ja_txt = _translate_single_ct2(tr, tok, seg["text"], src_code, tgt_code)
                out.append({"start": seg["start"], "end": seg["end"], "text": ja_txt})
                if progress_cb:
                    pct = min(94, 10 + int(84 * (i / total)))
                    progress_cb(f"{i} / {total} セグメント翻訳中 ({info['device']})...", pct)
        else:
            llm = info["model"]
            for i, seg in enumerate(clean_segs, start=1):
                ja_txt = _translate_single_gguf(
                    llm,
                    seg["text"],
                    system_prompt=gguf_system_prompt,
                    temperature=gguf_temperature,
                    repeat_penalty=gguf_repeat_penalty,
                    max_tokens=gguf_max_tokens,
                )
                out.append({"start": seg["start"], "end": seg["end"], "text": ja_txt})
                if progress_cb:
                    pct = min(94, 10 + int(84 * (i / total)))
                    progress_cb(f"{i} / {total} セグメント翻訳中 (GGUF/{info['device']})...", pct)
        return out

    try:
        ja_segs = _run_all(eng_info)
    except RuntimeError as rt_err:
        if eng_info.get("device") == "cpu":
            raise
        print(f"[Translator Warning] GPU翻訳エラーのためCPUへ自動切替します: {rt_err}")
        unload_translator_model()
        eng_info = _load_translator_engine(model_id=model_id, vram_mode=vram_mode, force_device="cpu")
        ja_segs = _run_all(eng_info)

    if progress_cb:
        progress_cb("翻訳字幕整形中...", 96)

    plain_ja = segments_to_text_ja(ja_segs, use_timestamps=False)
    ts_ja = segments_to_text_ja(ja_segs, use_timestamps=True)
    srt_ja = segments_to_srt_ja(ja_segs)
    srt_bi = segments_to_bilingual_srt(clean_segs, ja_segs)

    if progress_cb:
        progress_cb("完了", 100)

    return {
        "engine": eng_info["engine"],
        "device_used": eng_info["device"],
        "model_id": eng_info["model_id"],
        "source_lang": source_lang,
        "translated_segments": ja_segs,
        "text_ja": ts_ja if use_timestamps else plain_ja,
        "plain_text_ja": plain_ja,
        "timestamp_text_ja": ts_ja,
        "srt_text_ja": srt_ja,
        "srt_text_bilingual": srt_bi,
    }
