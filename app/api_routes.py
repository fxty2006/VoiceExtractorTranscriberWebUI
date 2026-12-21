"""
FastAPI REST API ルーターモジュール (app/api_routes.py)
フロントエンドからのファイルアップロード、分離実行、文字起こし、明示的保存、
Temp管理、設定管理、およびメディアファイル配信（HTTP Range対応）を仲介する。
"""

import json
import os
import shutil
import traceback
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

import torch
from fastapi import APIRouter, BackgroundTasks, File, HTTPException, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.asr_aux import supplement_segments_with_aux, unload_asr_aux_model
from app.audio_separator import prepare_session_media, separate_audio
from app.config_manager import load_defaults, load_saved_config, reset_to_defaults, save_config, select_output_dir
from app.job_manager import job_manager
from app.media_exporter import (
    export_adjusted_wav,
    export_all_media,
    export_replaced_mp4,
    export_transcript_files,
    export_video_only_mp4,
)
from app.model_registry import (
    CATEGORY_DIRS,
    download_hf_model,
    get_gpu_vram_info,
    inspect_hf_repo_files,
    list_all_models,
    search_hf_models,
)
from app.paths import (
    STATIC_DIR,
    TEMP_PREVIEW_DIR,
    is_supported_extension,
    resolve_ffmpeg,
)
from app.prefix_resolver import resolve_output_dir, resolve_output_path
from app.project_manager import (
    delete_project,
    get_project,
    get_protected_session_ids,
    list_projects,
    open_projects_folder,
    save_project,
)
from app.temp_manager import clear_temp_preview, get_temp_status, open_temp_folder
from app.transcriber import (
    segments_to_srt,
    segments_to_text,
    transcribe_audio,
    unload_transcriber_model,
)
from app.translator import (
    DEFAULT_GGUF_SYSTEM_PROMPT,
    should_swap_memory,
    translate_segments,
    unload_translator_model,
)

router = APIRouter()


class SeparateRequest(BaseModel):
    session_id: str
    mode: str = "vocal_extract"
    model_name: str = "uvr_mdx_net_inst_hq_5"
    strength: int = 85


class TranscribeRequest(BaseModel):
    session_id: str
    language: str = "ja"
    use_timestamps: bool = True
    disable_vad: bool = False
    include_laughs: bool = False
    prompt_preset: str = "standard"
    custom_prompt: str = ""
    whisper_model_id: str = "large-v3-turbo"
    asr_aux_model_id: str = "off"
    asr_aux_min_gap_sec: float = 0.4
    asr_aux_tag_prefix: bool = True
    vram_mode: str = "auto"


class TranslateRequest(BaseModel):
    session_id: Optional[str] = None
    segments: List[Dict[str, Any]]
    source_lang: str = "en"
    translator_model_id: str = "nllb-200-600m"
    vram_mode: str = "auto"
    use_timestamps: bool = True
    gguf_system_prompt: str = ""
    gguf_temperature: float = 0.1
    gguf_repeat_penalty: float = 1.15
    gguf_max_tokens: int = 256


class OpenModelFolderRequest(BaseModel):
    category: str = "whisper"


class HfSearchRequest(BaseModel):
    category: str = "translator_gguf"
    query: str = ""
    sort: str = "downloads"
    limit: int = 15


class HfFilesRequest(BaseModel):
    repo_id: str
    category: str = "translator_gguf"


class ModelDownloadRequest(BaseModel):
    category: str = "whisper"
    repo_id: str
    filename: Optional[str] = None
    confirmed: bool = False


class ExportBaseRequest(BaseModel):
    session_id: str
    output_dir: str = "outputs"
    filename_pattern: str = "%date%\\%time%_%filename%"
    wav_target: str = "vocal"
    vol_a_pct: float = 100.0
    vol_b_pct: float = 0.0
    mute_a: bool = False
    mute_b: bool = False
    solo_a: bool = False
    solo_b: bool = False


class ExportTranscriptRequest(BaseModel):
    session_id: str
    output_dir: str = "outputs"
    filename_pattern: str = "%date%\\%time%_%filename%"
    text_content: str = ""
    srt_content: str = ""
    text_ja_content: str = ""
    srt_ja_content: str = ""
    srt_bilingual_content: str = ""


