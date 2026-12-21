"""
統一モデル管理基盤モジュール (app/model_registry.py)
・3層モデル管理（外部JSONカタログ / 無料 Hugging Face Hub 検索 / ローカル手動配置スキャン）
・絶対ルール：勝手なダウンロード禁止（明示確認フラグ confirmed=True のみ DL 実行）
・形式検証による非対応モデルのグレーアウト保護（disabled + 理由表示）
・GPU VRAM 自動診断と推奨サイズ・適合バッジ判定
"""

from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import torch

from app.paths import (
    ASR_AUX_MODELS_DIR,
    EXTERNAL_LOCAL_WHISPER_DIR,
    FASTER_WHISPER_MODELS_DIR,
    TRANSLATOR_MODELS_DIR,
    ensure_directories,
)

APP_DIR: Path = Path(__file__).resolve().parent
ASR_CATALOG_PATH: Path = APP_DIR / "asr_models.json"
TRANSLATOR_CATALOG_PATH: Path = APP_DIR / "translator_models.json"

SUPPORTED_ASR_AUX_MODEL_TYPES = {
    "qwen2_audio",
    "sensevoice",
    "sense_voice",
}

CATEGORY_DIRS: Dict[str, Path] = {
    "whisper": FASTER_WHISPER_MODELS_DIR,
    "asr_aux": ASR_AUX_MODELS_DIR,
    "translator": TRANSLATOR_MODELS_DIR,
}

CATEGORY_LABELS: Dict[str, str] = {
    "whisper": "文字起こし (Whisper CT2)",
    "asr_aux": "非言語音補完 / 音声LLM",
    "translator": "翻訳・校正 (CT2 / GGUF)",
}


def get_gpu_vram_info() -> Dict[str, Any]:
    """搭載GPUのVRAM総容量と推奨ファイル容量目安を返す。"""
    cuda_ok = torch.cuda.is_available()
    if not cuda_ok:
        return {
            "cuda_available": False,
            "gpu_name": "CPU Mode",
            "vram_gb": 0.0,
            "recommended_translator_max_gb": 1.5,
            "recommended_tier": "4GB以下 / CPU",
            "memory_strategy": "cpu",
            "recommended_asr_note": "Whisper small / medium 推奨（large-v3-turbo も動作するが低速）",
            "recommended_guide": "推奨ファイル容量目安: 0.6 GB 〜 1.5 GB 以下（NLLB-200 600M 等）",
        }

    props = torch.cuda.get_device_properties(0)
    gpu_name = str(torch.cuda.get_device_name(0))
    vram_gb = round(float(props.total_memory) / (1024 ** 3), 2)

    if vram_gb >= 15.0:
        max_gb = 16.0
        tier = "16GB〜24GB 以上"
        strategy = "resident"
        asr_note = "Whisper large-v3 / large-v3-turbo 余裕（音声LLM 補完も快適）"
    elif vram_gb >= 11.0:
        max_gb = 8.5
        tier = "12GB"
        strategy = "resident"
        asr_note = "Whisper large-v3 / large-v3-turbo 快適（7B 以下なら同時常駐可）"
    elif vram_gb >= 7.0:
        max_gb = 5.2
        tier = "8GB"
        strategy = "swap"
        asr_note = "Whisper large-v3-turbo 推奨（自動スワップで快適動作）"
    elif vram_gb >= 5.0:
        max_gb = 2.8
        tier = "6GB"
        strategy = "swap"
        asr_note = "Whisper large-v3-turbo 推奨（自動スワップでフルGPU動作）"
    else:
        max_gb = 1.5
        tier = "4GB以下"
        strategy = "swap"
        asr_note = "Whisper small / medium 推奨"

    return {
        "cuda_available": True,
        "gpu_name": gpu_name,
        "vram_gb": vram_gb,
        "recommended_translator_max_gb": max_gb,
        "recommended_tier": tier,
        "memory_strategy": strategy,
        "recommended_asr_note": asr_note,
        "recommended_guide": (
            f"検出 GPU: {gpu_name} ({vram_gb:.1f} GB) → "
            f"推奨モデル容量の目安: 0.6 GB 〜 {max_gb:.1f} GB 以下"
        ),
    }


def evaluate_vram_fit(size_gb: float, vram_info: Dict[str, Any]) -> Dict[str, str]:
    """ファイル容量（GB）とPCのVRAM情報から適合バッジを判定する。"""
    sz = max(0.0, float(size_gb or 0.0))
    if sz <= 0.0:
        return {"code": "unknown", "label": "容量不明"}

    vram_gb = float(vram_info.get("vram_gb", 0.0))
    max_gb = float(vram_info.get("recommended_translator_max_gb", 1.5))
    if not vram_info.get("cuda_available"):
        if sz <= 1.5:
            return {"code": "recommended", "label": "★サイズ推奨 (CPU可)"}
        return {"code": "too_large", "label": "CPU低速注意"}

    if sz <= max_gb:
        return {"code": "recommended", "label": "★サイズ推奨"}
    if sz <= max(max_gb * 1.65, vram_gb * 0.92):
        return {"code": "cpu_offload", "label": "一部CPU併用"}
    return {"code": "too_large", "label": "VRAM超過注意"}


