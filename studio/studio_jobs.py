"""Atelier R スタジオ（app.py から分割。挙動変更なしのリファクタリング）。"""
from __future__ import annotations

import atexit
import base64
import ctypes
import hashlib
import hmac
import io
import json
import mimetypes
import os
import random
import re
import secrets
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import studio_creator
import studio_postprocess
from studio_core import FINISH_ENGINE, FINISH_EXE, FINISH_MAX_SIDE, FINISH_MODELS, OUTPUT_DIR, QUEUE_LIMIT, _finish_lock, _jobs, _jobs_lock, _progress_state, _refine_jobs, _refine_lock, _stage, comfy_json, output_image_file, output_image_path, write_json_atomic


def finish_job(prompt_id: str) -> None:
    with _jobs_lock:
        job = _jobs.get(prompt_id)
        if job is not None:
            job["finished"] = True
        _progress_state.pop(prompt_id, None)
        _stage.pop(prompt_id, None)
    # 後処理の控えも一緒に片づける（エラー／取消の経路でも残さない）。
    with _refine_lock:
        _refine_jobs.pop(prompt_id, None)


def reconcile_studio_jobs() -> None:
    """画面を閉じたあとも、描き終わった分の待ち枠を戻す。"""
    with _jobs_lock:
        pending_ids = [
            prompt_id
            for prompt_id, job in _jobs.items()
            if job.get("source") == "studio" and not job.get("finished") and not job.get("pending")
        ]
    if not pending_ids:
        return
    try:
        queue = comfy_json("GET", "/queue", timeout=5)
    except RuntimeError:
        return
    live: set[str] = set()
    for bucket in ("queue_running", "queue_pending"):
        for item in queue.get(bucket) or []:
            if isinstance(item, (list, tuple)) and len(item) > 1:
                live.add(str(item[1]))
    for prompt_id in pending_ids:
        if prompt_id in live:
            continue
        try:
            history = comfy_json("GET", "/history/" + urllib.parse.quote(prompt_id), timeout=5)
        except RuntimeError:
            continue
        if history.get(prompt_id):
            # 後処理（顔リファイン等）が残っているジョブは、job_status に決着を任せる。
            with _refine_lock:
                has_refine = prompt_id in _refine_jobs
            if has_refine:
                job_status(prompt_id)
            else:
                finish_job(prompt_id)


def reserve_studio_job() -> str:
    reconcile_studio_jobs()
    token = f"pending-{uuid.uuid4().hex}"
    with _jobs_lock:
        waiting = sum(
            1
            for job in _jobs.values()
            if job.get("source") == "studio" and not job.get("finished")
        )
        if waiting >= QUEUE_LIMIT:
            raise ValueError("待ちは 10 件までです。描き終わるまで、追加は待ってください。")
        _jobs[token] = {
            "seed": 0,
            "created": time.time(),
            "source": "studio",
            "finished": False,
            "pending": True,
        }
    return token


def cancel_studio_job(token: str) -> None:
    with _jobs_lock:
        _jobs.pop(token, None)


_PROMPT_ID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


def queue_prompt_ids(queue: dict, bucket: str) -> set[str]:
    found: set[str] = set()
    for item in queue.get(bucket) or []:
        if isinstance(item, (list, tuple)) and len(item) > 1:
            found.add(str(item[1]))
    return found