class ExportAllRequest(BaseModel):
    session_id: str
    output_dir: str = "outputs"
    filename_pattern: str = "%date%\\%time%_%filename%"
    vol_a_pct: float = 100.0
    vol_b_pct: float = 100.0
    mute_a: bool = False
    mute_b: bool = False
    solo_a: bool = False
    solo_b: bool = False
    text_content: Optional[str] = None
    srt_content: Optional[str] = None
    text_ja_content: Optional[str] = None
    srt_ja_content: Optional[str] = None
    srt_bilingual_content: Optional[str] = None


class OpenExportDirRequest(BaseModel):
    output_dir: str = "outputs"
    target_path: Optional[str] = None


class PreviewPathRequest(BaseModel):
    output_dir: str = "outputs"
    filename_pattern: str = "%date%\\%time%_%filename%"
    original_filename: str = "sample_video.mp4"
    mode: str = "vocal_extract"
    wav_target: str = "vocal"


class ConfigUpdateRequest(BaseModel):
    values: Dict[str, Any]


class SelectDirRequest(BaseModel):
    current_dir: str = ""


class SaveProjectRequest(BaseModel):
    project_id: Optional[str] = None
    name: str = ""
    session_id: str = ""
    original_filename: str = ""
    has_video: bool = False
    duration: float = 0.0
    separated: bool = False
    transcribed: bool = False
    process_mode: str = "vocal_extract"
    model_name: str = "uvr_mdx_net_inst_hq_5"
    strength: int = 85
    mixer: Dict[str, Any] = {}
    transcript: Dict[str, Any] = {}
    translation: Dict[str, Any] = {}
    settings: Dict[str, Any] = {}


def _log_job_error(task_type: str, exc: Exception) -> None:
    """バックグラウンドジョブの例外をサーバーCMD（標準出力）へ確実に詳細出力する。"""
    print(f"\n[ERROR][{task_type}] {type(exc).__name__}: {exc}", flush=True)
    traceback.print_exc()


def _get_session_dir(session_id: str) -> Path:
    if not session_id or "/" in session_id or "\\" in session_id or ".." in session_id:
        raise HTTPException(status_code=400, detail="不正なセッションIDです。")
    s_dir = TEMP_PREVIEW_DIR / session_id
    if not s_dir.exists():
        raise HTTPException(status_code=404, detail="セッションが見つかりません。ファイルを再読み込みしてください。")
    return s_dir


def _load_session_meta(session_dir: Path) -> Dict[str, Any]:
    meta_path = session_dir / "session_meta.json"
    if not meta_path.exists():
        raise HTTPException(status_code=404, detail="セッションメタ情報が見つかりません。")
    return json.loads(meta_path.read_text(encoding="utf-8"))


def _save_session_meta(session_dir: Path, meta: Dict[str, Any]) -> None:
    meta_path = session_dir / "session_meta.json"
    meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")


@router.get("/")
async def serve_index() -> FileResponse:
    """メインWebUI HTMLを返す。"""
    index_path = STATIC_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="index.html が見つかりません。")
    return FileResponse(str(index_path))


@router.get("/favicon.ico", include_in_schema=False)
async def favicon() -> Response:
    """ブラウザの自動favicon要求による404ログを抑止する。"""
    return Response(status_code=204)


@router.get("/api/health")
async def health_check() -> Dict[str, Any]:
    """システム状態（GPU・ffmpeg・設定・Temp状態）を返す。"""
    try:
        ffmpeg_path = resolve_ffmpeg()
        ffmpeg_ok = True
    except RuntimeError:
        ffmpeg_path = ""
        ffmpeg_ok = False

    vram_info = get_gpu_vram_info()
    return {
        "status": "ok",
        "cuda_available": vram_info["cuda_available"],
        "gpu_name": vram_info["gpu_name"],
        "vram_gb": vram_info["vram_gb"],
        "recommended_translator_max_gb": vram_info["recommended_translator_max_gb"],
        "vram_info": vram_info,
        "ffmpeg_available": ffmpeg_ok,
        "ffmpeg_path": ffmpeg_path,
        "config": load_saved_config(),
        "defaults": load_defaults(),
        "default_gguf_system_prompt": DEFAULT_GGUF_SYSTEM_PROMPT,
        "temp_status": get_temp_status(protected_session_ids=get_protected_session_ids()),
    }


@router.get("/api/config")
async def get_config() -> Dict[str, Any]:
    return {
        "saved": load_saved_config(),
        "defaults": load_defaults(),
        "default_gguf_system_prompt": DEFAULT_GGUF_SYSTEM_PROMPT,
    }


@router.post("/api/config")
async def update_config(req: ConfigUpdateRequest) -> Dict[str, Any]:
    saved = save_config(req.values)
    return {"saved": saved}