def _load_json_catalog(path: Path, section: str) -> List[Dict[str, Any]]:
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        items = data.get(section, []) if isinstance(data, dict) else []
        return [x for x in items if isinstance(x, dict)]
    except Exception as e:
        print(f"[ModelRegistry Warning] カタログ読み込み失敗 ({path}): {e}")
        return []


def _dir_size_bytes(target: Path) -> int:
    total = 0
    try:
        if target.is_file():
            return int(target.stat().st_size)
        if not target.exists():
            return 0
        for root, _dirs, files in os.walk(target):
            for fn in files:
                fp = Path(root) / fn
                try:
                    total += int(fp.stat().st_size)
                except OSError:
                    pass
    except OSError:
        return 0
    return total


def _dir_size_gb(target: Path) -> float:
    return round(_dir_size_bytes(target) / (1024 ** 3), 2)


def _repo_to_hf_cache_dirname(repo_id: str) -> str:
    return "models--" + repo_id.strip().replace("/", "--")


def _safe_local_dirname(repo_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "--", repo_id.strip()).strip("-")


def _resolve_hf_cache_snapshot(cache_model_dir: Path) -> Optional[Path]:
    """models--owner--repo 形式から最新 snapshot ディレクトリを返す。"""
    snapshots_dir = cache_model_dir / "snapshots"
    if not snapshots_dir.is_dir():
        return None
    refs_main = cache_model_dir / "refs" / "main"
    if refs_main.is_file():
        rev = refs_main.read_text(encoding="utf-8", errors="ignore").strip()
        if rev:
            cand = snapshots_dir / rev
            if cand.is_dir():
                return cand
    snaps = [p for p in snapshots_dir.iterdir() if p.is_dir()]
    if not snaps:
        return None
    snaps.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return snaps[0]


def validate_whisper_ct2_dir(folder: Path) -> Tuple[bool, str]:
    """faster-whisper (CTranslate2) フォルダ構成を検証する。"""
    if not folder.is_dir():
        return False, "フォルダが存在しません"
    model_bin = folder / "model.bin"
    config_json = folder / "config.json"
    if not model_bin.is_file() or model_bin.stat().st_size < 1024:
        return False, "model.bin が不足または破損しています"
    if not config_json.is_file():
        return False, "config.json が見つかりません"
    return True, "CTranslate2 Whisper 形式"


def validate_translator_ct2_dir(folder: Path) -> Tuple[bool, str]:
    """CTranslate2 翻訳モデルフォルダ構成を検証する。"""
    if not folder.is_dir():
        return False, "フォルダが存在しません"
    model_bin = folder / "model.bin"
    config_json = folder / "config.json"
    if not model_bin.is_file() or model_bin.stat().st_size < 1024:
        return False, "model.bin が不足または破損しています"
    if not config_json.is_file():
        return False, "config.json が見つかりません"
    vocab_names = (
        "shared_vocabulary.txt",
        "sentencepiece.bpe.model",
        "source_vocabulary.json",
        "target_vocabulary.json",
        "tokenizer.json",
    )
    if not any((folder / n).is_file() for n in vocab_names):
        return False, "語彙/トークナイザーファイルが見つかりません"
    return True, "CTranslate2 翻訳形式"


_AUX_GGUF_KEYWORDS = (
    "mmproj",
    "imatrix",
    "lora",
    "adapter",
    "projector",
    "vocoder",
    "audio-encoder",
    "mtp-",
)

_MIN_MAIN_GGUF_GB = 0.25


def _detect_aux_gguf_keyword(name: str) -> Optional[str]:
    lower = (name or "").lower()
    for kw in _AUX_GGUF_KEYWORDS:
        if kw in lower:
            return kw
    return None


def _is_split_gguf_filename(name: str) -> bool:
    return bool(re.search(r"-\d{5}-of-\d{5}\.gguf$", (name or "").lower()))


def validate_gguf_file(file_path: Path) -> Tuple[bool, str]:
    """GGUF ファイルの先頭マジックバイト・補助ファイル有無を確認する。"""
    if not file_path.is_file():
        return False, "ファイルが存在しません"
    aux_kw = _detect_aux_gguf_keyword(file_path.name)
    if aux_kw:
        return False, f"補助・差分ファイル（{aux_kw}）のため単体使用不可"
    if _is_split_gguf_filename(file_path.name):
        return False, "分割GGUFパート（全パート揃えて指定が必要）"
    if file_path.stat().st_size < 1024:
        return False, "ファイルサイズが小さすぎます（破損の可能性）"
    try:
        with open(file_path, "rb") as f:
            magic = f.read(4)
        if magic != b"GGUF":
            return False, "先頭識別子が GGUF ではありません（破損・別形式）"
        return True, "GGUF 形式"
    except OSError as e:
        return False, f"読み込みエラー: {e}"