def cancel_prompt(prompt_id: str) -> dict:
    if not _PROMPT_ID.fullmatch(prompt_id):
        raise ValueError("取り消す待ちが見つかりません。")
    with _jobs_lock:
        known = _jobs.get(prompt_id)
    if not known or known.get("source") != "studio":
        raise ValueError("取り消す待ちが見つかりません。")
    try:
        queue = comfy_json("GET", "/queue", timeout=10)
    except RuntimeError as error:
        raise ValueError("画像エンジンに接続できませんでした。") from error
    if not isinstance(queue, dict):
        raise ValueError("画像エンジンの様子を確認できませんでした。")
    running = prompt_id in queue_prompt_ids(queue, "queue_running")
    pending = prompt_id in queue_prompt_ids(queue, "queue_pending")
    if pending or running:
        try:
            comfy_json("POST", "/queue", {"delete": [prompt_id]}, timeout=10)
        except RuntimeError as error:
            if not running:
                raise ValueError("待ちを取り消せませんでした。") from error
    if running:
        try:
            comfy_json("POST", "/interrupt", {"prompt_id": prompt_id}, timeout=10)
        except RuntimeError:
            try:
                comfy_json("POST", "/interrupt", timeout=10)
            except RuntimeError as error:
                raise ValueError("描いている絵を止められませんでした。") from error
    finish_job(prompt_id)
    return {"ok": True, "running": running}


def studio_is_drawing() -> bool:
    try:
        queue = comfy_json("GET", "/queue", timeout=8)
    except RuntimeError:
        return False
    if not isinstance(queue, dict):
        return False
    return bool(queue.get("queue_running") or queue.get("queue_pending"))


def parse_finish_color(value: object) -> tuple[int, int, int]:
    text = str(value or "").strip()
    if text.startswith("#"):
        text = text[1:]
    if len(text) != 6 or any(char not in "0123456789abcdefABCDEF" for char in text):
        raise ValueError("透明にする色は、カラーピッカーで選んでください。")
    return tuple(int(text[index:index + 2], 16) for index in (0, 2, 4))


def apply_chroma_key(path: Path, color: tuple[int, int, int], threshold: int) -> None:
    import numpy as np
    from PIL import Image

    image = Image.open(path).convert("RGBA")
    pixels = np.array(image)
    diff = pixels[:, :, :3].astype(np.int16) - np.array(color, dtype=np.int16)
    distance = np.square(diff).sum(axis=2)
    limit = threshold * threshold * 3
    pixels[distance <= limit] = (0, 0, 0, 0)
    Image.fromarray(pixels, "RGBA").save(path, "PNG")


def finish_destination(source: Path, scale: int, clear: bool) -> Path:
    parts = []
    if scale:
        parts.append(f"x{scale}")
    if clear:
        parts.append("clear")
    tag = "_".join(parts)
    folder = source.parent
    candidate = folder / f"{source.stem}_{tag}.png"
    number = 2
    while candidate.exists():
        candidate = folder / f"{source.stem}_{tag}_{number}.png"
        number += 1
    return candidate


def image_payload(path: Path) -> dict:
    relative = path.relative_to(OUTPUT_DIR.resolve())
    subfolder = "" if relative.parent.as_posix() == "." else relative.parent.as_posix()
    query = urllib.parse.urlencode({
        "filename": path.name,
        "subfolder": subfolder,
        "type": "output",
    })
    width, height = 0, 0
    from PIL import Image

    with Image.open(path) as image:
        width, height = image.size
    return {
        "url": "/api/image?" + query,
        "filename": path.name,
        "subfolder": subfolder,
        "path": str(path),
        "width": width,
        "height": height,
    }


def finish_output_image(body: object) -> dict:
    if not isinstance(body, dict):
        raise ValueError("送信内容を確認してください。")
    if not _finish_lock.acquire(blocking=False):
        raise ValueError("いま別の絵を仕上げています。終わるまで待ってください。")
    try:
        return run_finish(body)
    finally:
        _finish_lock.release()


