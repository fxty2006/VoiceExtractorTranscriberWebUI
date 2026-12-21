"""
プロジェクト保存・再開・履歴管理モジュール (app/project_manager.py)
軽量 JSON 方式で作業状態（テキスト・翻訳・タイムスタンプ補正・設定）を projects/ へ保存する。
重いメディア実体はコピーせず temp_preview/<session_id>/ を参照し、参照中のセッションを Temp 一括削除から保護する。
履歴削除時は安全ガード（共有参照・現在作業中の保護）付きで関連 Temp フォルダの同時削除も行える。
"""

import json
import os
import re
import shutil
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from app.paths import PROJECTS_DIR, TEMP_PREVIEW_DIR

PROJECT_SCHEMA_VERSION = 1
_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _is_safe_id(raw: Optional[str]) -> bool:
    return bool(raw and _SAFE_ID_RE.match(raw))


def _project_path(project_id: str) -> Path:
    if not _is_safe_id(project_id):
        raise ValueError("不正なプロジェクトIDです。")
    return PROJECTS_DIR / f"{project_id}.json"


def _write_json_atomic(path: Path, data: Dict[str, Any]) -> None:
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".json.tmp")
    tmp_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp_path.replace(path)


def _read_project_file(path: Path) -> Optional[Dict[str, Any]]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except Exception as e:
        print(f"[ProjectManager Warning] プロジェクトJSON読み込みに失敗しました ({path.name}): {e}")
    return None


def _inspect_session_temp(session_id: Optional[str]) -> Tuple[bool, int, int, float]:
    """指定セッションの Temp 実在有無・ファイル数・バイト数・MB を返す。"""
    if not _is_safe_id(session_id):
        return False, 0, 0, 0.0
    s_dir = TEMP_PREVIEW_DIR / str(session_id)
    if not s_dir.exists() or not s_dir.is_dir():
        return False, 0, 0, 0.0
    file_count = 0
    total_bytes = 0
    for f in s_dir.rglob("*"):
        if f.is_file():
            try:
                total_bytes += f.stat().st_size
                file_count += 1
            except OSError:
                pass
    return True, file_count, total_bytes, round(total_bytes / (1024 * 1024), 1)


def _has_nonempty_translation(data: Dict[str, Any]) -> bool:
    tr = data.get("translation")
    if not isinstance(tr, dict):
        return False
    if str(tr.get("translated_area") or "").strip():
        return True
    segs = tr.get("translated_segments")
    return isinstance(segs, list) and len(segs) > 0


def _build_summary(data: Dict[str, Any], session_counts: Dict[str, int]) -> Dict[str, Any]:
    session_id = str(data.get("session_id") or "")
    exists, file_count, total_bytes, total_mb = _inspect_session_temp(session_id)
    shared = bool(session_id and session_counts.get(session_id, 0) > 1)
    return {
        "project_id": str(data.get("project_id") or ""),
        "name": str(data.get("name") or "無題プロジェクト"),
        "created_at": str(data.get("created_at") or ""),
        "updated_at": str(data.get("updated_at") or ""),
        "session_id": session_id,
        "original_filename": str(data.get("original_filename") or ""),
        "has_video": bool(data.get("has_video")),
        "duration": float(data.get("duration") or 0.0),
        "separated": bool(data.get("separated")),
        "transcribed": bool(data.get("transcribed")),
        "translated": _has_nonempty_translation(data),
        "session_exists": exists,
        "temp_files": file_count,
        "temp_bytes": total_bytes,
        "temp_mb": total_mb,
        "shared_session": shared,
    }


def get_protected_session_ids() -> Set[str]:
    """保存済みプロジェクトが参照中の session_id 集合を返す（Temp一括削除から保護）。"""
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    protected: Set[str] = set()
    for p in PROJECTS_DIR.glob("*.json"):
        data = _read_project_file(p)
        if not data:
            continue
        sid = data.get("session_id")
        if isinstance(sid, str) and _is_safe_id(sid):
            protected.add(sid)
    return protected


def _load_all_project_records() -> List[Dict[str, Any]]:
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    records: List[Dict[str, Any]] = []
    for p in PROJECTS_DIR.glob("*.json"):
        data = _read_project_file(p)
        if data:
            if not data.get("project_id"):
                data["project_id"] = p.stem
            records.append(data)
    return records