def validate_asr_aux_dir(folder: Path) -> Tuple[bool, str]:
    """非言語音補完 / 音声LLM フォルダの対応構造（model_type等）を検証する。"""
    if not folder.is_dir():
        return False, "フォルダが存在しません"
    config_json = folder / "config.json"
    config_yaml = folder / "config.yaml"
    if config_json.is_file():
        try:
            cfg = json.loads(config_json.read_text(encoding="utf-8", errors="ignore"))
            mtype = str(cfg.get("model_type", "")).lower().strip()
            archs = " ".join(str(a).lower() for a in (cfg.get("architectures") or []))
            if mtype in SUPPORTED_ASR_AUX_MODEL_TYPES or "qwen2audio" in archs or "sensevoice" in archs:
                has_weights = any(folder.glob("*.safetensors")) or any(folder.glob("*.bin")) or any(folder.glob("*.pt"))
                if not has_weights:
                    return False, "モデル重みファイル（.safetensors / .bin / .pt）が不足しています"
                return True, f"対応構造 ({mtype or archs})"
            return False, f"未対応の model_type です ({mtype or '不明'})"
        except Exception as e:
            return False, f"config.json 解析エラー: {e}"
    if config_yaml.is_file():
        # SenseVoiceSmall (FunASR形式) は config.yaml + model.pt を持つ
        if (folder / "model.pt").is_file():
            txt = config_yaml.read_text(encoding="utf-8", errors="ignore").lower()
            if "sensevoice" in txt:
                return True, "SenseVoice 形式 (model.pt)"
        return False, "未対応の YAML モデル構成です"
    return False, "config.json / config.yaml が見つかりません"


def _find_installed_whisper_path(repo_id: str) -> Optional[Path]:
    """指定 repo_id が models/faster-whisper/ 配下に存在すれば実パスを返す。"""
    ensure_directories()
    # 1. HF キャッシュ形式
    cache_dir = FASTER_WHISPER_MODELS_DIR / _repo_to_hf_cache_dirname(repo_id)
    if cache_dir.is_dir():
        snap = _resolve_hf_cache_snapshot(cache_dir)
        if snap and validate_whisper_ct2_dir(snap)[0]:
            return snap
    # 2. 直置きフォルダ形式（safe_local_dirname または repo 名末尾）
    for name in (_safe_local_dirname(repo_id), repo_id.split("/")[-1]):
        cand = FASTER_WHISPER_MODELS_DIR / name
        if cand.is_dir() and validate_whisper_ct2_dir(cand)[0]:
            return cand
    return None


def _find_installed_repo_dir(base_dir: Path, repo_id: str, validator: Callable[[Path], Tuple[bool, str]]) -> Optional[Path]:
    ensure_directories()
    cache_dir = base_dir / _repo_to_hf_cache_dirname(repo_id)
    if cache_dir.is_dir():
        snap = _resolve_hf_cache_snapshot(cache_dir)
        if snap and validator(snap)[0]:
            return snap
    for name in (_safe_local_dirname(repo_id), repo_id.split("/")[-1]):
        cand = base_dir / name
        if cand.is_dir() and validator(cand)[0]:
            return cand
    return None


def resolve_local_whisper_model(model_id: str) -> Tuple[Path, str]:
    """
    指定 model_id またはローカルパスをオフライン専用で解決する。
    未取得の場合は絶対にダウンロードせず FileNotFoundError を送出する。
    """
    ensure_directories()
    target_id = (model_id or "large-v3-turbo").strip()

    # 1. 既存の外部ローカルモデル互換（large-v3-turbo 指定かつ存在する場合のみ）
    if target_id == "large-v3-turbo" and EXTERNAL_LOCAL_WHISPER_DIR.exists():
        if validate_whisper_ct2_dir(EXTERNAL_LOCAL_WHISPER_DIR)[0]:
            return EXTERNAL_LOCAL_WHISPER_DIR, "large-v3-turbo (external)"

    # 2. カタログ一致
    catalog = _load_json_catalog(ASR_CATALOG_PATH, "whisper")
    for entry in catalog:
        if entry.get("id") == target_id or entry.get("repo_id") == target_id:
            repo_id = str(entry.get("repo_id", ""))
            found = _find_installed_whisper_path(repo_id)
            if found:
                return found, str(entry.get("id", target_id))
            raise FileNotFoundError(
                f"選択された文字起こしモデル「{entry.get('name', target_id)}」は未取得です。"
                "「📖 ガイド・🔎 検索」から明示的にダウンロードするか、models/faster-whisper/ へ手動配置してください。"
            )

    # 3. ローカル直置き（local:<dirname> または <dirname>）
    stripped = target_id[6:] if target_id.startswith("local:") else target_id
    for cand in (
        FASTER_WHISPER_MODELS_DIR / stripped,
        FASTER_WHISPER_MODELS_DIR / _repo_to_hf_cache_dirname(stripped),
        FASTER_WHISPER_MODELS_DIR / _safe_local_dirname(stripped),
    ):
        if cand.is_dir():
            snap = _resolve_hf_cache_snapshot(cand) if cand.name.startswith("models--") else cand
            if snap:
                ok, reason = validate_whisper_ct2_dir(snap)
                if ok:
                    return snap, target_id
                raise FileNotFoundError(f"選択されたローカルモデル「{stripped}」は非対応または破損しています: {reason}")

    raise FileNotFoundError(
        f"文字起こしモデル「{target_id}」はローカルに存在しません。"
        "自動ダウンロードは無効化されています。「📖 ガイド・🔎 検索」から取得するか、models/faster-whisper/ へ配置してください。"
    )


