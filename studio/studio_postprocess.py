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
import studio_generate
from studio_core import CLIENT_ID, COLOR_GRADE_V4_ANCHORS, COLOR_GRADE_V4_FEATHER, COLOR_GRADE_V4_HUE_HIGH, COLOR_GRADE_V4_HUE_LOW, COLOR_GRADE_V4_OTHER_SCALE, COLOR_GRADE_V5_ANCHORS, FACE_DETECT_MODEL_PATH, FACE_DETECT_THRESHOLD, FACE_REFINE_DENOISE, FACE_REFINE_EYE_SUFFIX, FACE_REFINE_TARGET_SIDE, OUTPUT_DIR, _face_session_lock, _refine_jobs, _refine_lock, comfy_json

# 顔検出セッションのキャッシュ（このモジュール内でのみ使う。分割前は同一ファイル内の変数だった）。
_face_session = None


def _face_detect_session():
    global _face_session
    with _face_session_lock:
        if _face_session is None:
            import onnxruntime as ort

            _face_session = ort.InferenceSession(
                str(FACE_DETECT_MODEL_PATH), providers=["CPUExecutionProvider"]
            )
        return _face_session


def detect_anime_faces(image_rgb) -> list[tuple[int, int, int, int]]:
    """アニメ顔の検出（deepghs/anime_face_detection v1.4_n）。(x, y, w, h) を面積の大きい順に返す。"""
    import cv2
    import numpy as np

    height, width = image_rgb.shape[:2]
    size = 640
    scale = min(size / width, size / height)
    new_w = int(round(width * scale))
    new_h = int(round(height * scale))
    resized = cv2.resize(image_rgb, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
    canvas = np.full((size, size, 3), 114, dtype=np.uint8)
    dx = (size - new_w) // 2
    dy = (size - new_h) // 2
    canvas[dy:dy + new_h, dx:dx + new_w] = resized
    blob = (canvas.astype(np.float32) / 255.0).transpose(2, 0, 1)[None]
    session = _face_detect_session()
    output = session.run(None, {session.get_inputs()[0].name: blob})[0]
    pred = output[0].T
    scores = pred[:, 4]
    keep_mask = scores > FACE_DETECT_THRESHOLD
    pred = pred[keep_mask]
    scores = scores[keep_mask]
    if len(pred) == 0:
        return []
    cx, cy, bw, bh = pred[:, 0], pred[:, 1], pred[:, 2], pred[:, 3]
    boxes = np.stack([cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2], axis=1)
    # 簡易 NMS
    areas = (boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1])
    order = scores.argsort()[::-1]
    picked: list[int] = []
    while order.size > 0:
        i = int(order[0])
        picked.append(i)
        rest = order[1:]
        if rest.size == 0:
            break
        xx1 = np.maximum(boxes[i, 0], boxes[rest, 0])
        yy1 = np.maximum(boxes[i, 1], boxes[rest, 1])
        xx2 = np.minimum(boxes[i, 2], boxes[rest, 2])
        yy2 = np.minimum(boxes[i, 3], boxes[rest, 3])
        inter = np.maximum(0, xx2 - xx1) * np.maximum(0, yy2 - yy1)
        iou = inter / (areas[i] + areas[rest] - inter + 1e-9)
        order = rest[iou <= 0.45]
    found = []
    for i in picked:
        x1 = (boxes[i, 0] - dx) / scale
        y1 = (boxes[i, 1] - dy) / scale
        x2 = (boxes[i, 2] - dx) / scale
        y2 = (boxes[i, 3] - dy) / scale
        found.append((
            max(0, int(round(x1))),
            max(0, int(round(y1))),
            max(1, int(round(x2 - x1))),
            max(1, int(round(y2 - y1))),
        ))
    found.sort(key=lambda box: box[2] * box[3], reverse=True)
    return found


def face_refine_spec(spec: dict, source: str, width: int, height: int) -> dict:
    """元の生成 spec から、顔の切り出し用の img2img spec を作る。"""
    refined = dict(spec)
    prompt = str(spec.get("prompt") or "")
    if "detailed eyes" not in prompt:
        prompt = (prompt + FACE_REFINE_EYE_SUFFIX)[:4000]
    refined.update({
        "prompt": prompt,
        "seed": (int(spec.get("seed") or 0) + 101) % (2 ** 32),
        "count": 1,
        "width": width,
        "height": height,
        "out_width": width,
        "out_height": height,
        "draw_width": width,
        "draw_height": height,
        "source": source,
        "denoise": FACE_REFINE_DENOISE,
    })
    return refined