@router.post("/api/config/reset")
async def api_config_reset() -> Dict[str, Any]:
    """出荷時初期値（defaults）へ設定をリセットして返す。"""
    cleared = reset_to_defaults()
    return {"status": "ok", "saved": cleared, "defaults": load_defaults()}


@router.post("/api/config/select-dir")
async def api_select_dir(req: SelectDirRequest) -> Dict[str, Any]:
    chosen = select_output_dir(req.current_dir)
    return {"selected_dir": chosen}


@router.get("/api/temp/status")
async def api_temp_status(session_id: Optional[str] = None) -> Dict[str, Any]:
    return get_temp_status(
        exclude_session_id=session_id,
        protected_session_ids=get_protected_session_ids(),
    )


@router.post("/api/temp/clear")
async def api_temp_clear(session_id: Optional[str] = None) -> Dict[str, Any]:
    return clear_temp_preview(
        exclude_session_id=session_id,
        protected_session_ids=get_protected_session_ids(),
    )


@router.post("/api/temp/open")
async def api_temp_open() -> Dict[str, Any]:
    ok = open_temp_folder()
    return {"opened": ok}


@router.post("/api/preview-path")
async def api_preview_path(req: PreviewPathRequest) -> Dict[str, Any]:
    suffix_map = {
        "vocal": "_vocal.wav",
        "mixed": "_mixed.wav",
        "bgm": "_bgm.wav",
        "both": "_vocal.wav (+ _bgm.wav)",
    }
    suffix = suffix_map.get(req.wav_target, "_vocal.wav")
    base_sample = resolve_output_path(
        output_dir_raw=req.output_dir,
        pattern_raw=req.filename_pattern,
        original_filename=req.original_filename,
        mode=req.mode,
        suffix_with_ext=suffix,
        ensure_unique=False,
    )
    return {"preview_path": str(base_sample)}


@router.post("/api/upload")
async def api_upload(file: UploadFile = File(...)) -> Dict[str, Any]:
    """動画または音声ファイルを受信し、一時作業セッションを作成して基本メタ情報を返す。"""
    orig_name = Path(file.filename or "input.wav").name
    if not is_supported_extension(orig_name):
        raise HTTPException(status_code=400, detail=f"未対応の拡張子です: {orig_name}")

    session_id = uuid.uuid4().hex[:12]
    session_dir = TEMP_PREVIEW_DIR / session_id
    session_dir.mkdir(parents=True, exist_ok=True)

    ext = Path(orig_name).suffix.lower()
    input_path = session_dir / f"source_input{ext}"

    try:
        with open(input_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)
        file_size = input_path.stat().st_size

        meta = prepare_session_media(input_path, session_dir)
        meta.update({
            "session_id": session_id,
            "original_filename": orig_name,
            "source_input_file": input_path.name,
            "file_size_bytes": file_size,
            "process_mode": "vocal_extract",
            "separated": False,
            "transcribed": False,
        })
        _save_session_meta(session_dir, meta)

        return {
            "session_id": session_id,
            "original_filename": orig_name,
            "file_size_mb": round(file_size / (1024 * 1024), 2),
            "has_video": meta["has_video"],
            "duration": meta["duration"],
            "video_codec": meta.get("video_codec", ""),
            "audio_sr": meta.get("audio_sr", 0),
            "original_audio_url": f"/api/media/{session_id}/{meta['original_audio_file']}",
            "video_preview_url": (
                f"/api/media/{session_id}/{meta['video_preview_file']}"
                if meta.get("video_preview_file")
                else None
            ),
            "temp_status": get_temp_status(
                exclude_session_id=session_id,
                protected_session_ids=get_protected_session_ids(),
            ),
        }
    except HTTPException:
        raise
    except Exception as e:
        shutil.rmtree(session_dir, ignore_errors=True)
        raise HTTPException(status_code=500, detail=f"ファイル読込処理中にエラーが発生しました: {e}")