def list_projects() -> List[Dict[str, Any]]:
    """保存済みプロジェクト履歴を更新日時の新しい順で返す。"""
    records = _load_all_project_records()
    session_counts: Dict[str, int] = {}
    for rec in records:
        sid = str(rec.get("session_id") or "")
        if sid:
            session_counts[sid] = session_counts.get(sid, 0) + 1

    summaries = [_build_summary(rec, session_counts) for rec in records]
    summaries.sort(key=lambda x: (x.get("updated_at") or "", x.get("created_at") or ""), reverse=True)
    return summaries


def save_project(payload: Dict[str, Any]) -> Dict[str, Any]:
    """プロジェクトを新規保存または上書き保存する。"""
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    raw_id = payload.get("project_id")
    existing: Optional[Dict[str, Any]] = None

    if raw_id:
        if not _is_safe_id(str(raw_id)):
            raise ValueError("不正なプロジェクトIDです。")
        path = _project_path(str(raw_id))
        if path.exists():
            existing = _read_project_file(path)
        project_id = str(raw_id)
    else:
        project_id = uuid.uuid4().hex[:12]
        path = _project_path(project_id)

    session_id = str(payload.get("session_id") or "")
    if session_id and not _is_safe_id(session_id):
        raise ValueError("不正なセッションIDです。")

    orig_name = str(payload.get("original_filename") or "").strip()
    default_name = Path(orig_name).stem if orig_name else "無題プロジェクト"
    name = str(payload.get("name") or "").strip() or default_name

    now = _now_iso()
    created_at = str((existing or {}).get("created_at") or now)

    record: Dict[str, Any] = {
        "version": PROJECT_SCHEMA_VERSION,
        "project_id": project_id,
        "name": name,
        "created_at": created_at,
        "updated_at": now,
        "session_id": session_id,
        "original_filename": orig_name,
        "has_video": bool(payload.get("has_video")),
        "duration": float(payload.get("duration") or 0.0),
        "separated": bool(payload.get("separated")),
        "transcribed": bool(payload.get("transcribed")),
        "process_mode": str(payload.get("process_mode") or "vocal_extract"),
        "model_name": str(payload.get("model_name") or "uvr_mdx_net_inst_hq_5"),
        "strength": int(payload.get("strength") if payload.get("strength") is not None else 85),
        "mixer": payload.get("mixer") if isinstance(payload.get("mixer"), dict) else {},
        "transcript": payload.get("transcript") if isinstance(payload.get("transcript"), dict) else {},
        "translation": payload.get("translation") if isinstance(payload.get("translation"), dict) else {},
        "settings": payload.get("settings") if isinstance(payload.get("settings"), dict) else {},
    }

    _write_json_atomic(path, record)

    all_records = _load_all_project_records()
    session_counts: Dict[str, int] = {}
    for rec in all_records:
        sid = str(rec.get("session_id") or "")
        if sid:
            session_counts[sid] = session_counts.get(sid, 0) + 1

    return {
        "project": record,
        "summary": _build_summary(record, session_counts),
    }