def _list_category_models(category: str, vram_info: Dict[str, Any]) -> List[Dict[str, Any]]:
    ensure_directories()
    items: List[Dict[str, Any]] = []
    seen_paths: set[str] = set()
    base_dir = CATEGORY_DIRS[category]

    if category == "whisper":
        catalog = _load_json_catalog(ASR_CATALOG_PATH, "whisper")
        # 外部既存ローカル large-v3-turbo がある場合は先頭カタログ項目に反映
        for entry in catalog:
            repo_id = str(entry.get("repo_id", ""))
            found = _find_installed_whisper_path(repo_id)
            if not found and entry.get("id") == "large-v3-turbo" and EXTERNAL_LOCAL_WHISPER_DIR.exists():
                if validate_whisper_ct2_dir(EXTERNAL_LOCAL_WHISPER_DIR)[0]:
                    found = EXTERNAL_LOCAL_WHISPER_DIR
            size_gb = _dir_size_gb(found) if found else float(entry.get("approx_size_gb", 0.0))
            if found:
                seen_paths.add(str(found.resolve()))
                if found.parent.name == "snapshots":
                    seen_paths.add(str(found.parent.parent.resolve()))
            items.append({
                "id": str(entry.get("id", repo_id)),
                "name": str(entry.get("name", repo_id)),
                "category": "whisper",
                "engine": str(entry.get("engine", "faster-whisper")),
                "source": "catalog",
                "repo_id": repo_id,
                "filename": None,
                "status": "installed" if found else "available",
                "selectable": bool(found),
                "reason": "取得済み・使用可能" if found else "未取得（自動DL無効・「ガイド・検索」から取得可）",
                "local_path": str(found) if found else None,
                "size_gb": size_gb,
                "vram_fit": evaluate_vram_fit(size_gb, vram_info),
                "description": str(entry.get("description", "")),
            })

        # 手動配置スキャン（models/faster-whisper 配下）
        for child in sorted(base_dir.iterdir(), key=lambda p: p.name.lower()):
            if child.name.startswith(".") or child.name == "CACHEDIR.TAG":
                continue
            if str(child.resolve()) in seen_paths:
                continue
            if child.is_dir():
                snap = _resolve_hf_cache_snapshot(child) if child.name.startswith("models--") else child
                if snap and str(snap.resolve()) in seen_paths:
                    continue
                ok, reason = validate_whisper_ct2_dir(snap) if snap else (False, "snapshot が見つかりません")
                sz = _dir_size_gb(snap or child)
                label = child.name.replace("models--", "").replace("--", "/") if child.name.startswith("models--") else child.name
                items.append({
                    "id": f"local:{child.name}",
                    "name": f"[ローカル] {label}",
                    "category": "whisper",
                    "engine": "faster-whisper",
                    "source": "local",
                    "repo_id": None,
                    "filename": None,
                    "status": "installed" if ok else "unsupported",
                    "selectable": ok,
                    "reason": reason,
                    "local_path": str(snap or child),
                    "size_gb": sz,
                    "vram_fit": evaluate_vram_fit(sz, vram_info),
                    "description": "ローカル配置モデル" if ok else f"非対応: {reason}",
                })
            elif child.is_file():
                items.append({
                    "id": f"local:{child.name}",
                    "name": f"[ローカル] {child.name}",
                    "category": "whisper",
                    "engine": "unknown",
                    "source": "local",
                    "repo_id": None,
                    "filename": child.name,
                    "status": "unsupported",
                    "selectable": False,
                    "reason": "Whisperフォルダではなく単一ファイルです（CT2フォルダを配置してください）",
                    "local_path": str(child),
                    "size_gb": _dir_size_gb(child),
                    "vram_fit": {"code": "unknown", "label": "非対応"},
                    "description": "",
                })

    elif category == "asr_aux":
        catalog = _load_json_catalog(ASR_CATALOG_PATH, "asr_aux")
        for entry in catalog:
            repo_id = str(entry.get("repo_id", ""))
            found = _find_installed_repo_dir(base_dir, repo_id, validate_asr_aux_dir)
            size_gb = _dir_size_gb(found) if found else float(entry.get("approx_size_gb", 0.0))
            if found:
                seen_paths.add(str(found.resolve()))
                if found.parent.name == "snapshots":
                    seen_paths.add(str(found.parent.parent.resolve()))
            items.append({
                "id": str(entry.get("id", repo_id)),
                "name": str(entry.get("name", repo_id)),
                "category": "asr_aux",
                "engine": str(entry.get("engine", "audio-llm")),
                "source": "catalog",
                "repo_id": repo_id,
                "filename": None,
                "status": "installed" if found else "available",
                "selectable": bool(found),
                "reason": "取得済み" if found else "未取得（自動DL無効）",
                "local_path": str(found) if found else None,
                "size_gb": size_gb,
                "vram_fit": evaluate_vram_fit(size_gb, vram_info),
                "description": str(entry.get("description", "")),
            })

        for child in sorted(base_dir.iterdir(), key=lambda p: p.name.lower()):
            if child.name.startswith(".") or child.name == "CACHEDIR.TAG":
                continue
            if str(child.resolve()) in seen_paths:
                continue
            if child.is_dir():
                snap = _resolve_hf_cache_snapshot(child) if child.name.startswith("models--") else child
                ok, reason = validate_asr_aux_dir(snap) if snap else (False, "snapshot が見つかりません")
                sz = _dir_size_gb(snap or child)
                items.append({
                    "id": f"local:{child.name}",
                    "name": f"[ローカル] {child.name}",
                    "category": "asr_aux",
                    "engine": "asr_aux",
                    "source": "local",
                    "repo_id": None,
                    "filename": None,
                    "status": "installed" if ok else "unsupported",
                    "selectable": ok,
                    "reason": reason,
                    "local_path": str(snap or child),
                    "size_gb": sz,
                    "vram_fit": evaluate_vram_fit(sz, vram_info),
                    "description": "",
                })
            else:
                items.append({
                    "id": f"local:{child.name}",
                    "name": f"[ローカル] {child.name}",
                    "category": "asr_aux",
                    "engine": "unknown",
                    "source": "local",
                    "repo_id": None,
                    "filename": child.name,
                    "status": "unsupported",
                    "selectable": False,
                    "reason": "フォルダ形式の音声モデルを配置してください",
                    "local_path": str(child),
                    "size_gb": _dir_size_gb(child),
                    "vram_fit": {"code": "unknown", "label": "非対応"},
                    "description": "",
                })

    elif category == "translator":
        catalog = _load_json_catalog(TRANSLATOR_CATALOG_PATH, "translator")
        for entry in catalog:
            repo_id = str(entry.get("repo_id", ""))
            eng = str(entry.get("engine", "ctranslate2"))
            fname = entry.get("filename")
            found: Optional[Path] = None
            if eng == "gguf" and fname:
                cand = base_dir / str(fname)
                if cand.is_file() and validate_gguf_file(cand)[0]:
                    found = cand
            else:
                found = _find_installed_repo_dir(base_dir, repo_id, validate_translator_ct2_dir)
            size_gb = _dir_size_gb(found) if found else float(entry.get("approx_size_gb", 0.0))
            if found:
                seen_paths.add(str(found.resolve()))
                if found.is_dir() and found.parent.name == "snapshots":
                    seen_paths.add(str(found.parent.parent.resolve()))
            items.append({
                "id": str(entry.get("id", repo_id)),
                "name": str(entry.get("name", repo_id)),
                "category": "translator",
                "engine": eng,
                "source": "catalog",
                "repo_id": repo_id,
                "filename": fname,
                "status": "installed" if found else "available",
                "selectable": bool(found),
                "reason": "取得済み" if found else "未取得（自動DL無効）",
                "local_path": str(found) if found else None,
                "size_gb": size_gb,
                "vram_fit": evaluate_vram_fit(size_gb, vram_info),
                "description": str(entry.get("description", "")),
            })

        for child in sorted(base_dir.iterdir(), key=lambda p: p.name.lower()):
            if child.name.startswith(".") or child.name == "CACHEDIR.TAG":
                continue
            if str(child.resolve()) in seen_paths:
                continue
            sz = _dir_size_gb(child)
            if child.is_file():
                ext = child.suffix.lower()
                if ext == ".gguf":
                    ok, reason = validate_gguf_file(child)
                    eng = "gguf"
                elif ext == ".safetensors":
                    ok, reason = False, "翻訳LLMは省メモリな .gguf 形式を推奨（.safetensors 単体は非対応）"
                    eng = "safetensors"
                else:
                    ok, reason = False, f"未対応の拡張子 ({ext or 'なし'})"
                    eng = "unknown"
                items.append({
                    "id": f"local:{child.name}",
                    "name": f"[ローカル] {child.name}",
                    "category": "translator",
                    "engine": eng,
                    "source": "local",
                    "repo_id": None,
                    "filename": child.name,
                    "status": "installed" if ok else "unsupported",
                    "selectable": ok,
                    "reason": reason,
                    "local_path": str(child),
                    "size_gb": sz,
                    "vram_fit": evaluate_vram_fit(sz, vram_info),
                    "description": "",
                })
            elif child.is_dir():
                snap = _resolve_hf_cache_snapshot(child) if child.name.startswith("models--") else child
                ok, reason = validate_translator_ct2_dir(snap) if snap else (False, "snapshot が見つかりません")
                items.append({
                    "id": f"local:{child.name}",
                    "name": f"[ローカル] {child.name}",
                    "category": "translator",
                    "engine": "ctranslate2",
                    "source": "local",
                    "repo_id": None,
                    "filename": None,
                    "status": "installed" if ok else "unsupported",
                    "selectable": ok,
                    "reason": reason,
                    "local_path": str(snap or child),
                    "size_gb": sz,
                    "vram_fit": evaluate_vram_fit(sz, vram_info),
                    "description": "",
                })

    return items