def _run_separate_job(job_id: str, req: SeparateRequest) -> None:
    try:
        session_dir = _get_session_dir(req.session_id)
        meta = _load_session_meta(session_dir)

        def _cb(stage: str, pct: int) -> None:
            job_manager.update(job_id, stage, pct)

        result = separate_audio(
            session_dir=session_dir,
            mode=req.mode,
            model_name=req.model_name,
            strength=req.strength,
            progress_cb=_cb,
        )
        meta["process_mode"] = req.mode
        meta["separated"] = True
        meta["track_a_file"] = result["track_a_file"]
        meta["track_b_file"] = result["track_b_file"]
        meta["peaks_a"] = result["peaks_a"]
        meta["peaks_b"] = result["peaks_b"]
        _save_session_meta(session_dir, meta)

        save_config({
            "process_mode": req.mode,
            "model_name": req.model_name,
            "strength": req.strength,
        })

        out = {
            "session_id": req.session_id,
            "duration": result["duration"],
            "device_used": result["device_used"],
            "has_video": meta["has_video"],
            "track_a_url": f"/api/media/{req.session_id}/{result['track_a_file']}?t={uuid.uuid4().hex[:6]}",
            "track_b_url": f"/api/media/{req.session_id}/{result['track_b_file']}?t={uuid.uuid4().hex[:6]}",
            "peaks_a": result["peaks_a"],
            "peaks_b": result["peaks_b"],
            "temp_status": get_temp_status(
                exclude_session_id=req.session_id,
                protected_session_ids=get_protected_session_ids(),
            ),
        }
        job_manager.complete(job_id, out)
    except Exception as e:
        _log_job_error("separate", e)
        job_manager.fail(job_id, str(e))


def _run_transcribe_job(job_id: str, req: TranscribeRequest) -> None:
    try:
        session_dir = _get_session_dir(req.session_id)
        meta = _load_session_meta(session_dir)
        track_a = session_dir / "track_a_preview.wav"
        if not track_a.exists():
            raise FileNotFoundError("音声分離が未完了です。")

        def _cb(stage: str, pct: int) -> None:
            job_manager.update(job_id, stage, pct)

        if should_swap_memory(req.vram_mode):
            unload_translator_model()
            unload_asr_aux_model()

        res = transcribe_audio(
            track_a,
            language=req.language,
            use_timestamps=req.use_timestamps,
            disable_vad=req.disable_vad,
            include_laughs=req.include_laughs,
            prompt_preset=req.prompt_preset,
            custom_prompt=req.custom_prompt,
            model_id=req.whisper_model_id,
            progress_cb=_cb,
        )

        aux_added_count = 0
        aux_engine = "off"
        if req.asr_aux_model_id and req.asr_aux_model_id.strip().lower() != "off":
            aux_res = supplement_segments_with_aux(
                wav_path=track_a,
                base_segments=res.get("segments") or [],
                model_id=req.asr_aux_model_id,
                vram_mode=req.vram_mode,
                min_gap_sec=req.asr_aux_min_gap_sec,
                add_tag_prefix=req.asr_aux_tag_prefix,
                progress_cb=_cb,
            )
            aux_added_count = int(aux_res.get("added_count", 0))
            aux_engine = str(aux_res.get("engine", "off"))
            if aux_added_count > 0:
                merged_segs = aux_res.get("segments") or []
                res["segments"] = merged_segs
                res["text"] = segments_to_text(merged_segs, use_timestamps=req.use_timestamps)
                res["plain_text"] = segments_to_text(merged_segs, use_timestamps=False)
                res["timestamp_text"] = segments_to_text(merged_segs, use_timestamps=True)
                res["srt_text"] = segments_to_srt(merged_segs)
        res["aux_added_count"] = aux_added_count
        res["aux_engine"] = aux_engine

        meta["transcribed"] = True
        _save_session_meta(session_dir, meta)
        save_config({
            "language": req.language,
            "use_timestamps": req.use_timestamps,
            "disable_vad": req.disable_vad,
            "include_laughs": req.include_laughs,
            "prompt_preset": req.prompt_preset,
            "custom_prompt": req.custom_prompt,
            "whisper_model_id": req.whisper_model_id,
            "asr_aux_model_id": req.asr_aux_model_id,
            "asr_aux_min_gap_sec": req.asr_aux_min_gap_sec,
            "asr_aux_tag_prefix": req.asr_aux_tag_prefix,
        })
        job_manager.complete(job_id, res)
    except Exception as e:
        _log_job_error("transcribe", e)
        job_manager.fail(job_id, str(e))


@router.post("/api/separate/start")
async def api_separate_start(req: SeparateRequest, background_tasks: BackgroundTasks) -> Dict[str, Any]:
    """音声分離処理をバックグラウンドジョブとして開始し、ポーリング用job_idを返す。"""
    _get_session_dir(req.session_id)
    job_id = job_manager.create_job("separate")
    background_tasks.add_task(_run_separate_job, job_id, req)
    return {"job_id": job_id}