def run_finish(body: dict) -> dict:
    try:
        scale = int(body.get("scale") or 0)
    except (TypeError, ValueError) as error:
        raise ValueError("拡大倍率を確認してください。") from error
    if scale not in {0, 2, 3, 4}:
        raise ValueError("拡大は 2倍、3倍、4倍から選んでください。")
    clear = bool(body.get("clear"))
    if scale == 0 and not clear:
        raise ValueError("拡大か、色を透明にするか、どちらかを選んでください。")
    model_key = str(body.get("model") or "anime")
    model_name = FINISH_MODELS.get(model_key)
    if scale and model_name is None:
        raise ValueError("拡大の向きを選んでください。")
    try:
        threshold = int(body.get("threshold") if body.get("threshold") is not None else 15)
    except (TypeError, ValueError) as error:
        raise ValueError("色の近い範囲を確認してください。") from error
    if threshold < 0 or threshold > 80:
        raise ValueError("色の近い範囲は 0 から 80 にしてください。")
    color = parse_finish_color(body.get("color") or "#ffffff") if clear else (255, 255, 255)
    source = output_image_file(body)[0]
    from PIL import Image

    with Image.open(source) as image:
        width, height = image.size
    if scale and max(width * scale, height * scale) > FINISH_MAX_SIDE:
        raise ValueError("この絵をその倍率で拡大すると大きすぎます。倍率を下げるか、小さい絵で試してください。")
    if studio_is_drawing():
        raise ValueError("いま絵を描いています。描き終わってから、もう一度押してください。")
    if scale and not FINISH_EXE.is_file():
        raise ValueError("拡大エンジンが見つかりません。programming フォルダの i-upscaling に realesrgan-ncnn-vulkan.exe があるか確認してください。")
    destination = finish_destination(source, scale, clear)
    try:
        if scale:
            command = [
                str(FINISH_EXE),
                "-i", str(source),
                "-o", str(destination),
                "-n", model_name,
                "-s", str(scale),
            ]
            try:
                subprocess.run(
                    command,
                    cwd=str(FINISH_ENGINE),
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    check=True,
                    timeout=900,
                )
            except subprocess.TimeoutExpired as error:
                raise ValueError("拡大に時間がかかりすぎたので止めました。倍率を下げてもう一度試してください。") from error
            except subprocess.CalledProcessError as error:
                detail = (error.stderr or error.stdout or "").strip().splitlines()
                tail = detail[-1] if detail else "拡大エンジンが止まりました。"
                raise ValueError(f"拡大できませんでした。{tail[:180]}") from error
        else:
            with Image.open(source) as image:
                image.convert("RGBA").save(destination, "PNG")
        if clear:
            apply_chroma_key(destination, color, threshold)
    except Exception:
        if destination.is_file() and destination != source:
            destination.unlink(missing_ok=True)
        raise
    return {"ok": True, "image": image_payload(destination)}


def delete_output_images(items: object) -> dict:
    if not isinstance(items, list) or not items:
        raise ValueError("削除する絵を選んでください。")
    if len(items) > 40:
        raise ValueError("一度に消せるのは 40 枚までです。")
    deleted = []
    missing = []
    failed = []
    for item in items:
        try:
            path = output_image_path(item)
        except ValueError as error:
            failed.append({"error": str(error)})
            continue
        relative = path.relative_to(OUTPUT_DIR.resolve())
        record = {
            "filename": path.name,
            "subfolder": "" if relative.parent.as_posix() == "." else relative.parent.as_posix(),
        }
        if not path.is_file():
            missing.append(record)
            continue
        try:
            path.unlink()
        except OSError:
            failed.append({**record, "error": "ファイルを消せませんでした。開いているときは閉じてから、もう一度押してください。"})
            continue
        deleted.append(record)
    if deleted:
        # 消えた作品のフレーム適用も一緒に片づける（work_frames.json にキーが残り続けないように）。
        # フレームのキーは直下の作品名だけなので、サブフォルダ側の削除では触らない。
        with studio_creator._frames_lock:
            state = studio_creator.read_work_frames()
            changed = False
            for record in deleted:
                if record["subfolder"]:
                    continue
                if state["applied"].pop(record["filename"], None) is not None:
                    changed = True
            if changed:
                write_json_atomic(studio_creator.FRAMES_PATH, state)
    if not deleted and not missing and failed:
        raise ValueError(str(failed[0].get("error") or "絵を消せませんでした。"))
    return {"deleted": deleted, "missing": missing, "failed": failed}