def list_all_models(category: str = "all") -> Dict[str, Any]:
    """指定カテゴリ（または全カテゴリ）の3層統合モデル一覧とVRAM診断情報を返す。"""
    vram_info = get_gpu_vram_info()
    target_cats = [category] if category in CATEGORY_DIRS else ["whisper", "asr_aux", "translator"]
    models: Dict[str, List[Dict[str, Any]]] = {}
    for cat in target_cats:
        models[cat] = _list_category_models(cat, vram_info)
    return {
        "vram_info": vram_info,
        "categories": models,
        "folder_paths": {k: str(v) for k, v in CATEGORY_DIRS.items()},
    }


def search_hf_models(
    category: str = "translator_gguf",
    query: str = "",
    sort: str = "downloads",
    limit: int = 15,
) -> Dict[str, Any]:
    """
    無料の Hugging Face Hub API（HfApi）でモデルを検索する。
    ※ダウンロードは一切行わない。
    """
    from huggingface_hub import HfApi  # type: ignore

    vram_info = get_gpu_vram_info()
    safe_limit = max(1, min(30, int(limit or 15)))
    safe_sort = sort if sort in ("downloads", "likes", "lastModified") else "downloads"
    user_q = (query or "").strip()

    kw: Dict[str, Any] = {
        "sort": safe_sort,
        "limit": safe_limit,
        "expand": ["downloads", "likes", "lastModified", "tags", "gated", "pipeline_tag"],
    }

    if category == "whisper":
        kw["pipeline_tag"] = "automatic-speech-recognition"
        kw["search"] = user_q if user_q else "faster-whisper"
    elif category == "asr_aux":
        # 世代名（Qwen2等）に固定せず自由検索を活かす
        kw["search"] = user_q if user_q else "audio"
        if not user_q:
            kw["pipeline_tag"] = "audio-text-to-text"
    elif category == "translator_ct2":
        kw["pipeline_tag"] = "translation"
        kw["search"] = user_q if user_q else "nllb ct2"
    else:  # translator_gguf
        kw["filter"] = "gguf"
        kw["search"] = user_q if user_q else "japanese"

    api = HfApi()
    try:
        raw_results = list(api.list_models(**kw))
    except Exception as e:
        raise RuntimeError(f"Hugging Face 検索に失敗しました（ネットワーク接続を確認してください）: {e}") from e

    results: List[Dict[str, Any]] = []
    for m in raw_results:
        repo_id = str(getattr(m, "id", "") or "")
        if not repo_id:
            continue
        last_mod = getattr(m, "last_modified", None)
        last_mod_str = last_mod.strftime("%Y-%m-%d") if hasattr(last_mod, "strftime") else (str(last_mod)[:10] if last_mod else "-")
        gated = bool(getattr(m, "gated", False))
        tags = list(getattr(m, "tags", None) or [])
        results.append({
            "repo_id": repo_id,
            "url": f"https://huggingface.co/{repo_id}",
            "downloads": int(getattr(m, "downloads", 0) or 0),
            "likes": int(getattr(m, "likes", 0) or 0),
            "last_modified": last_mod_str,
            "gated": gated,
            "pipeline_tag": getattr(m, "pipeline_tag", None) or "",
            "is_gguf": "gguf" in [t.lower() for t in tags] or "gguf" in repo_id.lower(),
            "is_ct2": any("ct2" in t.lower() or "ctranslate" in t.lower() or "faster-whisper" in t.lower() for t in tags) or "faster-whisper" in repo_id.lower() or "ct2" in repo_id.lower(),
        })

    return {
        "category": category,
        "query": kw.get("search", ""),
        "sort": safe_sort,
        "vram_info": vram_info,
        "results": results,
    }