@router.post("/api/transcribe/start")
async def api_transcribe_start(req: TranscribeRequest, background_tasks: BackgroundTasks) -> Dict[str, Any]:
    """文字起こし処理をバックグラウンドジョブとして開始し、ポーリング用job_idを返す。"""
    _get_session_dir(req.session_id)
    job_id = job_manager.create_job("transcribe")
    background_tasks.add_task(_run_transcribe_job, job_id, req)
    return {"job_id": job_id}


@router.get("/api/job/{job_id}")
async def api_get_job(job_id: str) -> Dict[str, Any]:
    """ジョブの進捗状態（percent, stage, elapsed_sec, result）を取得する。"""
    job = job_manager.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="指定されたジョブが見つかりません。")
    return job


@router.post("/api/separate")
async def api_separate(req: SeparateRequest) -> Dict[str, Any]:
    """音声分離・ノイズ除去を実行してプレビュー用WAVと波形データを返す。"""
    session_dir = _get_session_dir(req.session_id)
    meta = _load_session_meta(session_dir)

    try:
        result = separate_audio(
            session_dir=session_dir,
            mode=req.mode,
            model_name=req.model_name,
            strength=req.strength,
        )
        meta["process_mode"] = req.mode
        meta["separated"] = True
        meta["track_a_file"] = result["track_a_file"]
        meta["track_b_file"] = result["track_b_file"]
        meta["peaks_a"] = result["peaks_a"]
        meta["peaks_b"] = result["peaks_b"]
        _save_session_meta(session_dir, meta)

        save_config({
            "process_mode": req.mode,
            "model_name": req.model_name,
            "strength": req.strength,
        })

        return {
            "session_id": req.session_id,
            "duration": result["duration"],
            "device_used": result["device_used"],
            "has_video": meta["has_video"],
            "track_a_url": f"/api/media/{req.session_id}/{result['track_a_file']}?t={uuid.uuid4().hex[:6]}",
            "track_b_url": f"/api/media/{req.session_id}/{result['track_b_file']}?t={uuid.uuid4().hex[:6]}",
            "peaks_a": result["peaks_a"],
            "peaks_b": result["peaks_b"],
            "temp_status": get_temp_status(
                exclude_session_id=req.session_id,
                protected_session_ids=get_protected_session_ids(),
            ),
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"音声分離処理に失敗しました: {e}")


@router.post("/api/transcribe")
async def api_transcribe(req: TranscribeRequest) -> Dict[str, Any]:
    """トラックA（抽出された声）からオンデマンドで文字起こしを実行する。"""
    session_dir = _get_session_dir(req.session_id)
    meta = _load_session_meta(session_dir)
    track_a = session_dir / "track_a_preview.wav"
    if not track_a.exists():
        raise HTTPException(status_code=400, detail="音声分離が未完了です。")

    try:
        if should_swap_memory(req.vram_mode):
            unload_translator_model()
        res = transcribe_audio(
            track_a,
            language=req.language,
            use_timestamps=req.use_timestamps,
            disable_vad=req.disable_vad,
            include_laughs=req.include_laughs,
            prompt_preset=req.prompt_preset,
            custom_prompt=req.custom_prompt,
            model_id=req.whisper_model_id,
        )
        meta["transcribed"] = True
        _save_session_meta(session_dir, meta)
        save_config({
            "language": req.language,
            "use_timestamps": req.use_timestamps,
            "disable_vad": req.disable_vad,
            "include_laughs": req.include_laughs,
            "prompt_preset": req.prompt_preset,
            "custom_prompt": req.custom_prompt,
            "whisper_model_id": req.whisper_model_id,
        })
        return res
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"文字起こし処理に失敗しました: {e}")


@router.post("/api/export/wav")
async def api_export_wav(req: ExportBaseRequest) -> Dict[str, Any]:
    """調整済み音声（24bit / 48kHz WAV）を本保存する。"""
    session_dir = _get_session_dir(req.session_id)
    meta = _load_session_meta(session_dir)
    try:
        saved = export_adjusted_wav(
            session_dir=session_dir,
            output_dir=req.output_dir,
            filename_pattern=req.filename_pattern,
            original_filename=meta["original_filename"],
            mode=meta.get("process_mode", "vocal_extract"),
            wav_target=req.wav_target,
            vol_a_pct=req.vol_a_pct,
            vol_b_pct=req.vol_b_pct,
            mute_a=req.mute_a,
            mute_b=req.mute_b,
            solo_a=req.solo_a,
            solo_b=req.solo_b,
        )
        save_config({
            "output_dir": req.output_dir,
            "filename_pattern": req.filename_pattern,
            "wav_target": req.wav_target,
        })
        return {"saved_paths": saved}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"WAV保存に失敗しました: {e}")