def interrupt_comfy_prompt(prompt_id: str) -> None:
    """待ちが外れた Comfy 側の prompt を止める（キュー削除＋実行中なら interrupt）。失敗しても呼び出し側は続行する。"""
    try:
        comfy_json("POST", "/queue", {"delete": [prompt_id]}, timeout=10)
    except RuntimeError:
        pass
    try:
        comfy_json("POST", "/interrupt", {"prompt_id": prompt_id}, timeout=10)
    except RuntimeError:
        pass


def wait_comfy_history(prompt_id: str, timeout: float = 300.0) -> dict | None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            history = comfy_json("GET", "/history/" + urllib.parse.quote(prompt_id), timeout=10)
        except RuntimeError:
            history = {}
        item = history.get(prompt_id)
        if item:
            status = item.get("status") or {}
            if status.get("status_str") == "error":
                return None
            if status.get("completed"):
                return item
        time.sleep(2)
    return None


def refine_image_faces(path: Path, spec: dict) -> bool:
    """生成済み画像の一番大きな顔を描き直して貼り戻す。飛ばした場合は False。"""
    import numpy as np
    from PIL import Image, ImageDraw, ImageFilter
    from PIL.PngImagePlugin import PngInfo

    if not FACE_DETECT_MODEL_PATH.is_file():
        return False
    image = Image.open(path).convert("RGB")
    saved_info = {key: value for key, value in image.info.items() if isinstance(value, str)}
    width, height = image.size
    boxes = detect_anime_faces(np.asarray(image))
    if not boxes:
        return False
    x, y, w, h = boxes[0]
    # 顔の約 2 倍の範囲（片側に顔の半分ずつの余白）を切り出す。
    cx0 = max(0, x - w // 2) // 8 * 8
    cy0 = max(0, y - h // 2) // 8 * 8
    cx1 = min(width, (min(width, x + w + w // 2) + 7) // 8 * 8)
    cy1 = min(height, (min(height, y + h + h // 2) + 7) // 8 * 8)
    crop_w, crop_h = cx1 - cx0, cy1 - cy0
    if crop_w < 64 or crop_h < 64:
        return False
    crop = image.crop((cx0, cy0, cx1, cy1))
    scale = FACE_REFINE_TARGET_SIDE / max(crop_w, crop_h)
    if scale > 1.0:
        draw_w = max(64, int(round(crop_w * scale / 8)) * 8)
        draw_h = max(64, int(round(crop_h * scale / 8)) * 8)
    else:
        draw_w, draw_h = crop_w, crop_h
    work = crop.resize((draw_w, draw_h), Image.Resampling.LANCZOS) if (draw_w, draw_h) != (crop_w, crop_h) else crop
    refine_dir = OUTPUT_DIR / "muse" / "refine"
    refine_dir.mkdir(parents=True, exist_ok=True)
    crop_path = refine_dir / f"facecrop_{uuid.uuid4().hex[:12]}.png"
    work.save(crop_path)
    refined_path: Path | None = None
    try:
        annotation = f"muse/refine/{crop_path.name} [output]"
        graph = studio_generate.build_vary(face_refine_spec(spec, annotation, draw_w, draw_h), "muse/refine")
        result = comfy_json("POST", "/prompt", {"prompt": graph, "client_id": CLIENT_ID})
        refine_prompt_id = result.get("prompt_id")
        if not refine_prompt_id or result.get("node_errors"):
            return False
        item = wait_comfy_history(refine_prompt_id)
        if item is None:
            # 待ちがタイムアウト／エラーのときは、Comfy 側に残った prompt も止める。
            interrupt_comfy_prompt(refine_prompt_id)
            return False
        for node in (item.get("outputs") or {}).values():
            for image_info in node.get("images") or []:
                filename = image_info.get("filename") or ""
                if filename and Path(filename).name == filename:
                    refined_path = OUTPUT_DIR / (image_info.get("subfolder") or "") / filename
        if refined_path is None or not refined_path.is_file():
            return False
        refined = Image.open(refined_path).convert("RGB").resize((crop_w, crop_h), Image.Resampling.LANCZOS)
        feather = max(8, min(crop_w, crop_h) // 10)
        mask = Image.new("L", (crop_w, crop_h), 0)
        ImageDraw.Draw(mask).rectangle([feather, feather, crop_w - feather, crop_h - feather], fill=255)
        mask = mask.filter(ImageFilter.GaussianBlur(feather / 2))
        image.paste(refined, (cx0, cy0), mask)
        if path.suffix.lower() == ".png" and saved_info:
            pnginfo = PngInfo()
            for key, value in saved_info.items():
                pnginfo.add_text(key, value)
            image.save(path, pnginfo=pnginfo)
        else:
            image.save(path)
        return True
    finally:
        crop_path.unlink(missing_ok=True)
        if refined_path is not None:
            refined_path.unlink(missing_ok=True)


def apply_color_grade(path: Path, grade: str) -> bool:
    """生成済み画像に色グレーディングをかける。彩度だけを操作し、色相・明度には触らない。"""
    grade_anchors = {"v4": COLOR_GRADE_V4_ANCHORS, "v5": COLOR_GRADE_V5_ANCHORS}
    anchors = grade_anchors.get(grade)
    if anchors is None:
        return False
    import numpy as np
    from PIL import Image
    from PIL.PngImagePlugin import PngInfo

    image = Image.open(path)
    saved_info = {key: value for key, value in image.info.items() if isinstance(value, str)}
    hsv = np.asarray(image.convert("RGB").convert("HSV")).astype(np.float32)
    hue_deg = hsv[..., 0] * (360.0 / 255.0)
    sat = hsv[..., 1]
    anchor_in = np.array([point[0] for point in anchors], dtype=np.float32)
    anchor_out = np.array([point[1] for point in anchors], dtype=np.float32)
    curved = np.interp(sat, anchor_in, anchor_out)
    scaled = sat * COLOR_GRADE_V4_OTHER_SCALE
    low = COLOR_GRADE_V4_HUE_LOW
    high = COLOR_GRADE_V4_HUE_HIGH
    feather = COLOR_GRADE_V4_FEATHER
    weight = np.clip(
        np.minimum(hue_deg - (low - feather), (high + feather) - hue_deg) / feather,
        0.0,
        1.0,
    )
    hsv[..., 1] = np.clip(np.rint(weight * curved + (1.0 - weight) * scaled), 0, 255)
    result = Image.fromarray(hsv.astype(np.uint8), "HSV").convert("RGB")
    if path.suffix.lower() == ".png" and saved_info:
        pnginfo = PngInfo()
        for key, value in saved_info.items():
            pnginfo.add_text(key, value)
        result.save(path, pnginfo=pnginfo)
    else:
        result.save(path)
    return True


def postprocess_stage(prompt_id: str) -> str:
    with _refine_lock:
        entry = _refine_jobs.get(prompt_id)
    if entry is not None and entry.get("grade") and not entry.get("refine", True):
        return "色味を整えています"
    return "顔を整えています"


def run_face_refine(prompt_id: str) -> None:
    with _refine_lock:
        entry = _refine_jobs.get(prompt_id)
    if entry is None:
        return
    try:
        for image_path in entry.get("images") or []:
            target = Path(image_path)
            if entry.get("refine", True):
                try:
                    refine_image_faces(target, entry["spec"])
                except Exception as error:  # リファインの失敗で生成全体は落とさない。
                    print(f"顔リファインを飛ばしました: {error}", flush=True)
            grade = entry.get("grade")
            if grade:
                try:
                    apply_color_grade(target, grade)
                except Exception as error:  # グレーディングの失敗で生成全体は落とさない。
                    print(f"色グレーディングを飛ばしました: {error}", flush=True)
    finally:
        with _refine_lock:
            entry["state"] = "done"


def face_refine_pending(prompt_id: str, images: list) -> bool:
    """顔リファインの対象ジョブで、まだ終わっていなければ True。初回に裏で始める。"""
    with _refine_lock:
        entry = _refine_jobs.get(prompt_id)
        if entry is None:
            return False
        if entry["state"] == "done":
            _refine_jobs.pop(prompt_id, None)
            return False
        if entry["state"] == "waiting":
            entry["state"] = "running"
            entry["images"] = [image["path"] for image in images]
            threading.Thread(target=run_face_refine, args=(prompt_id,), daemon=True).start()
        return True