def inspect_hf_repo_files(repo_id: str, category: str = "translator_gguf") -> Dict[str, Any]:
    """
    指定 Hugging Face リポジトリのファイル一覧と正確な容量（GB）・認証必須状態を取得する。
    ※ダウンロードは一切行わない。
    """
    from huggingface_hub import HfApi  # type: ignore

    rid = (repo_id or "").strip()
    if not rid or "/" not in rid:
        raise ValueError("有効な repo_id（例: owner/model-name）を指定してください。")

    vram_info = get_gpu_vram_info()
    api = HfApi()
    try:
        info = api.model_info(rid, files_metadata=True)
    except Exception as e:
        msg = str(e)
        if "404" in msg or "Not Found" in msg or "401" in msg:
            raise FileNotFoundError(
                f"配布元（{rid}）が見つからないか、アクセス制限されています。"
                "別モデルを検索するか、models/ フォルダへ手動配置してください。"
            ) from e
        raise RuntimeError(f"リポジトリ情報の取得に失敗しました: {e}") from e

    siblings = list(info.siblings or [])
    names = [str(s.rfilename) for s in siblings]
    names_lower = [n.lower() for n in names]
    total_bytes = sum(int(getattr(s, "size", 0) or 0) for s in siblings)
    total_gb = round(total_bytes / (1024 ** 3), 2)
    gated = bool(getattr(info, "gated", False))

    quant_priority = {
        "Q4_K_M": 0,
        "Q4_K_S": 1,
        "IQ4_XS": 2,
        "Q5_K_M": 3,
        "Q5_K_S": 4,
        "Q3_K_M": 5,
        "Q6_K": 6,
        "Q8_0": 7,
        "Q3_K_L": 8,
        "Q4_0": 9,
    }

    gguf_files: List[Dict[str, Any]] = []
    for s in siblings:
        fn = str(s.rfilename)
        if not fn.lower().endswith(".gguf"):
            continue
        sz_gb = round(int(getattr(s, "size", 0) or 0) / (1024 ** 3), 2)
        m_q = re.search(r"(IQ\d_[A-Z_]+|Q\d_[A-Z0-9_]+|BF16|F16|F32)", fn, re.IGNORECASE)
        quant = m_q.group(1).upper() if m_q else "-"
        aux_kw = _detect_aux_gguf_keyword(fn)
        is_mmproj = bool(aux_kw)
        is_split = _is_split_gguf_filename(fn)
        is_tiny_unknown = (not is_mmproj) and (not is_split) and (0.0 < sz_gb < _MIN_MAIN_GGUF_GB)
        if is_mmproj:
            fit = {"code": "aux_file", "label": f"補助ファイル（{aux_kw} / 単体使用不可）"}
            rank_group = 6
        elif is_split:
            fit = {"code": "split_part", "label": "分割パート（単体不可）"}
            rank_group = 4
        elif is_tiny_unknown:
            fit = {"code": "tiny_unknown", "label": "極小ファイル（補助・非本体の可能性）"}
            rank_group = 5
        else:
            fit = evaluate_vram_fit(sz_gb, vram_info)
            fit_rank = {"recommended": 0, "cpu_offload": 1, "unknown": 2, "too_large": 3}
            rank_group = fit_rank.get(fit["code"], 2)

        gguf_files.append({
            "filename": fn,
            "size_gb": sz_gb,
            "quant": quant,
            "is_mmproj": is_mmproj,
            "aux_keyword": aux_kw,
            "is_split": is_split,
            "is_tiny_unknown": is_tiny_unknown,
            "is_best_pick": False,
            "vram_fit": fit,
            "_sort_key": (rank_group, quant_priority.get(quant, 20), sz_gb),
        })

    gguf_files.sort(key=lambda x: x["_sort_key"])

    # 単一本体ファイルかつこのPCで推奨容量以内の最良候補1件にだけ is_best_pick を付与
    best_candidates = [
        f for f in gguf_files
        if not f["is_mmproj"] and not f["is_split"] and not f["is_tiny_unknown"] and f["vram_fit"]["code"] == "recommended"
    ]
    if best_candidates:
        best_candidates[0]["is_best_pick"] = True

    has_fitting_main_gguf = bool(best_candidates)
    for f in gguf_files:
        f.pop("_sort_key", None)

    has_ct2_bin = "model.bin" in names_lower and "config.json" in names_lower
    has_weights = any(n.endswith(".safetensors") or n.endswith(".pt") or n.endswith(".bin") for n in names_lower)

    return {
        "repo_id": rid,
        "url": f"https://huggingface.co/{rid}",
        "gated": gated,
        "total_size_gb": total_gb,
        "vram_fit": evaluate_vram_fit(total_gb, vram_info),
        "file_count": len(siblings),
        "has_ct2_format": has_ct2_bin,
        "has_weights": has_weights,
        "gguf_files": gguf_files,
        "has_fitting_main_gguf": has_fitting_main_gguf,
        "recommended_max_gb": vram_info.get("recommended_translator_max_gb", 1.5),
        "vram_gb": vram_info.get("vram_gb", 0.0),
        "category": category,
        "target_folder": str(
            TRANSLATOR_MODELS_DIR if category.startswith("translator")
            else (FASTER_WHISPER_MODELS_DIR if category == "whisper" else ASR_AUX_MODELS_DIR)
        ),
    }


