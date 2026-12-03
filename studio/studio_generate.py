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
import studio_models
from studio_core import BYTES_PER_PIXEL, COMFY_DIR, DIRECT_LONG_SIDE, EXPAND_NEGATIVE_SUFFIX, EXPAND_PADS, EXPAND_PROMPT_SUFFIX, LORA_CATALOG, MAX_OUTPUT_BYTES, MAX_PIXELS, MAX_SIDE, MIN_SIDE, OUTPUT_DIR, RATIO_BY_ID, VARY_COUNT, VARY_DENOISE, output_image_file, png_size, positive_text, read_extra_words, split_tags, strip_expand_suffix, tag_key


def positive_prompt_in_png(path: Path) -> str:
    try:
        with path.open("rb") as handle:
            if handle.read(8) != b"\x89PNG\r\n\x1a\n":
                return ""
            while True:
                header = handle.read(8)
                if len(header) < 8:
                    return ""
                length, kind = struct.unpack(">I4s", header)
                if length > 20_000_000:
                    return ""
                if kind == b"tEXt":
                    chunk = handle.read(length)
                    handle.read(4)
                    if len(chunk) != length:
                        return ""
                    key, _, value = chunk.partition(b"\x00")
                    if key == b"prompt":
                        return positive_text(value)
                    continue
                if kind == b"IEND":
                    return ""
                handle.seek(length + 4, os.SEEK_CUR)
    except OSError:
        return ""
    return ""


def recent_prompt_tags(limit: int = 36) -> list[list[str]]:
    if not OUTPUT_DIR.is_dir():
        return []
    files = [
        path
        for path in OUTPUT_DIR.glob("studio_*.png")
        if not path.name.startswith("studio_expand_")
    ]
    files.sort(key=lambda path: path.stat().st_mtime, reverse=True)
    found: list[list[str]] = []
    for path in files:
        tags = split_tags(positive_prompt_in_png(path))
        if not tags:
            continue
        found.append(tags)
        if len(found) >= limit:
            break
    return found


def fallback_prompt() -> str:
    base = ["1girl", "solo", "looking at viewer", "soft smile"]
    words = read_extra_words()
    if not words:
        return ", ".join(base + ["simple background"])
    pick_count = min(len(words), random.randint(4, 7))
    return ", ".join(base + random.sample(words, pick_count))


def remix_tags(lists: list[list[str]]) -> str:
    """よく出る言葉は残し、場所が近い言葉だけを別の絵から入れ替えます。"""
    count = len(lists)
    weights = [1.0 - 0.6 * (index / max(count - 1, 1)) for index in range(count)]
    appearances: dict[str, int] = {}
    scores: dict[str, float] = {}
    spellings: dict[str, str] = {}
    position_sum: dict[str, float] = {}
    position_n: dict[str, int] = {}
    for tags, weight in zip(lists, weights):
        seen: set[str] = set()
        for pos, tag in enumerate(tags):
            key = tag_key(tag)
            if not key or key in seen:
                continue
            seen.add(key)
            appearances[key] = appearances.get(key, 0) + 1
            scores[key] = scores.get(key, 0.0) + weight
            position_sum[key] = position_sum.get(key, 0.0) + pos
            position_n[key] = position_n.get(key, 0) + 1
            spellings.setdefault(key, tag)

    total = sum(weights)
    core = {
        key
        for key, score in scores.items()
        if appearances[key] >= 2 and score >= total * 0.42
    }
    if len(core) > 14:
        core = set(sorted(core, key=lambda key: scores[key], reverse=True)[:14])

    def average_pos(key: str) -> float:
        return position_sum[key] / position_n[key]

    originals = {frozenset(tag_key(tag) for tag in tags) for tags in lists}
    pool = [key for key in scores if key not in core]

    def pick_neighbor(key: str, used: set[str]) -> str:
        here = average_pos(key)
        nearby = [
            other
            for other in pool
            if other not in used and abs(average_pos(other) - here) <= 4
        ]
        if not nearby:
            return ""
        return random.choices(nearby, weights=[scores[other] for other in nearby], k=1)[0]

    text = ""
    for _attempt in range(8):
        donor = random.choices(range(count), weights=weights, k=1)[0]
        chosen: list[str] = []
        used: set[str] = set()
        for tag in lists[donor]:
            key = tag_key(tag)
            if not key or key in used:
                continue
            if key not in core and random.random() < 0.55:
                replacement = pick_neighbor(key, used)
                if replacement:
                    key = replacement
                elif random.random() < 0.4:
                    continue
            chosen.append(key)
            used.add(key)
        for key in sorted(core, key=average_pos):
            if key not in used:
                chosen.append(key)
                used.add(key)
        if pool and random.random() < 0.65:
            extras = [key for key in pool if key not in used]
            if extras:
                extra = random.choices(extras, weights=[scores[key] for key in extras], k=1)[0]
                chosen.append(extra)
        chosen.sort(key=average_pos)
        while len(chosen) > 4 and len(", ".join(spellings[key] for key in chosen)) > 1800:
            removable = [key for key in chosen if key not in core]
            if not removable:
                break
            drop = min(removable, key=lambda key: scores[key])
            chosen.remove(drop)
        text = ", ".join(spellings[key] for key in chosen)
        if text and frozenset(chosen) not in originals:
            return text
    if text:
        used_now = {tag_key(tag) for tag in split_tags(text)}
        extras = [word for word in read_extra_words() if tag_key(word) not in used_now]
        if extras:
            return f"{text}, {random.choice(extras)}"
    return text or fallback_prompt()


def matches_hint(tags: list[str], hints: list[str]) -> bool:
    blob = ", ".join(tag_key(tag) for tag in tags)
    return any(hint and hint in blob for hint in hints)


_PRIVATE_LORA_TOKEN = re.compile(r"^[A-Za-z][A-Za-z0-9]*_[A-Za-z0-9]+$")
_private_word_cache: dict = {"at": 0.0, "owners": {}}


def private_lora_token(text: str) -> bool:
    word = text.strip()
    if "\\" in word or _PRIVATE_LORA_TOKEN.fullmatch(word):
        return True
    return bool(re.fullmatch(r"[a-z0-9]{16,}", word))


def add_private_word(owners: dict[str, set[str]], lora_id: str, text: str) -> None:
    key = tag_key(text)
    if key:
        owners.setdefault(key, set()).add(lora_id)