@router.post("/api/export/video-replaced")
async def api_export_video_replaced(req: ExportBaseRequest) -> Dict[str, Any]:
    """映像無劣化・音声差し替えMP4を本保存する。"""
    session_dir = _get_session_dir(req.session_id)
    meta = _load_session_meta(session_dir)
    if not meta.get("has_video"):
        raise HTTPException(status_code=400, detail="音声のみの入力ファイルには動画差し替えを行えません。")

    source_video = session_dir / meta["source_input_file"]
    try:
        out_path = export_replaced_mp4(
            session_dir=session_dir,
            source_video_path=source_video,
            output_dir=req.output_dir,
            filename_pattern=req.filename_pattern,
            original_filename=meta["original_filename"],
            mode=meta.get("process_mode", "vocal_extract"),
            wav_target=req.wav_target,
            vol_a_pct=req.vol_a_pct,
            vol_b_pct=req.vol_b_pct,
            mute_a=req.mute_a,
            mute_b=req.mute_b,
            solo_a=req.solo_a,
            solo_b=req.solo_b,
        )
        save_config({"output_dir": req.output_dir, "filename_pattern": req.filename_pattern})
        return {"saved_paths": [out_path]}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"音声差し替えMP4保存に失敗しました: {e}")


@router.post("/api/export/video-only")
async def api_export_video_only(req: ExportBaseRequest) -> Dict[str, Any]:
    """映像のみ（音声完全除去・無劣化MP4）を本保存する。"""
    session_dir = _get_session_dir(req.session_id)
    meta = _load_session_meta(session_dir)
    if not meta.get("has_video"):
        raise HTTPException(status_code=400, detail="音声のみの入力ファイルには映像のみ保存を行えません。")

    source_video = session_dir / meta["source_input_file"]
    try:
        out_path = export_video_only_mp4(
            source_video_path=source_video,
            output_dir=req.output_dir,
            filename_pattern=req.filename_pattern,
            original_filename=meta["original_filename"],
            mode=meta.get("process_mode", "vocal_extract"),
        )
        save_config({"output_dir": req.output_dir, "filename_pattern": req.filename_pattern})
        return {"saved_paths": [out_path]}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"映像のみMP4保存に失敗しました: {e}")


@router.post("/api/export/transcript")
async def api_export_transcript(req: ExportTranscriptRequest) -> Dict[str, Any]:
    """文字起こしテキスト (.txt) および SRT字幕 (.srt) を本保存する。"""
    session_dir = _get_session_dir(req.session_id)
    meta = _load_session_meta(session_dir)
    try:
        saved = export_transcript_files(
            output_dir=req.output_dir,
            filename_pattern=req.filename_pattern,
            original_filename=meta["original_filename"],
            mode=meta.get("process_mode", "vocal_extract"),
            text_content=req.text_content,
            srt_content=req.srt_content,
            text_ja_content=req.text_ja_content,
            srt_ja_content=req.srt_ja_content,
            srt_bilingual_content=req.srt_bilingual_content,
        )
        save_config({"output_dir": req.output_dir, "filename_pattern": req.filename_pattern})
        return {"saved_paths": saved}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"文字起こし保存に失敗しました: {e}")


@router.post("/api/export/all")
async def api_export_all(req: ExportAllRequest) -> Dict[str, Any]:
    """全成果物（WAV, MP4, TXT, SRT）を同一タイムスタンプで一括保存する。"""
    session_dir = _get_session_dir(req.session_id)
    meta = _load_session_meta(session_dir)
    source_video_path = session_dir / meta.get("source_input_file", "") if meta.get("has_video") else None
    try:
        saved = export_all_media(
            session_dir=session_dir,
            output_dir=req.output_dir,
            filename_pattern=req.filename_pattern,
            original_filename=meta["original_filename"],
            mode=meta.get("process_mode", "vocal_extract"),
            has_video=bool(meta.get("has_video")),
            source_video_path=source_video_path,
            vol_a_pct=req.vol_a_pct,
            vol_b_pct=req.vol_b_pct,
            mute_a=req.mute_a,
            mute_b=req.mute_b,
            solo_a=req.solo_a,
            solo_b=req.solo_b,
            text_content=req.text_content,
            srt_content=req.srt_content,
            text_ja_content=req.text_ja_content,
            srt_ja_content=req.srt_ja_content,
            srt_bilingual_content=req.srt_bilingual_content,
        )
        save_config({
            "output_dir": req.output_dir,
            "filename_pattern": req.filename_pattern,
        })
        return {"saved_paths": saved}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"一括保存に失敗しました: {e}")