def trim_jobs() -> None:
    if len(_jobs) <= 40:
        return
    finished = sorted(
        ((key, job) for key, job in _jobs.items() if job.get("finished")),
        key=lambda item: item[1]["created"],
    )
    overflow = len(_jobs) - 40
    for key, _job in finished[:overflow]:
        _jobs.pop(key, None)
        _progress_state.pop(key, None)
        _stage.pop(key, None)
        with _refine_lock:
            _refine_jobs.pop(key, None)


def running_status(prompt_id: str, known: dict) -> dict:
    with _jobs_lock:
        progress = dict(_progress_state.get(prompt_id) or {})
        stage = _stage.get(prompt_id, "準備しています")
    value = int(progress.get("value") or 0)
    maximum = int(progress.get("max") or 0)
    return {
        "state": "running",
        "seed": known["seed"],
        "value": value,
        "max": maximum,
        "stage": stage,
    }


def remember_job(prompt_id: str, seed: int, source: str, token: str | None = None, summary: dict | None = None) -> None:
    with _jobs_lock:
        if token:
            _jobs.pop(token, None)
        record = {
            "seed": seed,
            "created": time.time(),
            "source": source,
            "finished": False,
        }
        if summary:
            record["summary"] = summary
        _jobs[prompt_id] = record
        trim_jobs()


def job_summary(body: dict, size, mode: str) -> dict:
    """キューのタスクカードに出すための生成条件の控え。表示専用で、生成の挙動には影響しない。"""
    try:
        count = int(body.get("count") or 1)
    except (TypeError, ValueError):
        count = 1
    return {
        "prompt": str(body.get("prompt") or "")[:300],
        "checkpoint": str(body.get("checkpoint") or ""),
        "mode": mode,
        "count": count,
        "width": size[0] if size else None,
        "height": size[1] if size else None,
    }


def job_list() -> dict:
    """生成画面のキュー表示用に、終わっていないジョブの一覧を返す（読み取り専用）。"""
    reconcile_studio_jobs()
    with _jobs_lock:
        pending = [
            (prompt_id, dict(job))
            for prompt_id, job in _jobs.items()
            if not prompt_id.startswith("pending-") and not job.get("finished")
        ]
    if not pending:
        return {"jobs": []}
    try:
        queue = comfy_json("GET", "/queue", timeout=5)
    except RuntimeError:
        queue = {}
    if not isinstance(queue, dict):
        queue = {}
    running_ids = queue_prompt_ids(queue, "queue_running")
    pending_order: dict[str, int] = {}
    for item in queue.get("queue_pending") or []:
        if isinstance(item, (list, tuple)) and len(item) > 1:
            pending_order.setdefault(str(item[1]), len(pending_order) + 1)
    result = []
    for prompt_id, job in sorted(pending, key=lambda pair: pair[1].get("created", 0), reverse=True):
        entry = {
            "prompt_id": prompt_id,
            "source": job.get("source") or "",
            "seed": job.get("seed"),
            "created": job.get("created"),
            "summary": job.get("summary") or {},
        }
        if prompt_id in running_ids:
            status = running_status(prompt_id, job)
            entry.update({"state": "running", "stage": status["stage"], "value": status["value"], "max": status["max"]})
        elif prompt_id in pending_order:
            entry.update({"state": "queued", "position": pending_order[prompt_id]})
        else:
            # キューに無いのに終わっていないものは、履歴で決着を確認する。
            try:
                history = comfy_json("GET", "/history/" + urllib.parse.quote(prompt_id), timeout=5)
            except RuntimeError:
                history = {}
            item = history.get(prompt_id) if isinstance(history, dict) else None
            if not item:
                entry.update({"state": "running", "stage": "準備しています", "value": 0, "max": 0})
                result.append(entry)
                continue
            status = item.get("status") or {}
            if status.get("status_str") == "error":
                message = "生成に失敗しました。"
                for msg in status.get("messages") or []:
                    if isinstance(msg, list) and len(msg) > 1 and isinstance(msg[1], dict):
                        message = str(msg[1].get("exception_message") or message)
                finish_job(prompt_id)
                entry.update({"state": "error", "message": message})
                result.append(entry)
                continue
            if status.get("completed"):
                # 後処理が残っている間は、job_status の進捗（顔を整えています等）を出す。
                with _refine_lock:
                    has_refine = prompt_id in _refine_jobs
                if not has_refine:
                    finish_job(prompt_id)
                    continue
                detail = job_status(prompt_id)
                if detail["state"] == "running":
                    entry.update({"state": "running", "stage": detail.get("stage", "準備しています"), "value": detail.get("value", 0), "max": detail.get("max", 0)})
                    result.append(entry)
                elif detail["state"] == "error":
                    entry.update({"state": "error", "message": detail.get("message", "生成に失敗しました。")})
                    result.append(entry)
                continue
            entry.update({"state": "running", "stage": "準備しています", "value": 0, "max": 0})
        result.append(entry)
    return {"jobs": result}