def private_word_owners() -> dict[str, set[str]]:
    """LoRA を足したときだけ意味がある言葉。普通の髪や衣装の言葉は含めません。"""
    now = time.time()
    if now - _private_word_cache["at"] < 30:
        return _private_word_cache["owners"]
    owners: dict[str, set[str]] = {}
    for lora_id, catalog in LORA_CATALOG.items():
        for text in catalog.get("triggers") or []:
            add_private_word(owners, lora_id, str(text))
        for outfit in catalog.get("outfits") or []:
            if not isinstance(outfit, dict):
                continue
            for text in outfit.get("triggers") or []:
                if private_lora_token(str(text)):
                    add_private_word(owners, lora_id, str(text))
    extras = studio_models.read_trigger_extras()
    for folder in studio_models.model_folders("loras"):
        if not folder.is_dir():
            continue
        for path in folder.glob("*.safetensors"):
            header = studio_models.read_safetensors_header(path)
            meta = header.get("__metadata__") if isinstance(header, dict) else None
            if not isinstance(meta, dict):
                meta = {}
            learned = studio_models.clean_trigger_word(str(meta.get("atelier_trigger") or ""))
            for text in extras.get(path.name, []):
                if private_lora_token(text):
                    add_private_word(owners, path.name, text)
            if path.name in LORA_CATALOG:
                continue
            for text in studio_models.lora_trigger_list(meta, path.name):
                if text == learned or private_lora_token(text):
                    add_private_word(owners, path.name, text)
    _private_word_cache["at"] = now
    _private_word_cache["owners"] = owners
    return owners


def active_lora_ids(raw: object) -> set[str]:
    if not isinstance(raw, list):
        return set()
    found: set[str] = set()
    for item in raw:
        name = item if isinstance(item, str) else ""
        if isinstance(item, dict):
            name = str(item.get("id") or "")
        name = str(name).strip()
        if name and Path(name).name == name and len(name) <= 180:
            found.add(name)
        if len(found) >= 8:
            break
    return found


def without_inactive_lora_words(tags: list[str], active: set[str], owners: dict[str, set[str]]) -> list[str]:
    kept = []
    for tag in tags:
        needed = owners.get(tag_key(tag))
        if needed and not (needed & active):
            continue
        kept.append(tag)
    return kept


def build_random_prompt(current: str, hints: list | None = None, loras: list | None = None) -> dict:
    active = active_lora_ids(loras)
    owners = private_word_owners()
    lists = []
    for tags in recent_prompt_tags():
        kept = without_inactive_lora_words(tags, active, owners)
        if kept:
            lists.append(kept)
    clean_hints = []
    for hint in hints or []:
        if isinstance(hint, str):
            key = tag_key(hint)[:200]
            if key and key not in clean_hints:
                clean_hints.append(key)
        if len(clean_hints) >= 8:
            break
    if clean_hints:
        matched = [tags for tags in lists if matches_hint(tags, clean_hints)]
        if len(matched) >= 4:
            lists = matched
    picture_count = len(lists)
    current_tags = without_inactive_lora_words(
        split_tags(strip_expand_suffix(str(current or ""))),
        active,
        owners,
    )
    if current_tags:
        lists = [current_tags, *lists]
    if not lists:
        return {"prompt": fallback_prompt(), "source_count": 0}
    return {"prompt": remix_tags(lists), "source_count": picture_count}


MAX_LORAS = 5
# 画面の「避けたい内容」が空のときに入る文。studio/static/app.js の DEFAULT_NEGATIVE と同じ。
SCREEN_NEGATIVE = (
    "worst quality, low quality, bad anatomy, bad hands, missing fingers, extra digits, "
    "text, watermark, blurry, empty eyes, dull eyes, flat color"
)


def selected_loras(body: dict, lora_ids: set[str]) -> list[tuple[str, float]]:
    raw = body.get("loras")
    if isinstance(raw, list) and raw:
        items = raw
    elif body.get("lora"):
        items = [{"id": body.get("lora"), "strength": body.get("strength", 1)}]
    else:
        items = []
    if len(items) > MAX_LORAS:
        raise ValueError("同時に使える LoRA は 5 つまでです。")
    chosen: list[tuple[str, float]] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("LoRA の選択を確認してください。")
        lora_id = str(item.get("id") or item.get("lora") or "")
        if not lora_id:
            continue
        if lora_id not in lora_ids or lora_id in seen:
            raise ValueError("LoRA の選択を確認してください。")
        try:
            strength = float(item.get("strength") if item.get("strength") is not None else 1)
        except (TypeError, ValueError) as error:
            raise ValueError("LoRA の強さを確認してください。") from error
        if strength < 0 or strength > 2:
            raise ValueError("LoRA の強さは 0 から 2 の間にしてください。")
        seen.add(lora_id)
        chosen.append((lora_id, strength))
    return chosen


def screen_negative(body: dict, loras: list[tuple[str, float]]) -> str:
    """画面と同じ避けたい内容。送られてきた文があればそれを使い、無ければ LoRA 1つの保存文、それ以外はいつもの文。"""
    if "negative" in body and body.get("negative") is not None:
        return str(body.get("negative")).strip()[:4000]
    if len(loras) == 1:
        saved = ((studio_models.read_cards().get("loras") or {}).get(loras[0][0]) or {})
        text = str(saved.get("negative") or "").replace("\r", "").strip()
        if text:
            return text[:4000]
    return SCREEN_NEGATIVE