def get_project(project_id: str) -> Dict[str, Any]:
    """プロジェクト詳細と、Tempセッションが存在する場合のメディアURL復元情報を返す。"""
    path = _project_path(project_id)
    if not path.exists():
        raise FileNotFoundError("指定されたプロジェクトが見つかりません。")
    record = _read_project_file(path)
    if not record:
        raise ValueError("プロジェクトファイルが破損しています。")

    session_id = str(record.get("session_id") or "")
    exists, file_count, total_bytes, total_mb = _inspect_session_temp(session_id)

    all_records = _load_all_project_records()
    ref_count = sum(1 for r in all_records if str(r.get("session_id") or "") == session_id) if session_id else 0

    media: Dict[str, Any] = {
        "session_exists": exists,
        "original_audio_url": None,
        "video_preview_url": None,
        "track_a_url": None,
        "track_b_url": None,
        "peaks_a": [],
        "peaks_b": [],
        "separated_files_exist": False,
        "file_size_mb": 0.0,
        "audio_sr": 0,
        "video_codec": "",
        "duration": float(record.get("duration") or 0.0),
        "has_video": bool(record.get("has_video")),
    }

    if exists:
        s_dir = TEMP_PREVIEW_DIR / session_id
        meta_path = s_dir / "session_meta.json"
        meta: Dict[str, Any] = {}
        if meta_path.exists():
            try:
                loaded = json.loads(meta_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    meta = loaded
            except Exception as e:
                print(f"[ProjectManager Warning] session_meta.json 読込失敗 ({session_id}): {e}")

        orig_audio_file = str(meta.get("original_audio_file") or "original_48k.wav")
        if (s_dir / orig_audio_file).is_file():
            media["original_audio_url"] = f"/api/media/{session_id}/{orig_audio_file}"

        video_preview_file = meta.get("video_preview_file") or ("video_preview.mp4" if (s_dir / "video_preview.mp4").is_file() else None)
        if video_preview_file and (s_dir / str(video_preview_file)).is_file():
            media["video_preview_url"] = f"/api/media/{session_id}/{video_preview_file}"

        track_a_file = str(meta.get("track_a_file") or "track_a_preview.wav")
        track_b_file = str(meta.get("track_b_file") or "track_b_preview.wav")
        if (s_dir / track_a_file).is_file() and (s_dir / track_b_file).is_file():
            bust = uuid.uuid4().hex[:6]
            media["track_a_url"] = f"/api/media/{session_id}/{track_a_file}?t={bust}"
            media["track_b_url"] = f"/api/media/{session_id}/{track_b_file}?t={bust}"
            media["separated_files_exist"] = True

        if isinstance(meta.get("peaks_a"), list):
            media["peaks_a"] = meta["peaks_a"]
        if isinstance(meta.get("peaks_b"), list):
            media["peaks_b"] = meta["peaks_b"]

        if meta.get("file_size_bytes"):
            media["file_size_mb"] = round(float(meta["file_size_bytes"]) / (1024 * 1024), 2)
        media["audio_sr"] = int(meta.get("audio_sr") or 0)
        media["video_codec"] = str(meta.get("video_codec") or "")
        if meta.get("duration") is not None:
            media["duration"] = float(meta["duration"])
        if meta.get("has_video") is not None:
            media["has_video"] = bool(meta["has_video"])

    return {
        "project": record,
        "session_exists": exists,
        "temp_files": file_count,
        "temp_bytes": total_bytes,
        "temp_mb": total_mb,
        "shared_session": ref_count > 1,
        "media": media,
    }


def delete_project(
    project_id: str,
    delete_temp: bool = True,
    current_session_id: Optional[str] = None,
) -> Dict[str, Any]:
    """プロジェクト履歴を削除し、安全条件を満たせば関連 Temp フォルダも削除する。"""
    path = _project_path(project_id)
    if not path.exists():
        raise FileNotFoundError("指定されたプロジェクトが見つかりません。")

    record = _read_project_file(path) or {}
    session_id = str(record.get("session_id") or "")
    name = str(record.get("name") or project_id)

    # 削除前に他プロジェクトが同じ session_id を参照していないか確認する
    other_refs = False
    if session_id:
        for p in PROJECTS_DIR.glob("*.json"):
            if p.resolve() == path.resolve():
                continue
            other = _read_project_file(p)
            if other and str(other.get("session_id") or "") == session_id:
                other_refs = True
                break

    path.unlink()

    temp_deleted = False
    deleted_temp_files = 0
    deleted_temp_mb = 0.0
    temp_skipped_reason: Optional[str] = None

    if not delete_temp:
        temp_skipped_reason = "disabled"
    elif not session_id or not _is_safe_id(session_id):
        temp_skipped_reason = "missing"
    elif current_session_id and session_id == current_session_id:
        temp_skipped_reason = "current_session"
    elif other_refs:
        temp_skipped_reason = "shared_session"
    else:
        exists, file_count, _total_bytes, total_mb = _inspect_session_temp(session_id)
        if not exists:
            temp_skipped_reason = "missing"
        else:
            s_dir = TEMP_PREVIEW_DIR / session_id
            shutil.rmtree(s_dir, ignore_errors=False)
            temp_deleted = True
            deleted_temp_files = file_count
            deleted_temp_mb = total_mb

    return {
        "deleted_project_id": project_id,
        "deleted_name": name,
        "session_id": session_id,
        "temp_deleted": temp_deleted,
        "deleted_temp_files": deleted_temp_files,
        "deleted_temp_mb": deleted_temp_mb,
        "temp_skipped_reason": temp_skipped_reason,
    }


def open_projects_folder() -> bool:
    """Windows エクスプローラーで projects フォルダを開く。"""
    PROJECTS_DIR.mkdir(parents=True, exist_ok=True)
    try:
        os.startfile(str(PROJECTS_DIR))
        return True
    except Exception as e:
        print(f"[ProjectManager Warning] フォルダを開けませんでした: {e}")
        return False