def download_hf_model(
    category: str,
    repo_id: str,
    filename: Optional[str] = None,
    confirmed: bool = False,
    progress_cb: Optional[Callable[[str, int], None]] = None,
) -> Dict[str, Any]:
    """
    ユーザーが確認ダイアログで明示承認した場合（confirmed=True）のみモデルをダウンロードする。
    """
    if not confirmed:
        raise PermissionError("モデルの自動ダウンロードは禁止されています。確認操作後に実行してください。")

    from huggingface_hub import hf_hub_download, snapshot_download  # type: ignore

    ensure_directories()
    rid = (repo_id or "").strip()
    if not rid or "/" not in rid:
        raise ValueError("有効な repo_id を指定してください。")

    if category == "whisper":
        base_dir = FASTER_WHISPER_MODELS_DIR
    elif category == "asr_aux":
        base_dir = ASR_AUX_MODELS_DIR
    elif category in ("translator", "translator_ct2", "translator_gguf"):
        base_dir = TRANSLATOR_MODELS_DIR
    else:
        raise ValueError(f"未対応カテゴリです: {category}")

    if progress_cb:
        progress_cb(f"ダウンロード先確認中 ({rid})...", 10)

    # 認証必須・404 事前チェック
    meta = inspect_hf_repo_files(rid, category=category)
    if meta["gated"]:
        raise PermissionError(
            f"「{rid}」は認証（利用規約同意・トークン）が必要なモデルのため、アプリ内ダウンロードに対応していません。"
        )

    try:
        # 監視対象と期待バイト数の算出（既存別ファイルの容量を除外するため開始前ベースラインを差し引く）
        if filename:
            safe_fn = filename.strip()
            if ".." in safe_fn or safe_fn.startswith("/") or safe_fn.startswith("\\"):
                raise ValueError("不正なファイル名です。")
            expected_gb = 0.0
            for gf in (meta.get("gguf_files") or []):
                if gf.get("filename") == safe_fn:
                    expected_gb = float(gf.get("size_gb") or 0.0)
                    break
            watch_dir = base_dir
            dl_label = safe_fn
        else:
            safe_fn = None
            expected_gb = float(meta.get("total_size_gb") or 0.0)
            target_subdir = base_dir / _safe_local_dirname(rid)
            target_subdir.mkdir(parents=True, exist_ok=True)
            watch_dir = target_subdir
            dl_label = rid

        baseline_bytes = _dir_size_bytes(watch_dir)
        expected_bytes = int(expected_gb * (1024 ** 3))
        stop_event = threading.Event()

        def _monitor_progress() -> None:
            while not stop_event.wait(0.5):
                if not progress_cb:
                    continue
                cur_bytes = _dir_size_bytes(watch_dir)
                delta_bytes = max(0, cur_bytes - baseline_bytes)
                delta_gb = delta_bytes / (1024 ** 3)
                if expected_bytes > 0:
                    ratio = min(1.0, delta_bytes / expected_bytes)
                    pct = max(12, min(95, 12 + int(ratio * 83)))
                    progress_cb(f"ダウンロード中: {dl_label} ({delta_gb:.2f} / {expected_gb:.2f} GB)", pct)
                else:
                    progress_cb(f"ダウンロード中: {dl_label} ({delta_gb:.2f} GB 取得済)", 40)

        monitor_thread = threading.Thread(target=_monitor_progress, daemon=True)
        monitor_thread.start()
        try:
            if safe_fn:
                if progress_cb:
                    progress_cb(f"ダウンロード開始: {safe_fn} ...", 12)
                local_file = hf_hub_download(
                    repo_id=rid,
                    filename=safe_fn,
                    local_dir=str(base_dir),
                )
                saved_path = Path(local_file)
                if safe_fn.lower().endswith(".gguf"):
                    ok, reason = validate_gguf_file(saved_path)
                    if not ok:
                        raise RuntimeError(f"ダウンロード後の GGUF 検証に失敗しました: {reason}")
                saved_size = _dir_size_gb(saved_path)
            else:
                if progress_cb:
                    progress_cb(f"ダウンロード開始: {rid} ({expected_gb:.2f} GB) ...", 12)
                snapshot_download(
                    repo_id=rid,
                    local_dir=str(target_subdir),
                )
                saved_path = target_subdir
                saved_size = _dir_size_gb(target_subdir)
        finally:
            stop_event.set()
            monitor_thread.join(timeout=1.5)

        if progress_cb:
            progress_cb(f"完了 ({saved_size:.2f} GB)", 100)
        return {
            "repo_id": rid,
            "filename": safe_fn,
            "saved_path": str(saved_path),
            "size_gb": saved_size,
        }
    except Exception as e:
        msg = str(e)
        if "404" in msg or "Not Found" in msg:
            raise FileNotFoundError(
                f"配布元（{rid}）が見つかりませんでした。削除・移動された可能性があります。"
            ) from e
        raise RuntimeError(f"ダウンロードに失敗しました: {e}") from e