def align_down(value: float, minimum: int = 64) -> int:
    return max(minimum, int(value) // 8 * 8)


def fit_output(width: int, height: int) -> tuple[int, int]:
    if width <= MAX_SIDE and height <= MAX_SIDE and width * height <= MAX_PIXELS:
        return width, height
    fit = min(MAX_SIDE / width, MAX_SIDE / height, (MAX_PIXELS / (width * height)) ** 0.5)
    return align_down(width * fit), align_down(height * fit)


def ensure_memory(width: int, height: int, count: int) -> None:
    if width * height * count * BYTES_PER_PIXEL > MAX_OUTPUT_BYTES:
        raise ValueError("このサイズと枚数の組み合わせはメモリが足りなくなります。枚数を減らすか、解像度を下げてください。")


def picture_size(path: Path, body: dict) -> tuple[int, int]:
    found = png_size(path)
    if found:
        width, height = found
    else:
        try:
            width = int(body.get("width"))
            height = int(body.get("height"))
        except (TypeError, ValueError) as error:
            raise ValueError("元の絵のサイズを読めませんでした。") from error
    if width < 64 or height < 64 or width > MAX_SIDE or height > MAX_SIDE or width * height > MAX_PIXELS:
        raise ValueError("この絵のサイズでは、別パターンや拡張ができません。")
    return width, height


def expand_layout(width: int, height: int, pad: int) -> dict[str, int]:
    pad = int(pad) // 8 * 8
    room = DIRECT_LONG_SIDE - 2 * pad
    if room < 512:
        pad = (DIRECT_LONG_SIDE - 512) // 2 // 8 * 8
        room = DIRECT_LONG_SIDE - 2 * pad
    scale = min(1.0, room / max(width, height))
    if width >= height:
        content_w = align_down(width * scale)
        content_h = max(64, align_down(height * content_w / width))
    else:
        content_h = align_down(height * scale)
        content_w = max(64, align_down(width * content_h / height))
    while content_w + 2 * pad > DIRECT_LONG_SIDE or content_h + 2 * pad > DIRECT_LONG_SIDE:
        if width >= height and content_w > 64:
            content_w -= 8
            content_h = max(64, align_down(height * content_w / width))
        elif content_h > 64:
            content_h -= 8
            content_w = max(64, align_down(width * content_h / height))
        else:
            break
    draw_w = content_w + 2 * pad
    draw_h = content_h + 2 * pad
    restore = width / content_w
    out_w = max(64, int(round(draw_w * restore / 8)) * 8)
    out_h = max(64, int(round(draw_h * restore / 8)) * 8)
    out_w, out_h = fit_output(out_w, out_h)
    if out_w <= width or out_h <= height:
        raise ValueError("この絵はすでに大きいので、周りを広げる余白が足りません。もう少し小さい絵で試してください。")
    paste_x = max(0, (out_w - width) // 2)
    paste_y = max(0, (out_h - height) // 2)
    short_content = min(content_w, content_h)
    feather = min(160, max(24, pad // 2), max(24, short_content // 4))
    if feather * 2 >= short_content:
        feather = max(8, short_content // 2 - 8)
    blend = min(paste_x, paste_y, max(width, 1) // 5, max(height, 1) // 5)
    return {
        "content_w": content_w,
        "content_h": content_h,
        "pad": pad,
        "draw_w": draw_w,
        "draw_h": draw_h,
        "out_w": out_w,
        "out_h": out_h,
        "feather": feather,
        "paste_x": paste_x,
        "paste_y": paste_y,
        "blend": max(24, blend),
    }


def read_seed(body: dict, *, fresh: bool) -> int:
    if fresh or body.get("seed") in (None, ""):
        return random.randrange(0, 2**32)
    try:
        seed = int(body.get("seed"))
    except (TypeError, ValueError) as error:
        raise ValueError("シードは数字にしてください。") from error
    if seed < 0 or seed > 2**32 - 1:
        raise ValueError("シードの数が範囲の外です。")
    return seed


def fitting_loras(loras: list[tuple[str, float]], checkpoint_base: str, lora_bases: dict) -> list[tuple[str, float]]:
    return [item for item in loras if studio_models.lora_fits(checkpoint_base, lora_bases.get(item[0], "unknown"))]


def skipped_loras(loras: list[tuple[str, float]], checkpoint_base: str, lora_bases: dict) -> list[str]:
    return [item[0] for item in loras if not studio_models.lora_fits(checkpoint_base, lora_bases.get(item[0], "unknown"))]


def flux_tuning(body: dict) -> dict:
    """FLUX のときだけ使う設定。指定がなければ steps 20、guidance 3.5。"""
    try:
        steps = int(body.get("steps") or studio_models.FLUX_DEFAULT_STEPS)
        guidance = float(body.get("guidance") if body.get("guidance") not in (None, "") else studio_models.FLUX_DEFAULT_GUIDANCE)
    except (TypeError, ValueError) as error:
        raise ValueError("FLUX のステップ数とガイダンスを確認してください。") from error
    if not 1 <= steps <= 60:
        raise ValueError("FLUX のステップ数は 1 から 60 にしてください。")
    if not 0 <= guidance <= 10:
        raise ValueError("FLUX のガイダンスは 0 から 10 にしてください。")
    return {"steps": steps, "guidance": guidance}


def sdxl_agent_tuning(body: dict, *, default_steps: int = 8) -> dict:
    """SDXL の steps プリセット（8 / 20 / 28）。未指定時は default_steps（エージェント 8、画面 28）。"""
    raw = body.get("steps")
    if raw is None or raw == "":
        steps = default_steps
    else:
        try:
            steps = int(raw)
        except (TypeError, ValueError) as error:
            raise ValueError("steps は 8 / 20 / 28 のいずれかにしてください。") from error
    if steps not in studio_models.SDXL_AGENT_STEPS:
        raise ValueError("steps は 8 / 20 / 28 のいずれかにしてください。")
    return dict(studio_models.SDXL_AGENT_SAMPLER[steps])


def flux2_tuning(body: dict, entry: dict) -> dict:
    """FLUX.2 Klein の設定。既定は公式ワークフロー（蒸留版 4 ステップ / cfg 1、base 版 20 ステップ / cfg 5）。"""
    preset = studio_models.FLUX2_DISTILLED if entry.get("distilled", True) else studio_models.FLUX2_BASE
    try:
        steps = int(body.get("steps") or preset["steps"])
        cfg = float(body.get("cfg") if body.get("cfg") not in (None, "") else preset["cfg"])
    except (TypeError, ValueError) as error:
        raise ValueError("FLUX.2 のステップ数と cfg を確認してください。") from error
    if not 1 <= steps <= 60:
        raise ValueError("FLUX.2 のステップ数は 1 から 60 にしてください。")
    if not 1 <= cfg <= 10:
        raise ValueError("FLUX.2 の cfg は 1 から 10 にしてください。")
    return {
        "steps": steps,
        "cfg": cfg,
        "unet": {
            "text_encoder": entry["text_encoder"],
            "vae": entry["vae"],
            "distilled": bool(entry.get("distilled", True)),
        },
    }


def generation_inputs(body: dict, mode: str, *, fill_negative: bool = False, for_muse: bool = False) -> dict:
    options = studio_models.list_options()
    if not options["ready"]:
        raise ValueError("画像エンジンの準備がまだです。少し待ってからもう一度押してください。")

    checkpoint_ids = {item["id"] for item in options["checkpoints"]}
    lora_ids = {item["id"] for item in options["loras"]}
    checkpoint = str(body.get("checkpoint") or "")
    if checkpoint not in checkpoint_ids:
        raise ValueError("基礎モデルを選んでください。")
    checkpoint_base = next(
        (item.get("base", "unknown") for item in options["checkpoints"] if item["id"] == checkpoint),
        "unknown",
    )
    lora_bases = {item["id"]: item.get("base", "unknown") for item in options["loras"]}
    tuning = flux_tuning(body) if checkpoint_base == "flux" else {}
    if checkpoint_base == "flux2":
        entry = next(item for item in options["checkpoints"] if item["id"] == checkpoint)
        tuning = flux2_tuning(body, entry)
    # SDXL: 同じプリセット関数を共用。未指定はエージェント=8、画面=28（従来どおり）。
    if checkpoint_base == "sdxl":
        tuning = sdxl_agent_tuning(body, default_steps=8 if for_muse else 28)

    prompt = str(body.get("prompt") or "").strip()
    if not prompt:
        raise ValueError("中央の欄に、描きたい内容を書いてください。")
    if len(prompt) > 4000:
        raise ValueError("文章が長すぎます。4000 文字以内にしてください。")
    chosen_loras = selected_loras(body, lora_ids)
    if fill_negative:
        negative = screen_negative(body, chosen_loras)
    else:
        negative = str(body.get("negative") or "").strip()[:4000]
    fitted = fitting_loras(chosen_loras, checkpoint_base, lora_bases)
    skipped = skipped_loras(chosen_loras, checkpoint_base, lora_bases)
    # steps=8 のときだけ Lightning LoRA をチェックポイント直後（リクエスト LoRA より前）に載せる。
    if checkpoint_base == "sdxl" and tuning.get("steps") == 8:
        fitted = [(studio_models.SDXL_LIGHTNING_LORA, 1.0)] + fitted

    if mode == "couple":
        if checkpoint_base != "sdxl":
            raise ValueError("2人モードはSDXLの基礎モデル専用です。")
        prompt_p1 = str(body.get("prompt_p1") or "").strip()
        prompt_p2 = str(body.get("prompt_p2") or "").strip()
        if not prompt_p1 or not prompt_p2:
            raise ValueError("2人モードでは、キャラ1とキャラ2の欄を両方書いてください。")
        if len(prompt_p1) > 4000 or len(prompt_p2) > 4000:
            raise ValueError("文章が長すぎます。4000 文字以内にしてください。")
        prompt_action = str(body.get("prompt_action") or "").strip()[:4000]
        try:
            split = int(body.get("split") or 50)
        except (TypeError, ValueError) as error:
            raise ValueError("分割位置を確認してください。") from error
        if split < 10 or split > 90:
            raise ValueError("分割位置は 10 から 90 の間で選んでください。")
        swap = bool(body.get("swap") or False)
        width, height = image_size(body)
        try:
            count = int(body.get("count") or 1)
        except (TypeError, ValueError) as error:
            raise ValueError("枚数を確認してください。") from error
        if count < 1 or count > 99:
            raise ValueError("一度に作れる枚数は 1 枚から 99 枚です。")
        ensure_memory(width, height, count)
        draw_width, draw_height = sampling_size(width, height)
        # 2人モードは Lightning LoRA を使わず、画面と同じ 28 steps を既定にする。
        couple_tuning = sdxl_agent_tuning(body, default_steps=28)
        couple_loras = fitting_loras(chosen_loras, checkpoint_base, lora_bases)
        return {
            "checkpoint": checkpoint,
            "base": checkpoint_base,
            "skipped_loras": skipped,
            **couple_tuning,
            "loras": couple_loras,
            "prompt": prompt,
            "negative": negative,
            "seed": read_seed(body, fresh=False),
            "count": count,
            "width": width,
            "height": height,
            "out_width": width,
            "out_height": height,
            "draw_width": draw_width,
            "draw_height": draw_height,
            "prompt_p1": prompt_p1,
            "prompt_p2": prompt_p2,
            "prompt_action": prompt_action,
            "split": split,
            "swap": swap,
        }

    if mode == "create":
        width, height = image_size(body)
        try:
            count = int(body.get("count") or 1)
        except (TypeError, ValueError) as error:
            raise ValueError("枚数を確認してください。") from error
        if count < 1 or count > 99:
            raise ValueError("一度に作れる枚数は 1 枚から 99 枚です。")
        ensure_memory(width, height, count)
        draw_width, draw_height = sampling_size(width, height)
        return {
            "checkpoint": checkpoint,
            "base": checkpoint_base,
            "skipped_loras": skipped,
            **tuning,
            "loras": fitted,
            "prompt": prompt,
            "negative": negative,
            "seed": read_seed(body, fresh=False),
            "count": count,
            "width": width,
            "height": height,
            "out_width": width,
            "out_height": height,
            "draw_width": draw_width,
            "draw_height": draw_height,
        }

    image_path, annotation = output_image_file(body.get("source"))
    width, height = picture_size(image_path, body)
    source_path = str(image_path)
    if mode == "vary":
        draw_width, draw_height = sampling_size(width, height)
        ensure_memory(width, height, VARY_COUNT)
        return {
            "checkpoint": checkpoint,
            "base": checkpoint_base,
            "skipped_loras": skipped,
            **tuning,
            "loras": fitted,
            "prompt": prompt,
            "negative": negative,
            "seed": read_seed(body, fresh=True),
            "count": VARY_COUNT,
            "width": width,
            "height": height,
            "out_width": width,
            "out_height": height,
            "draw_width": draw_width,
            "draw_height": draw_height,
            "source": annotation,
            "denoise": VARY_DENOISE,
        }

    try:
        pad = int(body.get("pad") or 256)
    except (TypeError, ValueError) as error:
        raise ValueError("足す幅を選んでください。") from error
    if pad not in EXPAND_PADS:
        raise ValueError("足す幅を選んでください。")
    layout = expand_layout(width, height, pad)
    ensure_memory(layout["out_w"], layout["out_h"], 1)
    expanded_prompt = f"{prompt}{EXPAND_PROMPT_SUFFIX}"[:4000]
    expanded_negative = f"{negative}{EXPAND_NEGATIVE_SUFFIX}".strip()[:4000]
    return {
        "checkpoint": checkpoint,
        "base": checkpoint_base,
        "skipped_loras": skipped,
        **tuning,
        "loras": fitted,
        "prompt": expanded_prompt,
        "negative": expanded_negative,
        "seed": read_seed(body, fresh=True),
        "count": 1,
        "width": width,
        "height": height,
        "out_width": layout["out_w"],
        "out_height": layout["out_h"],
        "source": annotation,
        "source_path": source_path,
        "layout": layout,
    }


def model_nodes(
    checkpoint: str,
    loras: list[tuple[str, float]],
    base: str = "sdxl",
    unet: dict | None = None,
) -> tuple[dict[str, dict], list]:
    if base == "flux2" and unet:
        # 分離構成: 拡散モデル（1）、テキストエンコーダー（26）、VAE（27）。
        graph: dict[str, dict] = {
            "1": {"class_type": "UNETLoader", "inputs": {"unet_name": checkpoint, "weight_dtype": "default"}},
            "26": {
                "class_type": "CLIPLoader",
                "inputs": {"clip_name": unet["text_encoder"], "type": "flux2", "device": "default"},
            },
            "27": {"class_type": "VAELoader", "inputs": {"vae_name": unet["vae"]}},
        }
        clip_ref = ["26", 0]
    else:
        graph = {
            "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": checkpoint}},
        }
        clip_ref = ["1", 1]
    model_ref = ["1", 0]
    for index, (lora_id, strength) in enumerate(loras):
        node_id = str(20 + index)
        graph[node_id] = {
            "class_type": "LoraLoader",
            "inputs": {
                "model": model_ref,
                "clip": clip_ref,
                "lora_name": lora_id,
                "strength_model": strength,
                "strength_clip": strength,
            },
        }
        model_ref = [node_id, 0]
        clip_ref = [node_id, 1]
    if base in {"flux", "flux2"}:
        # FLUX は CLIPSetLastLayer を使わない。プロンプトは最後の CLIP から直接作る（prompt_clip）。
        return graph, model_ref
    graph["3"] = {
        "class_type": "CLIPSetLastLayer",
        "inputs": {"clip": clip_ref, "stop_at_clip_layer": -2},
    }
    return graph, model_ref


def prompt_clip(graph: dict[str, dict]) -> list:
    """SDXL などは CLIPSetLastLayer（3番）、FLUX は最後の LoRA か、チェックポイントの CLIP。"""
    if "3" in graph:
        return ["3", 0]
    lora_nodes = [int(key) for key, node in graph.items() if node.get("class_type") == "LoraLoader"]
    if lora_nodes:
        return [str(max(lora_nodes)), 1]
    if "26" in graph:
        return ["26", 0]
    return ["1", 1]


def vae_ref(graph: dict[str, dict]) -> list:
    """チェックポイントなら付属の VAE（1番の 2）、分離構成なら VAELoader（27番）。"""
    return ["27", 0] if "27" in graph else ["1", 2]


def add_prompts(graph: dict[str, dict], prompt: str, negative: str, base: str = "sdxl", distilled: bool = True) -> None:
    clip = prompt_clip(graph)
    graph["4"] = {
        "class_type": "CLIPTextEncode",
        "inputs": {"text": prompt, "clip": clip},
    }
    if base == "flux2" and distilled:
        # FLUX.2 Klein 蒸留版の公式ワークフローどおり、ネガティブは ConditioningZeroOut。
        graph["5"] = {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["4", 0]}}
        return
    graph["5"] = {
        "class_type": "CLIPTextEncode",
        # FLUX はネガティブを使わない（cfg 1.0）。公式の例どおり空にする。
        "inputs": {"text": "" if base == "flux" else negative, "clip": clip},
    }


def sampler_size(spec: dict) -> tuple[int, int]:
    layout = spec.get("layout") or {}
    width = spec.get("draw_width") or layout.get("draw_w") or spec.get("width") or 1024
    height = spec.get("draw_height") or layout.get("draw_h") or spec.get("height") or 1024
    return int(width), int(height)


def add_sampler(
    graph: dict[str, dict],
    model_ref: list,
    seed: int,
    latent_ref: list,
    denoise: float,
    spec: dict | None = None,
    *,
    positive_ref: list | None = None,
    negative_ref: list | None = None,
) -> None:
    # positive_ref / negative_ref 未指定時は従来どおり 4 / 5（add_prompts）を使う。
    positive = positive_ref or ["4", 0]
    negative = negative_ref or ["5", 0]
    if spec and spec.get("base") == "flux2":
        width, height = sampler_size(spec)
        graph["28"] = {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler"}}
        graph["29"] = {
            "class_type": "Flux2Scheduler",
            "inputs": {"steps": spec.get("steps", studio_models.FLUX2_DISTILLED["steps"]), "width": width, "height": height},
        }
        sigmas = ["29", 0]
        if denoise < 1:
            graph["30"] = {"class_type": "SplitSigmasDenoise", "inputs": {"sigmas": ["29", 0], "denoise": denoise}}
            sigmas = ["30", 1]
        graph["31"] = {
            "class_type": "CFGGuider",
            "inputs": {
                "model": model_ref,
                "positive": positive,
                "negative": negative,
                "cfg": spec.get("cfg", studio_models.FLUX2_DISTILLED["cfg"]),
            },
        }
        graph["32"] = {"class_type": "RandomNoise", "inputs": {"noise_seed": seed}}
        graph["7"] = {
            "class_type": "SamplerCustomAdvanced",
            "inputs": {
                "noise": ["32", 0],
                "guider": ["31", 0],
                "sampler": ["28", 0],
                "sigmas": sigmas,
                "latent_image": latent_ref,
            },
        }
        graph["8"] = {
            "class_type": "VAEDecode",
            "inputs": {"samples": ["7", 0], "vae": vae_ref(graph)},
        }
        return
    if spec and spec.get("base") == "flux":
        graph["25"] = {
            "class_type": "FluxGuidance",
            "inputs": {"conditioning": ["4", 0], "guidance": spec.get("guidance", studio_models.FLUX_DEFAULT_GUIDANCE)},
        }
        graph["7"] = {
            "class_type": "KSampler",
            "inputs": {
                "model": model_ref,
                "seed": seed,
                "steps": spec.get("steps", studio_models.FLUX_DEFAULT_STEPS),
                "cfg": 1.0,
                "sampler_name": "euler",
                "scheduler": "simple",
                "positive": ["25", 0],
                "negative": negative,
                "latent_image": latent_ref,
                "denoise": denoise,
            },
        }
        graph["8"] = {
            "class_type": "VAEDecode",
            "inputs": {"samples": ["7", 0], "vae": vae_ref(graph)},
        }
        return
    # SDXL 既定は従来どおり 28 / cfg 5.5 / euler_ancestral / normal。
    # spec に steps 等があれば（エージェント / 画面のプリセット）ここで差し替える。
    steps = 28
    cfg = 5.5
    sampler_name = "euler_ancestral"
    scheduler = "normal"
    if spec and spec.get("base") == "sdxl" and "steps" in spec:
        steps = int(spec["steps"])
        cfg = float(spec.get("cfg", 5.5))
        sampler_name = str(spec.get("sampler_name") or sampler_name)
        scheduler = str(spec.get("scheduler") or scheduler)
    graph["7"] = {
        "class_type": "KSampler",
        "inputs": {
            "model": model_ref,
            "seed": seed,
            "steps": steps,
            "cfg": cfg,
            "sampler_name": sampler_name,
            "scheduler": scheduler,
            "positive": positive,
            "negative": negative,
            "latent_image": latent_ref,
            "denoise": denoise,
        },
    }
    graph["8"] = {
        "class_type": "VAEDecode",
        "inputs": {"samples": ["7", 0], "vae": vae_ref(graph)},
    }


def add_scale(graph: dict[str, dict], image_ref: list, width: int, height: int, node_id: str) -> list:
    graph[node_id] = {
        "class_type": "ImageScale",
        "inputs": {
            "image": image_ref,
            "upscale_method": "lanczos",
            "width": width,
            "height": height,
            "crop": "disabled",
        },
    }
    return [node_id, 0]


def add_save(
    graph: dict[str, dict],
    image_ref: list,
    current: tuple[int, int],
    target: tuple[int, int],
    prefix: str,
) -> None:
    if current != target:
        image_ref = add_scale(graph, image_ref, target[0], target[1], "10")
    graph["9"] = {
        "class_type": "SaveImage",
        "inputs": {"images": image_ref, "filename_prefix": prefix},
    }


def build_create(spec: dict, prefix: str) -> dict:
    graph, model_ref = model_nodes(spec["checkpoint"], spec["loras"], spec.get("base", "sdxl"), spec.get("unet"))
    add_prompts(graph, spec["prompt"], spec["negative"], spec.get("base", "sdxl"), (spec.get("unet") or {}).get("distilled", True))
    graph["6"] = {
        "class_type": {"flux": "EmptySD3LatentImage", "flux2": "EmptyFlux2LatentImage"}.get(spec.get("base"), "EmptyLatentImage"),
        "inputs": {
            "width": spec["draw_width"],
            "height": spec["draw_height"],
            "batch_size": spec["count"],
        },
    }
    add_sampler(graph, model_ref, spec["seed"], ["6", 0], 1, spec)
    add_save(
        graph,
        ["8", 0],
        (spec["draw_width"], spec["draw_height"]),
        (spec["out_width"], spec["out_height"]),
        prefix,
    )
    return graph


def build_couple(spec: dict, prefix: str) -> dict:
    # 2人モード: Saya Couple で画面を左右に分け、属性の混ざりを防ぐ。
    graph, model_ref = model_nodes(spec["checkpoint"], spec["loras"], spec.get("base", "sdxl"), spec.get("unet"))
    clip = prompt_clip(graph)
    graph["6"] = {
        "class_type": "EmptyLatentImage",
        "inputs": {
            "width": spec["draw_width"],
            "height": spec["draw_height"],
            "batch_size": spec["count"],
        },
    }
    graph["40"] = {"class_type": "CLIPTextEncode", "inputs": {"text": spec["prompt"], "clip": clip}}
    graph["42"] = {"class_type": "CLIPTextEncode", "inputs": {"text": spec["prompt_p1"], "clip": clip}}
    graph["43"] = {"class_type": "CLIPTextEncode", "inputs": {"text": spec["prompt_p2"], "clip": clip}}
    graph["44"] = {"class_type": "CLIPTextEncode", "inputs": {"text": spec["negative"], "clip": clip}}
    graph["45"] = {
        "class_type": "SayaSplitMask",
        "inputs": {
            "direction": "vertical",
            "split": spec["split"],
            "blur": 0.0,
            "swap": spec["swap"],
            "latent": ["6", 0],
        },
    }
    couple_inputs: dict = {
        "model_1": model_ref,
        "clip": clip,
        "mask_1": ["45", 0],
        "mask_2": ["45", 1],
        "pos_1": ["42", 0],
        "neg_1": ["44", 0],
        "pos_2": ["43", 0],
        "neg_2": ["44", 0],
        "strength_1": 1.0,
        "strength_2": 1.0,
        "main": ["40", 0],
        "solo": False,
        "ownership": "static_split",
    }
    if spec.get("prompt_action"):
        graph["41"] = {"class_type": "CLIPTextEncode", "inputs": {"text": spec["prompt_action"], "clip": clip}}
        couple_inputs["action"] = ["41", 0]
    graph["46"] = {"class_type": "SayaMultiCouple", "inputs": couple_inputs}
    add_sampler(graph, ["46", 0], spec["seed"], ["6", 0], 1, spec, positive_ref=["46", 2], negative_ref=["46", 3])
    add_save(
        graph,
        ["8", 0],
        (spec["draw_width"], spec["draw_height"]),
        (spec["out_width"], spec["out_height"]),
        prefix,
    )
    return graph


def build_vary(spec: dict, prefix: str) -> dict:
    graph, model_ref = model_nodes(spec["checkpoint"], spec["loras"], spec.get("base", "sdxl"), spec.get("unet"))
    add_prompts(graph, spec["prompt"], spec["negative"], spec.get("base", "sdxl"), (spec.get("unet") or {}).get("distilled", True))
    graph["11"] = {
        "class_type": "LoadImageOutput",
        "inputs": {"image": spec["source"]},
    }
    image_ref = ["11", 0]
    if (spec["width"], spec["height"]) != (spec["draw_width"], spec["draw_height"]):
        image_ref = add_scale(graph, image_ref, spec["draw_width"], spec["draw_height"], "13")
    graph["12"] = {
        "class_type": "VAEEncode",
        "inputs": {"pixels": image_ref, "vae": vae_ref(graph)},
    }
    graph["14"] = {
        "class_type": "RepeatLatentBatch",
        "inputs": {"samples": ["12", 0], "amount": spec["count"]},
    }
    add_sampler(graph, model_ref, spec["seed"], ["14", 0], spec["denoise"], spec)
    add_save(
        graph,
        ["8", 0],
        (spec["draw_width"], spec["draw_height"]),
        (spec["out_width"], spec["out_height"]),
        prefix,
    )
    return graph


def write_expand_context(source: Path, layout: dict[str, int]) -> str:
    """灰色の余白ではなく、今の絵のふちの色を伸ばした下絵を作ります。"""
    import numpy as np
    from PIL import Image, ImageFilter

    image = Image.open(source).convert("RGB").resize(
        (layout["content_w"], layout["content_h"]),
        Image.Resampling.LANCZOS,
    )
    pad = layout["pad"]
    padded = np.pad(np.asarray(image), ((pad, pad), (pad, pad), (0, 0)), mode="edge")
    soft = np.asarray(
        Image.fromarray(padded).filter(ImageFilter.GaussianBlur(radius=max(12, pad // 4)))
    ).astype(np.float32)
    sharp = padded.astype(np.float32)
    height, width = sharp.shape[:2]
    rows, cols = np.ogrid[:height, :width]
    inside = np.minimum(
        np.minimum(rows - pad, pad + layout["content_h"] - 1 - rows),
        np.minimum(cols - pad, pad + layout["content_w"] - 1 - cols),
    ).astype(np.float32)
    weight = np.clip(inside / max(layout["feather"], 1), 0, 1)[..., None]
    mixed = Image.fromarray((sharp * weight + soft * (1 - weight)).astype(np.uint8), "RGB")
    for old in OUTPUT_DIR.glob("studio_expand_*.png"):
        old.unlink(missing_ok=True)
    name = f"studio_expand_{uuid.uuid4().hex[:8]}.png"
    mixed.save(OUTPUT_DIR / name, compress_level=1)
    return f"{name} [output]"


def build_expand(spec: dict, prefix: str) -> dict:
    layout = spec["layout"]
    graph, model_ref = model_nodes(spec["checkpoint"], spec["loras"], spec.get("base", "sdxl"), spec.get("unet"))
    add_prompts(graph, spec["prompt"], spec["negative"], spec.get("base", "sdxl"), (spec.get("unet") or {}).get("distilled", True))
    graph["11"] = {
        "class_type": "LoadImageOutput",
        "inputs": {"image": spec["source"]},
    }
    image_ref = ["11", 0]
    if (spec["width"], spec["height"]) != (layout["content_w"], layout["content_h"]):
        image_ref = add_scale(graph, image_ref, layout["content_w"], layout["content_h"], "13")
    graph["15"] = {
        "class_type": "ImagePadForOutpaint",
        "inputs": {
            "image": image_ref,
            "left": layout["pad"],
            "top": layout["pad"],
            "right": layout["pad"],
            "bottom": layout["pad"],
            "feathering": layout["feather"],
        },
    }
    # マスクを丸めると境目が直線になるので、ぼかしたマスクのまま描く。
    graph["24"] = {
        "class_type": "LoadImageOutput",
        "inputs": {"image": write_expand_context(Path(spec["source_path"]), layout)},
    }
    graph["12"] = {
        "class_type": "VAEEncode",
        "inputs": {"pixels": ["24", 0], "vae": vae_ref(graph)},
    }
    graph["19"] = {
        "class_type": "SetLatentNoiseMask",
        "inputs": {"samples": ["12", 0], "mask": ["15", 1]},
    }
    # 強く描き直すと、余白に別の飾りを足して境目が切れる。弱く整えるだけにする。
    add_sampler(graph, model_ref, spec["seed"], ["19", 0], 0.45, spec)
    painted = ["8", 0]
    if (layout["draw_w"], layout["draw_h"]) != (layout["out_w"], layout["out_h"]):
        painted = add_scale(graph, painted, layout["out_w"], layout["out_h"], "10")
    graph["16"] = {
        "class_type": "SolidMask",
        "inputs": {"value": 1.0, "width": spec["width"], "height": spec["height"]},
    }
    graph["17"] = {
        "class_type": "FeatherMask",
        "inputs": {
            "mask": ["16", 0],
            "left": layout["blend"],
            "top": layout["blend"],
            "right": layout["blend"],
            "bottom": layout["blend"],
        },
    }
    graph["21"] = {
        "class_type": "MaskToImage",
        "inputs": {"mask": ["17", 0]},
    }
    graph["22"] = {
        "class_type": "ImageBlur",
        "inputs": {"image": ["21", 0], "blur_radius": 31, "sigma": 10.0},
    }
    graph["23"] = {
        "class_type": "ImageToMask",
        "inputs": {"image": ["22", 0], "channel": "red"},
    }
    graph["18"] = {
        "class_type": "ImageCompositeMasked",
        "inputs": {
            "destination": painted,
            "source": ["11", 0],
            "x": layout["paste_x"],
            "y": layout["paste_y"],
            "resize_source": False,
            "mask": ["23", 0],
        },
    }
    graph["9"] = {
        "class_type": "SaveImage",
        "inputs": {"images": ["18", 0], "filename_prefix": prefix},
    }
    return graph


def build_graph(
    body: dict,
    prefix: str = "studio",
    extras: dict | None = None,
    *,
    fill_negative: bool = False,
    for_muse: bool = False,
) -> tuple[dict, int, tuple[int, int]]:
    mode = str(body.get("mode") or "create")
    if mode not in {"create", "vary", "expand", "couple"}:
        raise ValueError("操作を確認してください。")
    spec = generation_inputs(body, mode, fill_negative=fill_negative, for_muse=for_muse)
    if extras is not None:
        # 顔リファイン用に spec を呼び出し側へ渡す（begin_generation が取り除くので応答には出ない）。
        extras["_spec"] = spec
    if mode == "vary":
        graph = build_vary(spec, prefix)
    elif mode == "expand":
        graph = build_expand(spec, prefix)
    elif mode == "couple":
        graph = build_couple(spec, prefix)
    else:
        graph = build_create(spec, prefix)
    if extras is not None:
        extras["base"] = spec.get("base", "unknown")
        if spec.get("skipped_loras"):
            extras["skipped_loras"] = spec["skipped_loras"]
        if spec.get("base") == "flux":
            extras["steps"] = spec.get("steps", studio_models.FLUX_DEFAULT_STEPS)
            extras["guidance"] = spec.get("guidance", studio_models.FLUX_DEFAULT_GUIDANCE)
        if spec.get("base") == "flux2":
            extras["steps"] = spec.get("steps")
            extras["cfg"] = spec.get("cfg")
        # SDXL で spec に steps があるとき（エージェント / 画面）extras へ返す。
        if spec.get("base") == "sdxl" and "steps" in spec:
            extras["steps"] = spec["steps"]
    return graph, spec["seed"], (spec["out_width"], spec["out_height"])


VIDEO_SIZES = {(832, 480), (480, 832), (640, 640)}
VIDEO_LENGTHS = {49, 81, 121}
VIDEO_NEGATIVE_DEFAULT = (
    "low quality, blurry, static, deformed, deformed arms, extra limbs, extra fingers, "
    "watermark, text, dark, noisy, face distortion, changing face"
)


def build_video_graph(body: dict, prefix: str = "studio") -> tuple[dict, int, tuple[int, int]]:
    prompt = str(body.get("prompt") or "").strip()
    if not prompt:
        raise ValueError("描きたい内容を書いてください。")
    negative = str(body.get("negative") or "").strip() or VIDEO_NEGATIVE_DEFAULT
    try:
        width = int(body.get("width"))
        height = int(body.get("height"))
        length = int(body.get("length"))
    except (TypeError, ValueError) as error:
        raise ValueError("動画の大きさを確認してください。") from error
    if (width, height) not in VIDEO_SIZES:
        raise ValueError("動画の大きさを確認してください。")
    if length not in VIDEO_LENGTHS:
        raise ValueError("動画の長さを確認してください。")
    seed = body.get("seed")
    if not isinstance(seed, int) or isinstance(seed, bool) or seed < 0:
        seed = random.randrange(0, 2**31)
    start_image = str(body.get("start_image") or "")
    if start_image and (Path(start_image).name != start_image or not (COMFY_DIR / "input" / start_image).is_file()):
        raise ValueError("元の画像が見つかりませんでした。もう一度選んでください。")
    graph = {
        "1": {"class_type": "UNETLoader", "inputs": {"unet_name": "wan2.2_ti2v_5B_fp16.safetensors", "weight_dtype": "default"}},
        "2": {"class_type": "ModelSamplingSD3", "inputs": {"model": ["1", 0], "shift": 8.0}},
        "3": {"class_type": "CLIPLoader", "inputs": {"clip_name": "umt5_xxl_fp8_e4m3fn_scaled.safetensors", "type": "wan"}},
        "4": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["3", 0], "text": prompt}},
        "5": {"class_type": "CLIPTextEncode", "inputs": {"clip": ["3", 0], "text": negative}},
        "6": {"class_type": "VAELoader", "inputs": {"vae_name": "wan2.2_vae.safetensors"}},
        "7": {"class_type": "Wan22ImageToVideoLatent", "inputs": {"vae": ["6", 0], "width": width, "height": height, "length": length, "batch_size": 1}},
        "8": {"class_type": "KSampler", "inputs": {"model": ["2", 0], "positive": ["4", 0], "negative": ["5", 0], "latent_image": ["7", 0], "seed": seed, "steps": 20, "cfg": 5.0, "sampler_name": "euler", "scheduler": "simple", "denoise": 1.0}},
        "9": {"class_type": "VAEDecodeTiled", "inputs": {"samples": ["8", 0], "vae": ["6", 0], "tile_size": 512, "overlap": 64, "temporal_size": 32, "temporal_overlap": 8}},
        "10": {"class_type": "CreateVideo", "inputs": {"images": ["9", 0], "fps": 24.0}},
        "11": {"class_type": "SaveVideo", "inputs": {"video": ["10", 0], "filename_prefix": prefix + "_vid", "format": "auto"}},
    }
    if start_image:
        graph["0"] = {"class_type": "LoadImage", "inputs": {"image": start_image}}
        graph["7"]["inputs"]["start_image"] = ["0", 0]
    return graph, seed, (width, height)


def image_size(body: dict) -> tuple[int, int]:
    ratio_id = str(body.get("ratio") or "9:16")
    if ratio_id == "custom":
        try:
            width = int(body.get("width"))
            height = int(body.get("height"))
        except (TypeError, ValueError) as error:
            raise ValueError("カスタムの幅と高さを数字で入れてください。") from error
        in_range = MIN_SIDE <= width <= MAX_SIDE and MIN_SIDE <= height <= MAX_SIDE
        note_eyecatch = (width, height) in {(1280, 670), (670, 1280)}
        if not in_range or ((width % 8 or height % 8) and not note_eyecatch):
            raise ValueError("幅と高さは 512〜7680 で、8 の倍数にしてください。")
        if width * height > MAX_PIXELS:
            raise ValueError("8K（7680×4320）より大きいサイズは指定できません。")
        return width, height
    ratio = RATIO_BY_ID.get(ratio_id)
    if ratio is None:
        raise ValueError("縦横比を選んでください。")
    return ratio["width"], ratio["height"]


def sampling_size(width: int, height: int) -> tuple[int, int]:
    long_side = max(width, height)
    if long_side <= DIRECT_LONG_SIDE:
        # noteアイキャッチの 670 のように、8 の倍数でない辺は一番近い倍数で描いてから戻す。
        if width % 8 or height % 8:
            return max(64, int(round(width / 8)) * 8), max(64, int(round(height / 8)) * 8)
        return width, height
    scale = DIRECT_LONG_SIDE / long_side
    draw_width = max(64, int(round(width * scale / 8)) * 8)
    draw_height = max(64, int(round(height * scale / 8)) * 8)
    return draw_width, draw_height