def job_status(prompt_id: str) -> dict:
    with _jobs_lock:
        known = _jobs.get(prompt_id)
    if known is None:
        return {"state": "missing"}
    try:
        history = comfy_json("GET", "/history/" + urllib.parse.quote(prompt_id), timeout=10)
    except RuntimeError as error:
        return {"state": "error", "message": str(error)}
    item = history.get(prompt_id)
    if not item:
        return running_status(prompt_id, known)
    status = item.get("status") or {}
    if status.get("status_str") == "error":
        message = "生成に失敗しました。"
        for entry in status.get("messages") or []:
            if isinstance(entry, list) and len(entry) > 1 and isinstance(entry[1], dict):
                message = str(entry[1].get("exception_message") or message)
        finish_job(prompt_id)
        return {"state": "error", "message": message, "seed": known["seed"]}
    images = []
    extra_videos = []
    for node in (item.get("outputs") or {}).values():
        for image in node.get("images") or []:
            filename = image.get("filename") or ""
            if not filename or Path(filename).name != filename:
                continue
            query = urllib.parse.urlencode(
                {
                    "filename": filename,
                    "subfolder": image.get("subfolder") or "",
                    "type": image.get("type") or "output",
                }
            )
            if Path(filename).suffix.lower() in {".mp4", ".webm", ".mov", ".mkv"}:
                extra_videos.append({"url": "/api/video-file?" + query, "filename": filename, "subfolder": image.get("subfolder") or ""})
                continue
            folder = OUTPUT_DIR / (image.get("subfolder") or "")
            images.append({
                "url": "/api/image?" + query,
                "filename": filename,
                "subfolder": image.get("subfolder") or "",
                "path": str(folder / filename),
            })
    videos = []
    for node in (item.get("outputs") or {}).values():
        for video in node.get("videos") or []:
            filename = video.get("filename") or ""
            if not filename or Path(filename).name != filename:
                continue
            query = urllib.parse.urlencode(
                {
                    "filename": filename,
                    "subfolder": video.get("subfolder") or "",
                    "type": video.get("type") or "output",
                }
            )
            videos.append({"url": "/api/video-file?" + query, "filename": filename, "subfolder": video.get("subfolder") or ""})
    videos = videos + extra_videos
    if not images and not videos and not status.get("completed"):
        return running_status(prompt_id, known)
    if images and studio_postprocess.face_refine_pending(prompt_id, images):
        with _jobs_lock:
            _stage[prompt_id] = studio_postprocess.postprocess_stage(prompt_id)
        return running_status(prompt_id, known)
    finish_job(prompt_id)
    folders = {image["subfolder"] for image in images}
    saved_dir = OUTPUT_DIR / folders.pop() if len(folders) == 1 else OUTPUT_DIR
    return {"state": "done", "seed": known["seed"], "images": images, "videos": videos, "output_dir": str(saved_dir)}