@router.post("/api/export/open")
async def api_export_open(req: OpenExportDirRequest) -> Dict[str, Any]:
    """指定された保存先フォルダ（または特定ファイルを含む親フォルダ）をエクスプローラーで開く。"""
    try:
        if req.target_path and Path(req.target_path).exists():
            target = Path(req.target_path)
            target_dir = target.parent if target.is_file() else target
        else:
            target_dir = resolve_output_dir(req.output_dir)
        target_dir.mkdir(parents=True, exist_ok=True)
        os.startfile(str(target_dir))
        return {"opened": True, "path": str(target_dir)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"フォルダを開けませんでした: {e}")


@router.get("/api/media/{session_id}/{filename}")
async def api_serve_media(session_id: str, filename: str) -> FileResponse:
    """プレビュー用音声・映像ファイルを配信する（FastAPI FileResponse により Range リクエスト標準対応）。"""
    if "/" in filename or "\\" in filename or ".." in filename:
        raise HTTPException(status_code=400, detail="不正なファイル名です。")
    session_dir = _get_session_dir(session_id)
    target = session_dir / filename
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="メディアファイルが見つかりません。")
    return FileResponse(str(target))


# =========================================
# Phase 3: 統一モデル管理・無料 Hugging Face 検索・確認付きダウンロード
# =========================================
@router.get("/api/models/list")
async def api_models_list(category: str = "all") -> Dict[str, Any]:
    """3層統合モデル一覧（カタログ / 手動配置 / 非対応判定）と VRAM 診断情報を返す。"""
    return list_all_models(category=category)


@router.post("/api/models/open-folder")
async def api_models_open_folder(req: OpenModelFolderRequest) -> Dict[str, Any]:
    """指定カテゴリのモデルフォルダをエクスプローラーで開く。"""
    cat = req.category if req.category in CATEGORY_DIRS else "whisper"
    target_dir = CATEGORY_DIRS[cat]
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        os.startfile(str(target_dir))
        return {"opened": True, "path": str(target_dir)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"モデルフォルダを開けませんでした: {e}")


@router.post("/api/models/hf-search")
async def api_models_hf_search(req: HfSearchRequest) -> Dict[str, Any]:
    """無料の Hugging Face Hub API でモデルを検索する（ダウンロードは行わない）。"""
    try:
        return search_hf_models(
            category=req.category,
            query=req.query,
            sort=req.sort,
            limit=req.limit,
        )
    except Exception as e:
        raise HTTPException(status_code=502, detail=str(e))


@router.post("/api/models/hf-files")
async def api_models_hf_files(req: HfFilesRequest) -> Dict[str, Any]:
    """指定リポジトリのファイル一覧・正確な容量・認証状態を確認する（ダウンロードは行わない）。"""
    try:
        return inspect_hf_repo_files(repo_id=req.repo_id, category=req.category)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=502, detail=str(e))


def _run_model_download_job(job_id: str, req: ModelDownloadRequest) -> None:
    try:
        def _cb(stage: str, pct: int) -> None:
            job_manager.update(job_id, stage, pct)

        res = download_hf_model(
            category=req.category,
            repo_id=req.repo_id,
            filename=req.filename,
            confirmed=req.confirmed,
            progress_cb=_cb,
        )
        job_manager.complete(job_id, res)
    except Exception as e:
        _log_job_error("model_download", e)
        job_manager.fail(job_id, str(e))


@router.post("/api/models/download/start")
async def api_models_download_start(
    req: ModelDownloadRequest,
    background_tasks: BackgroundTasks,
) -> Dict[str, Any]:
    """明示確認済み（confirmed=True）の場合のみモデルダウンロードジョブを開始する。"""
    if not req.confirmed:
        raise HTTPException(
            status_code=400,
            detail="モデルの自動ダウンロードは禁止されています。確認ダイアログ承認後に実行してください。",
        )
    job_id = job_manager.create_job("model_download")
    background_tasks.add_task(_run_model_download_job, job_id, req)
    return {"job_id": job_id}


