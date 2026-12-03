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
import studio_civitai
import studio_generate
from studio_core import CARDS_PATH, CHECKPOINT_NAMES, COMFY_DIR, LORA_CATALOG, LORA_NAMES_PATH, OUTPUT_DIR, PREVIEW_DIR, RATIOS, ROOT, TRIGGER_EXTRAS_PATH, _cards_lock, _lora_names_lock, _trigger_extras_lock, comfy_is_up, comfy_json, read_extra_words, write_json_atomic


def clean_trigger_word(word: str) -> str:
    return " ".join(str(word or "").replace("\u3000", " ").split())


def read_trigger_extras() -> dict[str, list[str]]:
    if not TRIGGER_EXTRAS_PATH.is_file():
        return {}
    try:
        loaded = json.loads(TRIGGER_EXTRAS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(loaded, dict):
        return {}
    extras: dict[str, list[str]] = {}
    for name, words in loaded.items():
        if not isinstance(name, str) or not isinstance(words, list):
            continue
        cleaned = []
        seen: set[str] = set()
        for word in words:
            text = clean_trigger_word(str(word or ""))
            if not text or text.lower() in seen:
                continue
            seen.add(text.lower())
            cleaned.append(text)
            if len(cleaned) >= 20:
                break
        if cleaned:
            extras[name] = cleaned
    return extras


def write_trigger_extras(extras: dict[str, list[str]]) -> None:
    temporary = TRIGGER_EXTRAS_PATH.with_suffix(".json.saving")
    temporary.write_text(json.dumps(extras, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, TRIGGER_EXTRAS_PATH)


def lora_trigger_list(meta: dict, file_name: str = "") -> list[str]:
    """学習で覚えた呼び方を先頭に、あとから登録した呼び方を続ける。"""
    learned = clean_trigger_word(str(meta.get("atelier_trigger") or ""))
    stored: list[str] = []
    raw = meta.get("atelier_triggers") if isinstance(meta, dict) else ""
    if isinstance(raw, str) and raw:
        try:
            loaded = json.loads(raw)
        except json.JSONDecodeError:
            loaded = []
        if isinstance(loaded, list):
            stored.extend(str(item or "") for item in loaded)
    if file_name:
        stored.extend(read_trigger_extras().get(file_name, []))
    extras: list[str] = []
    seen = {learned.lower()} if learned else set()
    for item in stored:
        text = clean_trigger_word(str(item or ""))
        if not text or text.lower() in seen:
            continue
        seen.add(text.lower())
        extras.append(text)
        if len(extras) >= 20:
            break
    return ([learned] if learned else []) + extras


def change_lora_triggers(name: str, word: str, *, remove: bool = False) -> dict:
    """どの LoRA にも、プロンプトへ入れる呼び方を1つ足す。重みのファイルは書き換えない。"""
    text = clean_trigger_word(word)
    if not text or len(text) > 80 or any(char in text for char in "\r\n\\"):
        raise ValueError("呼び方は、1〜80文字で入力してください。")
    if Path(name).name != name or not name.lower().endswith(".safetensors"):
        raise ValueError("LoRA が見つかりません。")
    path = model_file("loras", name)
    if path is None:
        raise ValueError("LoRA が見つかりません。")
    header = read_safetensors_header(path)
    meta = header.get("__metadata__") if isinstance(header, dict) else None
    if not isinstance(meta, dict):
        meta = {}
    learned = clean_trigger_word(str(meta.get("atelier_trigger") or ""))
    catalog = LORA_CATALOG.get(path.name, {})
    fixed = []
    for item in catalog.get("triggers") or []:
        word_text = clean_trigger_word(str(item or ""))
        if word_text and word_text.lower() not in {entry.lower() for entry in fixed}:
            fixed.append(word_text)
    with _trigger_extras_lock:
        all_extras = read_trigger_extras()
        current = lora_trigger_list(meta, path.name)
        extras = [item for item in current if item.lower() != learned.lower()]
        known = {item.lower() for item in current}
        known.update(item.lower() for item in fixed)
        key = text.lower()
        if remove:
            if learned and key == learned.lower():
                raise ValueError("学習で覚えた呼び方は、ここからは外せません。")
            if key in {item.lower() for item in fixed}:
                raise ValueError("最初から入っている呼び方は、ここからは外せません。")
            if key not in {item.lower() for item in extras}:
                raise ValueError("その呼び方は、この LoRA にありません。")
            extras = [item for item in extras if item.lower() != key]
        else:
            if key in known:
                raise ValueError("その呼び方は、すでにこの LoRA にあります。")
            if len(extras) >= 20:
                raise ValueError("あとから足せる呼び方は20個までです。")
            extras.append(text)
        if extras:
            all_extras[path.name] = extras
        else:
            all_extras.pop(path.name, None)
        try:
            write_trigger_extras(all_extras)
        except OSError as error:
            raise ValueError("呼び方を保存できませんでした。しばらくしてから、もう一度押してください。") from error
    studio_generate._private_word_cache["at"] = 0
    triggers = listed_lora_triggers(meta, path.name)
    return {
        "id": path.name,
        "trigger": triggers[0] if triggers else "",
        "triggers": triggers,
        "extra_triggers": read_trigger_extras().get(path.name, []),
    }


def read_lora_names() -> dict[str, str]:
    if not LORA_NAMES_PATH.is_file():
        return {}
    try:
        loaded = json.loads(LORA_NAMES_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(loaded, dict):
        return {}
    names: dict[str, str] = {}
    for file_name, label in loaded.items():
        text = clean_trigger_word(str(label or ""))
        if isinstance(file_name, str) and text:
            names[file_name] = text
    return names


def lora_display_name(file_name: str, meta: dict | None) -> str:
    override = read_lora_names().get(file_name, "")
    if override:
        return override
    if isinstance(meta, dict) and meta.get("atelier_name"):
        return str(meta["atelier_name"])
    return Path(file_name).stem


def set_lora_name(name: str, label: str) -> dict:
    """画面に出す名前だけを変える。LoRA のファイル自体は書き換えない。"""
    text = clean_trigger_word(label)
    if not text or len(text) > 40 or any(char in text for char in "\r\n\\"):
        raise ValueError("表示名は、1〜40文字にしてください。")
    if Path(name).name != name or not name.lower().endswith(".safetensors"):
        raise ValueError("LoRA が見つかりません。")
    path = model_file("loras", name)
    if path is None:
        raise ValueError("LoRA が見つかりません。")
    with _lora_names_lock:
        names = read_lora_names()
        names[path.name] = text
        temporary = LORA_NAMES_PATH.with_suffix(".json.saving")
        try:
            temporary.write_text(json.dumps(names, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            os.replace(temporary, LORA_NAMES_PATH)
        except OSError as error:
            temporary.unlink(missing_ok=True)
            raise ValueError("表示名を保存できませんでした。しばらくしてから、もう一度押してください。") from error
    return {"id": path.name, "name": text}


def set_lora_negative(name: str, negative: str) -> dict:
    """LoRA を選んだときに使う避けたい内容。空なら、画面のいつもの文に戻す。"""
    if Path(name).name != name or not name.lower().endswith(".safetensors"):
        raise ValueError("LoRA が見つかりません。")
    if model_file("loras", name) is None:
        raise ValueError("LoRA が見つかりません。")
    text = str(negative or "").replace("\r\n", "\n").replace("\r", "\n").strip()[:4000]
    with _cards_lock:
        cards = read_cards()
        bucket = cards.setdefault("loras", {})
        current = bucket.get(name) if isinstance(bucket.get(name), dict) else {}
        stored = dict(current)
        if text:
            stored["negative"] = text
        else:
            stored.pop("negative", None)
        if stored:
            bucket[name] = stored
        else:
            bucket.pop(name, None)
        temporary = CARDS_PATH.with_suffix(".json.saving")
        try:
            temporary.write_text(json.dumps(cards, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            os.replace(temporary, CARDS_PATH)
        except OSError as error:
            temporary.unlink(missing_ok=True)
            raise ValueError("避けたい内容を保存できませんでした。しばらくしてから、もう一度押してください。") from error
    return {"ok": True, "id": name, "negative": text}


def delete_atelier_lora(name: str) -> dict:
    """この画面で保存した LoRA のファイルと、表示名、呼び方、サムネイルを消す。"""
    if Path(name).name != name or not name.lower().endswith(".safetensors"):
        raise ValueError("LoRA が見つかりません。")
    path = model_file("loras", name)
    if path is None:
        raise ValueError("LoRA が見つかりません。")
    header = read_safetensors_header(path)
    meta = header.get("__metadata__") if isinstance(header, dict) else None
    if not isinstance(meta, dict) or (not meta.get("atelier_name") and not meta.get("atelier_trigger")):
        raise ValueError("この画面で保存した LoRA だけ削除できます。")
    try:
        path.unlink()
    except OSError as error:
        raise ValueError("ファイルを削除できませんでした。学習中なら、終わってからもう一度押してください。") from error
    try:
        with _lora_names_lock:
            names = read_lora_names()
            if names.pop(path.name, None) is not None:
                temporary = LORA_NAMES_PATH.with_suffix(".json.saving")
                temporary.write_text(json.dumps(names, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                os.replace(temporary, LORA_NAMES_PATH)
        with _trigger_extras_lock:
            extras = read_trigger_extras()
            if path.name in extras:
                extras.pop(path.name, None)
                write_trigger_extras(extras)
        with _cards_lock:
            cards = read_cards()
            bucket = cards.setdefault("loras", {})
            current = bucket.pop(path.name, None) if isinstance(bucket, dict) else None
            cards["loras"] = bucket if isinstance(bucket, dict) else {}
            write_json_atomic(CARDS_PATH, cards)
        if isinstance(current, dict):
            preview_name = Path(str(current.get("preview") or "")).name
            preview = (PREVIEW_DIR / preview_name).resolve()
            if preview_name and preview.is_file() and preview.parent == PREVIEW_DIR.resolve():
                preview.unlink(missing_ok=True)
    except OSError:
        pass
    studio_generate._private_word_cache["at"] = 0
    return {"ok": True, "id": path.name}


def read_cards() -> dict:
    empty = {"checkpoints": {}, "loras": {}}
    if not CARDS_PATH.is_file():
        return empty
    try:
        data = json.loads(CARDS_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return empty
    if not isinstance(data, dict):
        return empty
    cards = {}
    for kind in ("checkpoints", "loras"):
        bucket = data.get(kind)
        cards[kind] = bucket if isinstance(bucket, dict) else {}
    return cards


def public_preview(stored: str, fallback: str = "") -> str:
    name = Path(stored).name if stored else ""
    preview = PREVIEW_DIR / name
    if name and preview.is_file():
        return "/previews/" + name
    if fallback.startswith("/") and ".." not in fallback:
        return fallback
    return ""


def card_fields(cards: dict, kind: str, model_id: str, fallback: str = "") -> dict:
    item = (cards.get(kind) or {}).get(model_id) or {}
    if not isinstance(item, dict):
        item = {}
    url = str(item.get("url") or "").strip()
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        url = ""
    fields = {
        "preview": public_preview(str(item.get("preview") or ""), fallback),
        "url": url,
    }
    if kind == "loras":
        # 空なら画面側が、いつもの避けたい内容を使う。
        fields["negative"] = str(item.get("negative") or "").replace("\r", "").strip()[:4000]
    return fields


def parse_multipart(body: bytes, boundary: str) -> dict:
    marker = b"--" + boundary.encode("utf-8")
    fields: dict = {}
    for chunk in body.split(marker):
        chunk = chunk.strip(b"\r\n")
        if not chunk or chunk == b"--":
            continue
        if chunk.endswith(b"--"):
            chunk = chunk[:-2].rstrip(b"\r\n")
        header, sep, data = chunk.partition(b"\r\n\r\n")
        if not sep:
            continue
        if data.endswith(b"\r\n"):
            data = data[:-2]
        disposition = header.decode("utf-8", "replace")
        name = ""
        filename = ""
        for piece in disposition.split(";"):
            piece = piece.strip()
            if piece.startswith("name="):
                name = piece[5:].strip('"')
            elif piece.startswith("filename="):
                filename = piece[9:].strip('"')
        if not name:
            continue
        if filename:
            fields[name] = {"filename": Path(filename).name, "data": data}
        else:
            fields[name] = data.decode("utf-8", "replace")
    return fields


def write_preview(kind: str, model_id: str, data: bytes) -> str:
    if len(data) > 5_000_000:
        raise ValueError("画像が大きすぎます。5MBまでです。")
    is_png = data.startswith(b"\x89PNG\r\n\x1a\n")
    is_jpeg = data.startswith(b"\xff\xd8\xff")
    is_webp = data.startswith(b"RIFF") and data[8:12] == b"WEBP"
    if not (is_png or is_jpeg or is_webp):
        raise ValueError("画像は PNG、JPEG、WebP にしてください。")
    from PIL import Image

    try:
        image = Image.open(io.BytesIO(data))
        image = image.convert("RGB")
    except Exception as error:
        raise ValueError("画像を読めませんでした。") from error
    image.thumbnail((640, 800))
    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
    name = hashlib.sha256(f"{kind}:{model_id}".encode()).hexdigest()[:20] + ".jpg"
    image.save(PREVIEW_DIR / name, "JPEG", quality=85)
    return name


def known_model_ids(kind: str) -> set[str]:
    path = "/models/checkpoints" if kind == "checkpoints" else "/models/loras"
    names = comfy_json("GET", path)
    if not isinstance(names, list):
        return set()
    known = {name for name in names if isinstance(name, str)}
    if kind == "checkpoints":
        known |= {item["id"] for item in unet_options(known)}
    return known


def save_model_card(kind: str, model_id: str, url: str, image: bytes | None) -> dict:
    if kind not in {"checkpoints", "loras"}:
        raise ValueError("種類を確認してください。")
    if not model_id or Path(model_id).name != model_id:
        raise ValueError("モデル名を確認してください。")
    if model_id not in known_model_ids(kind):
        raise ValueError("そのファイルは一覧にありません。")
    url = url.strip()
    if url:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc or len(url) > 500:
            raise ValueError("詳細のURLは http か https のページにしてください。")
    with _cards_lock:
        cards = read_cards()
        bucket = cards.setdefault(kind, {})
        current = bucket.get(model_id) if isinstance(bucket.get(model_id), dict) else {}
        preview_name = str(current.get("preview") or "")
        if image:
            preview_name = write_preview(kind, model_id, image)
        elif not preview_name and not url:
            raise ValueError("画像か、ダウンロード元のURLを入れてください。")
        # 避けたい内容など、サムネイル以外の項目は残す。
        stored = dict(current)
        stored["preview"] = preview_name
        stored["url"] = url
        bucket[model_id] = stored
        write_json_atomic(CARDS_PATH, cards)
    fallback = LORA_CATALOG.get(model_id, {}).get("preview", "") if kind == "loras" else ""
    shown = card_fields({"checkpoints": {}, "loras": {}, kind: {model_id: bucket[model_id]}}, kind, model_id, fallback)
    return {"ok": True, "preview": shown["preview"], "url": shown["url"]}


# ---- ベースモデルの判定（FLUX / SDXL / SD1.5 など） ----
# safetensors の先頭にあるヘッダー（メタデータとテンソル名）だけを読んで判定する。
# 結果は (パス, サイズ, 更新時刻) ごとに base_model_cache.json へ覚えておく。
BASE_CACHE_PATH = Path(__file__).resolve().parent / "base_model_cache.json"
BASE_LABELS = {
    "flux2": "FLUX.2",
    "flux": "FLUX.1",
    "sdxl": "SDXL",
    "sd3": "SD3",
    "sd2": "SD2.x",
    "sd15": "SD1.5",
    "unknown": "不明",
}
BASE_ORDER = ["flux2", "flux", "sdxl", "sd3", "sd2", "sd15", "unknown"]
FLUX_DEFAULT_STEPS = 20
FLUX_DEFAULT_GUIDANCE = 3.5
# FLUX.2 Klein は分離構成（diffusion_models / text_encoders / vae）。公式ワークフローの値に合わせる。
#   蒸留版: 4 ステップ、cfg 1.0、ネガティブは ConditioningZeroOut
#   base 版: 20 ステップ、cfg 5.0、ネガティブあり
FLUX2_DISTILLED = {"steps": 4, "cfg": 1.0}
FLUX2_BASE = {"steps": 20, "cfg": 5.0}
# SDXL の steps プリセット（エージェント / 画面で共用）。未指定時の既定だけ経路で異なる。
SDXL_AGENT_STEPS = {8, 20, 28}
SDXL_LIGHTNING_LORA = "sdxl_lightning_8step_lora.safetensors"
SDXL_AGENT_SAMPLER = {
    8: {"steps": 8, "cfg": 1.8, "sampler_name": "euler", "scheduler": "sgm_uniform"},
    20: {"steps": 20, "cfg": 5.5, "sampler_name": "dpmpp_2m", "scheduler": "karras"},
    28: {"steps": 28, "cfg": 5.5, "sampler_name": "euler_ancestral", "scheduler": "normal"},
}
# txt_in の入力幅から、組み合わせるテキストエンコーダーを決める（Klein 4B は Qwen3 4B、9B は Qwen3 8B）。
FLUX2_TEXT_ENCODERS = {7680: "qwen_3_4b", 12288: "qwen_3_8b"}
UNET_NAMES = {
    "flux-2-klein-4b-fp8.safetensors": "FLUX.2 Klein 4B",
    "flux-2-klein-4b.safetensors": "FLUX.2 Klein 4B",
    "flux-2-klein-base-4b.safetensors": "FLUX.2 Klein 4B Base",
    "flux-2-klein-base-4b-fp8.safetensors": "FLUX.2 Klein 4B Base",
}
_base_lock = threading.Lock()
_base_cache: dict | None = None
_folder_cache: dict = {"at": 0.0, "paths": {}}


def model_folders(kind: str) -> list[Path]:
    """ComfyUI が実際に見ているフォルダ（extra_model_paths.yaml を含む）を返す。"""
    now = time.time()
    if now - _folder_cache["at"] > 60 or kind not in _folder_cache["paths"]:
        try:
            data = comfy_json("GET", "/internal/folder_paths", timeout=5)
            if isinstance(data, dict):
                _folder_cache["paths"] = {
                    key: [str(item) for item in value if isinstance(item, str)]
                    for key, value in data.items()
                    if isinstance(value, list)
                }
                _folder_cache["at"] = now
        except RuntimeError:
            pass
    found = [Path(item) for item in _folder_cache["paths"].get(kind, [])]
    if not found:
        found = [COMFY_DIR / "models" / kind]
        if kind == "checkpoints":
            found.append(ROOT / "Lora" / "chekpoint")
        elif kind == "loras":
            found.append(ROOT / "models" / "loras")
    return found


def model_file(kind: str, name: str) -> Path | None:
    for folder in model_folders(kind):
        path = folder / name
        if path.is_file():
            return path
    return None


def read_safetensors_header(path: Path) -> dict | None:
    try:
        with path.open("rb") as handle:
            head = handle.read(8)
            if len(head) != 8:
                return None
            size = struct.unpack("<Q", head)[0]
            if size <= 0 or size > 100_000_000:
                return None
            data = json.loads(handle.read(size).decode("utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


def base_from_text(text: str) -> str:
    # 判定の実体は _base_key_of に一本化（Civitai 側の civitai_base_key と同じ語彙で判定する）。
    return studio_civitai._base_key_of(text)


def cross_attention_base(header: dict) -> str:
    """LoRA の attn2 の to_k の入力幅で SDXL(2048) / SD2(1024) / SD1.5(768) を見分ける。"""
    for key, value in header.items():
        low = key.lower()
        if "attn2" not in low or "to_k" not in low:
            continue
        if not ("lora_down" in low or "lora_a" in low or "lora.down" in low):
            continue
        shape = value.get("shape") if isinstance(value, dict) else None
        if isinstance(shape, list) and len(shape) >= 2:
            width = shape[-1]
            if width == 2048:
                return "sdxl"
            if width == 1024:
                return "sd2"
            if width == 768:
                return "sd15"
    return ""


def detect_base(kind: str, header: dict | None) -> str:
    if not header:
        return "unknown"
    meta = header.get("__metadata__") if isinstance(header.get("__metadata__"), dict) else {}
    for field in ("ss_base_model_version", "modelspec.architecture"):
        found = base_from_text(str(meta.get(field) or ""))
        if found:
            return found
    keys = [key for key in header if key != "__metadata__"]
    if any("double_stream_modulation" in key or "single_stream_modulation" in key for key in keys):
        return "flux2"
    if any("double_blocks" in key or "single_blocks" in key or "single_transformer_blocks" in key for key in keys):
        return "flux"
    if any("joint_blocks" in key for key in keys):
        return "sd3"
    if kind == "checkpoints":
        if any(key.startswith("conditioner.embedders.") or key.startswith("model.diffusion_model.label_emb") for key in keys):
            return "sdxl"
        if any(key.startswith("cond_stage_model.model.transformer") for key in keys):
            return "sd2"
        if any(key.startswith("cond_stage_model.transformer") for key in keys):
            return "sd15"
        return "unknown"
    if any(key.startswith("lora_transformer_") or key.startswith("transformer.") for key in keys):
        return "flux"
    if any(key.startswith("lora_te1_") or key.startswith("lora_te2_") or "text_encoder_2" in key for key in keys):
        return "sdxl"
    return cross_attention_base(header) or "unknown"


def _load_base_cache() -> dict:
    global _base_cache
    if _base_cache is None:
        try:
            data = json.loads(BASE_CACHE_PATH.read_text(encoding="utf-8"))
            _base_cache = data if isinstance(data, dict) else {}
        except (OSError, json.JSONDecodeError):
            _base_cache = {}
    return _base_cache


def txt_in_width(header: dict | None) -> int:
    if not header:
        return 0
    for key, value in header.items():
        if key.endswith("txt_in.weight") and isinstance(value, dict):
            shape = value.get("shape")
            if isinstance(shape, list) and len(shape) == 2:
                return int(shape[1])
    return 0


def model_info(kind: str, name: str) -> dict:
    """ベースモデル（と、分離構成のモデルなら txt_in の幅）。結果はキャッシュする。"""
    unknown = {"base": "unknown", "txt_in": 0}
    path = model_file(kind, name)
    if path is None or path.suffix.lower() != ".safetensors":
        return unknown
    try:
        stat = path.stat()
    except OSError:
        return unknown
    stamp = f"{stat.st_size}:{stat.st_mtime_ns}"
    key = f"{kind}|{path}"
    with _base_lock:
        cache = _load_base_cache()
        item = cache.get(key)
        if (
            isinstance(item, dict)
            and item.get("stamp") == stamp
            and item.get("base") in BASE_LABELS
            and (kind != "diffusion_models" or "txt_in" in item)
        ):
            return {"base": item["base"], "txt_in": int(item.get("txt_in") or 0)}
    header = read_safetensors_header(path)
    entry = {"stamp": stamp, "base": detect_base(kind, header)}
    if kind == "diffusion_models":
        entry["txt_in"] = txt_in_width(header)
    with _base_lock:
        cache = _load_base_cache()
        cache[key] = entry
        try:
            BASE_CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass
    return {"base": entry["base"], "txt_in": int(entry.get("txt_in") or 0)}


def model_base(kind: str, name: str) -> str:
    return model_info(kind, name)["base"]


def pick_file(names: list, prefix: str) -> str:
    """prefix で始まるファイルのうち、fp4 などの特殊版より素の版を優先する。"""
    if not prefix:
        return ""
    found = [name for name in names if isinstance(name, str) and Path(name).name.lower().startswith(prefix)]
    found.sort(key=lambda name: (Path(name).name.lower() != f"{prefix}.safetensors", "fp4" in name.lower(), name))
    return found[0] if found else ""


def unet_options(skip: set[str]) -> list[dict]:
    """diffusion_models のうち、Atelier R でグラフを組める FLUX.2 Klein を選択肢にする。"""
    try:
        unets = comfy_json("GET", "/models/diffusion_models")
        encoders = comfy_json("GET", "/models/text_encoders")
        vaes = comfy_json("GET", "/models/vae")
    except RuntimeError:
        return []
    if not isinstance(unets, list):
        return []
    encoders = encoders if isinstance(encoders, list) else []
    vaes = vaes if isinstance(vaes, list) else []
    found = []
    for name in unets:
        if not isinstance(name, str) or name in skip:
            continue
        info = model_info("diffusion_models", name)
        if info["base"] != "flux2":
            continue
        encoder = pick_file(encoders, FLUX2_TEXT_ENCODERS.get(info["txt_in"], ""))
        vae = pick_file(vaes, "flux2-vae")
        if not encoder or not vae:
            continue
        distilled = "base" not in Path(name).stem.lower().split("-")
        found.append({
            "id": name,
            "name": UNET_NAMES.get(name, Path(name).stem),
            "base": "flux2",
            "base_label": BASE_LABELS["flux2"],
            "folder": "diffusion_models",
            "text_encoder": encoder,
            "vae": vae,
            "distilled": distilled,
            "uses_negative": not distilled,
            "default_steps": (FLUX2_DISTILLED if distilled else FLUX2_BASE)["steps"],
        })
    return found


def base_fields(kind: str, name: str) -> dict:
    base = model_base(kind, name)
    return {"base": base, "base_label": BASE_LABELS.get(base, BASE_LABELS["unknown"])}


def lora_fits(checkpoint_base: str, lora_base: str) -> bool:
    """はっきり別のベースモデル用と分かる LoRA だけを外す。不明なものは使う。"""
    if checkpoint_base == "unknown" or lora_base == "unknown":
        return True
    return checkpoint_base == lora_base


def listed_lora_triggers(meta: dict, name: str) -> list[str]:
    """カタログの呼び方の後ろに、画面から足した呼び方を続ける。"""
    catalog = LORA_CATALOG.get(name, {})
    triggers = []
    seen: set[str] = set()
    for item in catalog.get("triggers") or []:
        text = clean_trigger_word(str(item or ""))
        if not text or text.lower() in seen:
            continue
        seen.add(text.lower())
        triggers.append(text)
    for item in lora_trigger_list(meta, name):
        if item.lower() in seen:
            continue
        seen.add(item.lower())
        triggers.append(item)
    return triggers


def lora_listing(name: str) -> dict:
    """カタログに無い LoRA でも、学習時に保存した呼び方を画面へ出す。"""
    catalog = LORA_CATALOG.get(name, {})
    label = catalog.get("name") or Path(name).stem
    path = model_file("loras", name)
    header = read_safetensors_header(path) if path else None
    meta = header.get("__metadata__") if isinstance(header, dict) and isinstance(header.get("__metadata__"), dict) else {}
    triggers = listed_lora_triggers(meta, name)
    if not catalog.get("name") and meta.get("atelier_name"):
        label = str(meta["atelier_name"])
    override = read_lora_names().get(name, "")
    if override:
        label = override
    return {
        "name": label,
        "triggers": triggers,
        "extra_triggers": read_trigger_extras().get(name, []),
        "shared": catalog.get("shared", []),
        "outfits": catalog.get("outfits", []),
    }


def list_options() -> dict:
    not_ready = {
        "ready": False,
        "checkpoints": [],
        "loras": [],
        "ratios": RATIOS,
        "output_dir": str(OUTPUT_DIR),
        "extra_words": read_extra_words(),
    }
    if not comfy_is_up():
        return not_ready
    try:
        checkpoints = comfy_json("GET", "/models/checkpoints")
        loras = comfy_json("GET", "/models/loras")
    except RuntimeError:
        return not_ready
    cards = read_cards()
    return {
        "ready": True,
        "checkpoints": [
            {
                "id": name,
                "name": CHECKPOINT_NAMES.get(name, Path(name).stem),
                **card_fields(cards, "checkpoints", name),
                **base_fields("checkpoints", name),
            }
            for name in checkpoints
        ] + [
            {**item, **card_fields(cards, "checkpoints", item["id"])}
            for item in unet_options({name for name in checkpoints if isinstance(name, str)})
        ],
        "loras": [
            {
                "id": name,
                **lora_listing(name),
                **card_fields(cards, "loras", name, LORA_CATALOG.get(name, {}).get("preview", "")),
                **base_fields("loras", name),
            }
            for name in loras
        ],
        "ratios": RATIOS,
        "output_dir": str(OUTPUT_DIR),
        "extra_words": read_extra_words(),
        "base_groups": [{"id": key, "label": BASE_LABELS[key]} for key in BASE_ORDER],
        "flux_defaults": {"steps": FLUX_DEFAULT_STEPS, "guidance": FLUX_DEFAULT_GUIDANCE},
    }