@router.post("/api/models/unload")
async def api_models_unload() -> Dict[str, Any]:
    """メモリ・VRAM上に保持中のAIモデル（Whisper・非言語音補完・翻訳）を一括解放する。"""
    try:
        unload_transcriber_model()
        unload_asr_aux_model()
        unload_translator_model()
        return {"status": "ok", "message": "保持中のAIモデル（Whisper・非言語音補完・翻訳）とVRAMキャッシュを解放しました。"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"メモリ解放に失敗しました: {e}")


# =========================================
# Phase 4: 完全ローカル日本語翻訳ジョブ
# =========================================
def _run_translate_job(job_id: str, req: TranslateRequest) -> None:
    try:
        def _cb(stage: str, pct: int) -> None:
            job_manager.update(job_id, stage, pct)

        if should_swap_memory(req.vram_mode):
            unload_asr_aux_model()

        res = translate_segments(
            segments=req.segments,
            source_lang=req.source_lang,
            model_id=req.translator_model_id,
            vram_mode=req.vram_mode,
            use_timestamps=req.use_timestamps,
            gguf_system_prompt=req.gguf_system_prompt,
            gguf_temperature=req.gguf_temperature,
            gguf_repeat_penalty=req.gguf_repeat_penalty,
            gguf_max_tokens=req.gguf_max_tokens,
            progress_cb=_cb,
        )
        save_config({
            "translator_model_id": req.translator_model_id,
            "vram_mode": req.vram_mode,
            "gguf_system_prompt": req.gguf_system_prompt,
            "gguf_temperature": req.gguf_temperature,
            "gguf_repeat_penalty": req.gguf_repeat_penalty,
            "gguf_max_tokens": req.gguf_max_tokens,
        })
        job_manager.complete(job_id, res)
    except Exception as e:
        _log_job_error("translate", e)
        job_manager.fail(job_id, str(e))


@router.post("/api/translate/start")
async def api_translate_start(
    req: TranslateRequest,
    background_tasks: BackgroundTasks,
) -> Dict[str, Any]:
    """完全ローカル日本語翻訳の非同期ジョブを開始する。"""
    job_id = job_manager.create_job("translate")
    background_tasks.add_task(_run_translate_job, job_id, req)
    return {"job_id": job_id}


# =========================================
# プロジェクト保存・再開・履歴管理（軽量 JSON 方式 + Temp 保護/同時削除）
# =========================================
@router.get("/api/projects")
async def api_projects_list() -> Dict[str, Any]:
    """保存済みプロジェクト履歴一覧（Temp容量・共有状態付き）を返す。"""
    return {"projects": list_projects()}


@router.post("/api/projects/save")
async def api_projects_save(req: SaveProjectRequest) -> Dict[str, Any]:
    """現在の作業状態を軽量 JSON プロジェクトとして新規保存または上書き保存する。"""
    try:
        saved = save_project(req.model_dump())
        return {
            "project": saved["project"],
            "summary": saved["summary"],
            "projects": list_projects(),
            "temp_status": get_temp_status(
                exclude_session_id=req.session_id or None,
                protected_session_ids=get_protected_session_ids(),
            ),
        }
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"プロジェクト保存に失敗しました: {e}")


@router.post("/api/projects/open-folder")
async def api_projects_open_folder() -> Dict[str, Any]:
    """projects フォルダをエクスプローラーで開く。"""
    ok = open_projects_folder()
    return {"opened": ok}


@router.get("/api/projects/{project_id}")
async def api_projects_get(project_id: str) -> Dict[str, Any]:
    """指定プロジェクトの詳細とメディアURL復元情報を返す。"""
    try:
        detail = get_project(project_id)
        session_id = str((detail.get("project") or {}).get("session_id") or "")
        detail["temp_status"] = get_temp_status(
            exclude_session_id=session_id if detail.get("session_exists") else None,
            protected_session_ids=get_protected_session_ids(),
        )
        return detail
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"プロジェクト読込に失敗しました: {e}")


@router.delete("/api/projects/{project_id}")
async def api_projects_delete(
    project_id: str,
    delete_temp: bool = True,
    current_session_id: Optional[str] = None,
) -> Dict[str, Any]:
    """プロジェクト履歴を削除し、安全条件を満たす場合は関連 Temp ファイルも同時削除する。"""
    try:
        result = delete_project(
            project_id=project_id,
            delete_temp=delete_temp,
            current_session_id=current_session_id or None,
        )
        result["projects"] = list_projects()
        result["temp_status"] = get_temp_status(
            exclude_session_id=current_session_id or None,
            protected_session_ids=get_protected_session_ids(),
        )
        return result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except FileNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"プロジェクト削除に失敗しました: {e}")