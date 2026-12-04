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
from studio_core import OUTPUT_DIR, ROOT, png_size, positive_text, strip_expand_suffix, write_json_atomic


_LORA_IN_PROMPT = re.compile(rb'"lora_name"\s*:\s*"([^"\\]{1,180})"')
_LORA_COUNT_PATH = Path(__file__).resolve().parent / "lora_use_counts.json"
_lora_count_cache: dict = {"stamp": None, "counts": {}, "scanning": False}
_lora_count_lock = threading.Lock()


def lora_names_in_png(path: Path) -> set[str]:
    found: set[str] = set()
    try:
        with path.open("rb") as handle:
            if handle.read(8) != b"\x89PNG\r\n\x1a\n":
                return found
            while True:
                header = handle.read(8)
                if len(header) < 8:
                    return found
                length, kind = struct.unpack(">I4s", header)
                if length > 20_000_000:
                    return found
                if kind == b"tEXt":
                    chunk = handle.read(length)
                    handle.read(4)
                    if len(chunk) != length:
                        return found
                    key, _, value = chunk.partition(b"\x00")
                    if key == b"prompt":
                        for match in _LORA_IN_PROMPT.findall(value):
                            found.add(match.decode("utf-8", "replace"))
                    continue
                if kind == b"IEND":
                    return found
                handle.seek(length + 4, os.SEEK_CUR)
    except OSError:
        return found
    return found


def _output_files() -> list[Path]:
    """索引対象の作品ファイル（ルート直下＋ muse/ サブフォルダ）。

    muse/ はエージェント生成の置き場。refine/ 等の更に深い中間フォルダは対象外。
    """
    if not OUTPUT_DIR.is_dir():
        return []
    files = [path for path in OUTPUT_DIR.glob("studio_*.png") if not path.name.startswith("studio_expand_")]
    muse_dir = OUTPUT_DIR / "muse"
    if muse_dir.is_dir():
        files += [path for path in muse_dir.glob("studio_*.png") if not path.name.startswith("studio_expand_")]
    return files


def _work_file_path(filename: str) -> Path | None:
    """作品の表示名（"studio_*.png" または "muse/studio_*.png"）を実パスへ解決する。"""
    if not filename:
        return None
    parts = filename.split("/")
    if len(parts) == 1:
        base, name = OUTPUT_DIR, parts[0]
    elif len(parts) == 2 and parts[0] == "muse":
        base, name = OUTPUT_DIR / "muse", parts[1]
    else:
        return None
    if not name.startswith("studio_") or not name.endswith(".png") or Path(name).name != name:
        return None
    return base / name


def _output_stamp() -> tuple[int, int]:
    if not OUTPUT_DIR.is_dir():
        return (0, 0)
    files = _output_files()
    newest = max((path.stat().st_mtime for path in files), default=0)
    return (len(files), int(newest))


def _scan_lora_uses(stamp: tuple[int, int]) -> None:
    try:
        counts: dict[str, int] = {}
        if OUTPUT_DIR.is_dir():
            for path in _output_files():
                for name in lora_names_in_png(path):
                    counts[name] = counts.get(name, 0) + 1
        payload = {"count": stamp[0], "newest": stamp[1], "counts": counts}
        try:
            write_json_atomic(_LORA_COUNT_PATH, payload)
        except OSError:
            pass
        with _lora_count_lock:
            _lora_count_cache["stamp"] = stamp
            _lora_count_cache["counts"] = counts
    finally:
        # 途中で例外が出ても、走査中フラグは必ず下ろす（下ろし忘れると二度と再走査されない）。
        with _lora_count_lock:
            _lora_count_cache["scanning"] = False


def lora_use_counts() -> dict[str, int]:
    """生成した絵のうち、その LoRA を使った枚数。集計は裏で行い、画面は待たせない。"""
    stamp = _output_stamp()
    with _lora_count_lock:
        if _lora_count_cache.get("stamp") == stamp:
            return dict(_lora_count_cache["counts"])
        counts = dict(_lora_count_cache["counts"])
        scanning = bool(_lora_count_cache.get("scanning"))
        if not counts and _LORA_COUNT_PATH.is_file():
            try:
                saved = json.loads(_LORA_COUNT_PATH.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                saved = {}
            if isinstance(saved, dict) and isinstance(saved.get("counts"), dict):
                counts = {str(key): int(value) for key, value in saved["counts"].items() if isinstance(value, int)}
                _lora_count_cache["counts"] = counts
                if (saved.get("count"), saved.get("newest")) == stamp:
                    _lora_count_cache["stamp"] = stamp
                    return dict(counts)
        if not scanning:
            _lora_count_cache["scanning"] = True
            threading.Thread(target=_scan_lora_uses, args=(stamp,), daemon=True).start()
    return counts


def atelier_loras() -> list[dict]:
    """学習した LoRA と、外から入れた LoRA を、使った枚数つきで返す。"""
    counts = lora_use_counts()
    cards = studio_models.read_cards()
    seen: set[str] = set()
    found = []
    folders = studio_models.model_folders("loras") or [ROOT / "models" / "loras"]
    for folder in folders:
        folder_path = Path(folder)
        if not folder_path.is_dir():
            continue
        for path in sorted(folder_path.glob("*.safetensors")):
            if path.name in seen:
                continue
            seen.add(path.name)
            header = studio_models.read_safetensors_header(path)
            meta = header.get("__metadata__") if isinstance(header, dict) else {}
            if not isinstance(meta, dict):
                meta = {}
            listing = studio_models.lora_listing(path.name)
            triggers = listing["triggers"]
            found.append({
                "id": path.name,
                "name": listing["name"],
                "trigger": triggers[0] if triggers else "",
                "triggers": triggers,
                "extra_triggers": listing.get("extra_triggers") or [],
                "mine": bool(meta.get("atelier_name") or meta.get("atelier_trigger")),
                "uses": counts.get(path.name, 0),
                **studio_models.card_fields(cards, "loras", path.name),
                **studio_models.base_fields("loras", path.name),
            })
    found.sort(key=lambda item: (not item["mine"], item["name"].lower()))
    return found


# ---- トップ／モデル／クリエイターページ用（2026-12-03 追加） ----
# 生成済み PNG のメタデータ（ComfyUI の prompt グラフ）から、作品の条件を読み取る。
CREATOR_LORA_PREFIXES = {"olivia": ("olivia",), "eleanor": ("eleanor",), "sophia": ("sophia",)}
THUMB_DIR = Path(__file__).resolve().parent / "creator_thumbs"
_works_index: dict = {"stamp": None, "entries": [], "building": False}
_works_index_lock = threading.Lock()


def png_prompt_graph(path: Path) -> dict | None:
    """PNG の tEXt 'prompt' チャンクに入っている ComfyUI グラフを読む。"""
    try:
        with path.open("rb") as handle:
            if handle.read(8) != b"\x89PNG\r\n\x1a\n":
                return None
            while True:
                header = handle.read(8)
                if len(header) < 8:
                    return None
                length, kind = struct.unpack(">I4s", header)
                if length > 20_000_000:
                    return None
                if kind == b"tEXt":
                    chunk = handle.read(length)
                    handle.read(4)
                    if len(chunk) != length:
                        return None
                    key, _, value = chunk.partition(b"\x00")
                    if key == b"prompt":
                        try:
                            graph = json.loads(value.decode("utf-8"))
                        except (UnicodeDecodeError, json.JSONDecodeError):
                            return None
                        return graph if isinstance(graph, dict) else None
                    continue
                if kind == b"IEND":
                    return None
                handle.seek(length + 4, os.SEEK_CUR)
    except OSError:
        return None


def _graph_ref_text(graph: dict, ref: object, depth: int = 0) -> str:
    """ノード参照をたどって CLIPTextEncode の text を集める（2人モードの合流ノードにも対応）。"""
    if not isinstance(ref, list) or not ref or depth > 2:
        return ""
    node = graph.get(str(ref[0]))
    if not isinstance(node, dict):
        return ""
    inputs = node.get("inputs") or {}
    if node.get("class_type") == "CLIPTextEncode":
        text = inputs.get("text")
        return text if isinstance(text, str) else ""
    pieces: list[str] = []
    for value in inputs.values():
        if isinstance(value, list) and value and isinstance(value[0], (str, int)):
            piece = _graph_ref_text(graph, value, depth + 1)
            if piece and piece not in pieces:
                pieces.append(piece)
    return " / ".join(pieces)


def work_params(graph: dict | None) -> dict:
    """グラフから、画面表示と設定復元に使う条件を取り出す。取れない項目は空にする。"""
    result: dict = {
        "checkpoint": "",
        "loras": [],
        "seed": None,
        "steps": None,
        "cfg": None,
        "sampler": "",
        "prompt": "",
        "negative": "",
        "latent_width": None,
        "latent_height": None,
    }
    if not isinstance(graph, dict):
        return result
    sampler_node = None
    for node in graph.values():
        if not isinstance(node, dict):
            continue
        inputs = node.get("inputs") or {}
        kind = node.get("class_type") or ""
        if kind == "CheckpointLoaderSimple" and not result["checkpoint"]:
            name = inputs.get("ckpt_name")
            if isinstance(name, str):
                result["checkpoint"] = name
        elif kind == "UNETLoader" and not result["checkpoint"]:
            name = inputs.get("unet_name")
            if isinstance(name, str):
                result["checkpoint"] = name
        if "lora_name" in inputs and isinstance(inputs.get("lora_name"), str):
            strength = inputs.get("strength_model", inputs.get("strength", 1))
            try:
                strength = float(strength)
            except (TypeError, ValueError):
                strength = 1.0
            result["loras"].append({"id": inputs["lora_name"], "strength": strength})
        if kind == "EmptyLatentImage":
            if isinstance(inputs.get("width"), int):
                result["latent_width"] = inputs["width"]
            if isinstance(inputs.get("height"), int):
                result["latent_height"] = inputs["height"]
        if kind == "KSampler" and sampler_node is None:
            sampler_node = node
    if sampler_node is not None:
        inputs = sampler_node.get("inputs") or {}
        seed = inputs.get("seed", inputs.get("noise_seed"))
        if isinstance(seed, int):
            result["seed"] = seed
        if isinstance(inputs.get("steps"), int):
            result["steps"] = inputs["steps"]
        cfg = inputs.get("cfg")
        if isinstance(cfg, (int, float)):
            result["cfg"] = cfg
        if isinstance(inputs.get("sampler_name"), str):
            result["sampler"] = inputs["sampler_name"]
        result["prompt"] = strip_expand_suffix(_graph_ref_text(graph, inputs.get("positive")))
        result["negative"] = _graph_ref_text(graph, inputs.get("negative"))
    if not result["prompt"]:
        result["prompt"] = positive_text(json.dumps(graph).encode("utf-8")) if graph else ""
    return result


def _scan_works_index(stamp: tuple[int, int]) -> None:
    try:
        entries: list[dict] = []
        if OUTPUT_DIR.is_dir():
            files = _output_files()
            files.sort(key=lambda path: path.stat().st_mtime, reverse=True)
            for path in files:
                try:
                    stat = path.stat()
                except OSError:
                    continue
                params = work_params(png_prompt_graph(path))
                size = png_size(path)
                entries.append({
                    "filename": path.name if path.parent == OUTPUT_DIR else f"muse/{path.name}",
                    "created": int(stat.st_mtime),
                    "width": size[0] if size else params["latent_width"],
                    "height": size[1] if size else params["latent_height"],
                    "prompt": params["prompt"],
                    "checkpoint": params["checkpoint"],
                    "seed": params["seed"],
                    "steps": params["steps"],
                    "loras": [item["id"] for item in params["loras"]],
                    "nsfw": work_is_nsfw(params["prompt"]),
                })
        with _works_index_lock:
            _works_index["stamp"] = stamp
            _works_index["entries"] = entries
    finally:
        # 途中で例外が出ても、作成中フラグは必ず下ろす（下ろし忘れると二度と再走査されない）。
        with _works_index_lock:
            _works_index["building"] = False


def works_index() -> tuple[list[dict], bool]:
    """作品一覧の索引。集計は裏で行い、画面は待たせない（LoRA使用回数と同じ方式）。"""
    stamp = _output_stamp()
    with _works_index_lock:
        if _works_index["stamp"] == stamp and _works_index["entries"]:
            return list(_works_index["entries"]), False
        entries = list(_works_index["entries"])
        building = bool(_works_index["building"])
        if not building:
            _works_index["building"] = True
            threading.Thread(target=_scan_works_index, args=(stamp,), daemon=True).start()
            building = True
    return entries, building


def creator_keys_of(lora_ids: list) -> set[str]:
    found: set[str] = set()
    for key, prefixes in CREATOR_LORA_PREFIXES.items():
        for name in lora_ids:
            if isinstance(name, str) and name.lower().startswith(prefixes):
                found.add(key)
                break
    return found


def creator_works(creator: str = "", offset: int = 0, limit: int = 30, checkpoint: str = "", lora: str = "") -> dict:
    entries, building = works_index()
    if creator in CREATOR_LORA_PREFIXES:
        entries = [entry for entry in entries if creator in creator_keys_of(entry.get("loras") or [])]
    if checkpoint:
        entries = [entry for entry in entries if (entry.get("checkpoint") or "") == checkpoint]
    if lora:
        entries = [entry for entry in entries if lora in (entry.get("loras") or [])]
    total = len(entries)
    page = entries[offset:offset + limit] if offset < total else []
    return {"total": total, "works": page, "building": building}


def creator_work_detail(filename: str) -> dict | None:
    path = _work_file_path(filename)
    if path is None or not path.is_file():
        return None
    params = work_params(png_prompt_graph(path))
    size = png_size(path)
    try:
        created = int(path.stat().st_mtime)
    except OSError:
        created = 0
    return {
        "filename": filename,
        "created": created,
        "width": size[0] if size else params["latent_width"],
        "height": size[1] if size else params["latent_height"],
        "prompt": params["prompt"],
        "negative": params["negative"],
        "checkpoint": params["checkpoint"],
        "loras": params["loras"],
        "seed": params["seed"],
        "steps": params["steps"],
        "cfg": params["cfg"],
        "sampler": params["sampler"],
        "creators": sorted(creator_keys_of([item["id"] for item in params["loras"]])),
        "nsfw": work_is_nsfw(params["prompt"]),
        "frame": read_work_frames()["applied"].get(filename, ""),
    }


def _civitai_version_id(url: str) -> str:
    """カードの出典 URL から Civitai の version id を取り出す（第3弾の連携用）。"""
    if not url or "civitai.com" not in url:
        return ""
    try:
        query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    except ValueError:
        return ""
    values = query.get("modelVersionId") or []
    return str(values[0]) if values else ""


def _civitai_model_id(url: str) -> str:
    """カードの出典 URL から Civitai の model id を取り出す（第3弾の詳細画面用）。"""
    if not url or "civitai.com" not in url:
        return ""
    parts = [piece for piece in urllib.parse.urlparse(url).path.split("/") if piece]
    if len(parts) >= 2 and parts[0] == "models" and parts[1].isdigit():
        return parts[1]
    return ""


def _with_source_fields(item: dict) -> dict:
    """将来の Civitai 連携に備えた素性フィールド。今は全件この PC にある実ファイル。"""
    url = str(item.get("url") or "")
    return {
        **item,
        "source": "local",
        "downloaded": True,
        "civitai_model_id": _civitai_model_id(url),
        "civitai_version_id": _civitai_version_id(url),
    }


def creator_models() -> dict:
    options = studio_models.list_options()
    counts = lora_use_counts()
    entries, _building = works_index()
    checkpoint_uses: dict[str, int] = {}
    for entry in entries:
        name = entry.get("checkpoint") or ""
        if name:
            checkpoint_uses[name] = checkpoint_uses.get(name, 0) + 1
    # プレビュー未登録のモデルには実データで補完する: まず作品索引の代表作
    # （新しい順・SFW優先）、次に Civitai カタログのサンプル画像。
    rep_sfw: dict[str, dict] = {}
    rep_any: dict[str, dict] = {}

    def _note_rep(key: str, entry: dict) -> None:
        if key not in rep_any:
            rep_any[key] = entry
        if not entry.get("nsfw") and key not in rep_sfw:
            rep_sfw[key] = entry

    for entry in entries:
        if entry.get("checkpoint"):
            _note_rep("ckpt:" + str(entry["checkpoint"]), entry)
        for lora_id in entry.get("loras") or []:
            _note_rep("lora:" + str(lora_id), entry)
    catalog_by_local: dict[str, dict] = {}
    try:
        import studio_civitai

        for record in studio_civitai.civitai_catalog().get("models") or []:
            if record.get("downloaded") and record.get("local_id"):
                catalog_by_local[str(record["local_id"])] = record
    except Exception:
        catalog_by_local = {}

    def _filled(item: dict, kind: str) -> dict:
        if item.get("preview"):
            return item
        key = ("ckpt:" if kind == "checkpoints" else "lora:") + str(item.get("id") or "")
        entry = rep_sfw.get(key) or rep_any.get(key)
        if entry:
            item = {
                **item,
                "preview": "/api/creator/thumb?filename=" + urllib.parse.quote(str(entry["filename"])) + "&w=480",
                "preview_from": "work",
            }
            if entry.get("nsfw"):
                item["nsfw"] = True
            return item
        record = catalog_by_local.get(str(item.get("id") or ""))
        if record and record.get("preview"):
            item = {**item, "preview": record["preview"], "preview_from": "civitai"}
            if record.get("preview_video"):
                item["preview_video"] = record["preview_video"]
            if record.get("nsfw"):
                item["nsfw"] = True
        return item

    return {
        "ready": bool(options.get("ready")),
        "checkpoints": [
            _with_source_fields(_filled({**item, "uses": checkpoint_uses.get(item["id"])}, "checkpoints"))
            for item in options.get("checkpoints", [])
        ],
        "loras": [
            _with_source_fields(_filled({**item, "uses": counts.get(item["id"], 0)}, "loras"))
            for item in options.get("loras", [])
        ],
    }


def creator_thumb(filename: str, width: int) -> tuple[bytes, str] | None:
    """作品のサムネイル（JPEG）。作って保存し、次からは使い回す。"""
    source = _work_file_path(filename)
    if source is None or not source.is_file():
        return None
    width = max(160, min(960, int(width or 480)))
    try:
        stamp = int(source.stat().st_mtime)
    except OSError:
        stamp = 0
    cache_key = filename.replace("/", "_")
    cache = THUMB_DIR / f"{Path(cache_key).stem}_{stamp}_{width}.jpg"
    if cache.is_file():
        try:
            return cache.read_bytes(), "image/jpeg"
        except OSError:
            pass
    try:
        from PIL import Image  # ComfyUI の venv に入っている Pillow を使う

        with Image.open(source) as image:
            image = image.convert("RGB")
            if image.width > width:
                height = max(1, round(image.height * width / image.width))
                image = image.resize((width, height), Image.LANCZOS)
            buffer = io.BytesIO()
            image.save(buffer, "JPEG", quality=82)
            data = buffer.getvalue()
    except Exception:
        try:
            return source.read_bytes(), "image/png"
        except OSError:
            return None
    try:
        THUMB_DIR.mkdir(parents=True, exist_ok=True)
        cache.write_bytes(data)
    except OSError:
        pass
    return data, "image/jpeg"



# ---- 第3弾: NSFW判定／作品フレーム／Civitai連携（2026-12-03 追加） ----

# NSFW判定: 生成プロンプトに成人向けタグが含まれていればフラグを立てる。
# プロンプトに現れない際どさは拾えない（過検出・見逃しがありうる前提の実用ライン）。
NSFW_KEYWORDS = (
    "nude", "nudity", "naked", "topless", "bottomless", "nipple", "nipples",
    "areola", "areolae", "penis", "vagina", "pussy", "anus", "sex", "sexual",
    "intercourse", "fellatio", "cunnilingus", "masturbation", "masturbating",
    "orgasm", "cum", "semen", "bukkake", "paizuri", "handjob", "footjob",
    "erection", "dildo", "vibrator", "nsfw", "spread pussy", "spread legs",
    "ahegao", "sex toy", "anal", "deepthroat", "creampie", "lingerie",
)
_NSFW_PATTERN = re.compile(r"\b(" + "|".join(re.escape(word) for word in NSFW_KEYWORDS) + r")\b")


def work_is_nsfw(prompt: str) -> bool:
    if not prompt:
        return False
    # Danbooru 系タグは spread_legs のようにアンダースコア区切りで書かれる。
    # 区切り文字を空白へ寄せてから判定し、タグ形式でも拾えるようにする。
    normalized = re.sub(r"[_-]+", " ", prompt.lower())
    return bool(_NSFW_PATTERN.search(normalized))


# 作品フレーム（装飾）: 定義はコード側（CSSクラスと対応）、適用状態だけを保存する。
WORK_FRAMES = [
    {"id": "aurora", "name": "オーロラフロー", "rank": "S", "desc": "回転するオーロラのグラデーション"},
    {"id": "goldcrest", "name": "ゴールドクレスト", "rank": "S", "desc": "金のオーロラ。差し色のアクセント"},
    {"id": "shine", "name": "シャインスイープ", "rank": "A", "desc": "光の帯が斜めに流れ続ける"},
    {"id": "frost", "name": "フロストエッジ", "rank": "A", "desc": "氷の縁が静かに瞬く"},
    {"id": "neon", "name": "ネオンパルス", "rank": "B", "desc": "青いネオンの鼓動"},
    {"id": "abyss", "name": "ディープアビス", "rank": "B", "desc": "深海の紺に、ゆるいきらめき"},
    {"id": "royalcrimson", "name": "ロイヤルクリムゾン", "rank": "S", "desc": "深紅と金の、王家の輝き"},
    {"id": "prismprism", "name": "プリズムプリズム", "rank": "S", "desc": "虹色が回り続ける万華鏡"},
    {"id": "sakurastorm", "name": "桜嵐", "rank": "S", "desc": "桜の花びらが舞い流れる"},
    {"id": "emeraldthrone", "name": "エメラルドスローン", "rank": "S", "desc": "翡翠と金の玉座"},
    {"id": "sunsetwave", "name": "サンセットウェーブ", "rank": "A", "desc": "夕焼けの波が光る"},
    {"id": "violette", "name": "ヴィオレット", "rank": "A", "desc": "菫色の静かな流れ"},
    {"id": "mintbreeze", "name": "ミントブリーズ", "rank": "A", "desc": "薄荷の風が抜ける"},
    {"id": "rubylight", "name": "ルビーライト", "rank": "A", "desc": "ルビーの鼓動"},
    {"id": "sapphire", "name": "サファイアリング", "rank": "A", "desc": "サファイアの鼓動"},
    {"id": "topaz", "name": "トパーズグロー", "rank": "A", "desc": "琥珀の光が流れる"},
    {"id": "peony", "name": "牡丹", "rank": "A", "desc": "牡丹の花びらの色"},
    {"id": "lagoon", "name": "ラグーン", "rank": "A", "desc": "浅瀬の水色が光る"},
    {"id": "amethyst", "name": "アメジスト", "rank": "A", "desc": "紫水晶の回転"},
    {"id": "pearl", "name": "パールドロップ", "rank": "A", "desc": "真珠の柔らかい艶"},
    {"id": "skyblue", "name": "スカイブルー", "rank": "B", "desc": "空色の鼓動"},
    {"id": "peach", "name": "ピーチ", "rank": "B", "desc": "桃色の流れ"},
    {"id": "lemon", "name": "レモン", "rank": "B", "desc": "檸檬色の鼓動"},
    {"id": "lavender", "name": "ラベンダー", "rank": "B", "desc": "ラベンダーの流れ"},
    {"id": "forest", "name": "フォレスト", "rank": "B", "desc": "深い森の緑"},
    {"id": "coral", "name": "コーラル", "rank": "B", "desc": "珊瑚の光が流れる"},
    {"id": "indigo", "name": "インディゴ", "rank": "B", "desc": "藍の鼓動"},
    {"id": "rose", "name": "ローズ", "rank": "B", "desc": "薔薇色の鼓動"},
    {"id": "bronze", "name": "ブロンズ", "rank": "B", "desc": "青銅の重み"},
    {"id": "silver", "name": "シルバーライン", "rank": "B", "desc": "銀の光が流れる"},
    {"id": "navy", "name": "ネイビーベース", "rank": "B", "desc": "深い紺の土台"},
    {"id": "olive", "name": "オリーブ", "rank": "B", "desc": "オリーブの葉の色"},
    {"id": "lilac", "name": "ライラック", "rank": "B", "desc": "ライラックの流れ"},
    {"id": "charcoal", "name": "チャコール", "rank": "B", "desc": "炭色の静けさ"},
    {"id": "akane", "name": "あかね", "rank": "C", "desc": "茜色"},
    {"id": "aoi", "name": "あおい", "rank": "C", "desc": "葵色"},
    {"id": "midori", "name": "みどり", "rank": "C", "desc": "緑の色"},
    {"id": "fuji", "name": "ふじ", "rank": "C", "desc": "藤色"},
    {"id": "yamabuki", "name": "やまぶき", "rank": "C", "desc": "山吹色"},
    {"id": "suzuri", "name": "すずり", "rank": "C", "desc": "硯の墨色"},
    {"id": "kinari", "name": "きなり", "rank": "C", "desc": "生成り色"},
    {"id": "asagi", "name": "あさぎ", "rank": "C", "desc": "浅葱色"},
    {"id": "koke", "name": "こけ", "rank": "C", "desc": "苔色"},
    {"id": "beni", "name": "べに", "rank": "C", "desc": "紅の色"},
    {"id": "ai", "name": "あい", "rank": "C", "desc": "藍の色"},
    {"id": "moegi", "name": "もえぎ", "rank": "C", "desc": "萌葱色"},
    {"id": "sakura", "name": "さくら", "rank": "C", "desc": "桜色"},
    {"id": "sora", "name": "そら", "rank": "C", "desc": "空の色"},
    {"id": "yuki", "name": "ゆき", "rank": "C", "desc": "雪の色"},
    {"id": "hoshi", "name": "ほし", "rank": "C", "desc": "星の瞬き"},
    {"id": "nami", "name": "なみ", "rank": "C", "desc": "波の色"},
    {"id": "kaze", "name": "かぜ", "rank": "C", "desc": "風の色"},
    {"id": "hana", "name": "はな", "rank": "C", "desc": "花の色"},
    {"id": "tsuki", "name": "つき", "rank": "C", "desc": "月の色"},
]
WORK_FRAME_IDS = {item["id"] for item in WORK_FRAMES}
FRAMES_PATH = Path(__file__).resolve().parent / "work_frames.json"
_frames_lock = threading.Lock()


def read_work_frames() -> dict:
    try:
        data = json.loads(FRAMES_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"applied": {}}
    applied = data.get("applied") if isinstance(data, dict) else None
    if not isinstance(applied, dict):
        return {"applied": {}}
    return {"applied": {str(k): str(v) for k, v in applied.items() if str(v) in WORK_FRAME_IDS}}


def work_frames_state() -> dict:
    return {"frames": WORK_FRAMES, "applied": read_work_frames()["applied"], "owned": read_deco_state()["owned"]}


def set_work_frame(filename: str, frame_id: str) -> dict:
    frame_path = _work_file_path(filename)
    if frame_path is None:
        raise ValueError("作品を確認してください。")
    if not frame_path.is_file():
        raise ValueError("作品が見つかりませんでした。")
    if frame_id and frame_id not in WORK_FRAME_IDS:
        raise ValueError("フレームを確認してください。")
    with _frames_lock:
        state = read_work_frames()
        if frame_id:
            state["applied"][filename] = frame_id
        else:
            state["applied"].pop(filename, None)
        write_json_atomic(FRAMES_PATH, state)
    return work_frames_state()


# ---- デコショップ: 作品フレームの経済圏（クレジット／ガチャ／かけら） ----
# クレジットは「初期 3000 + 作品総数 x 10 - 消費分」で導出する（残高そのものは保存しない）。
from datetime import datetime as _deco_dt, timedelta as _deco_td, timezone as _deco_tz

_DECO_JST = _deco_tz(_deco_td(hours=9))
DECO_PATH = Path(__file__).resolve().parent / "deco_state.json"
DECO_BASE_CREDITS = 3000
DECO_CREDIT_PER_WORK = 10
DECO_FRAME_PRICES = {"S": 12000, "A": 6000, "B": 3000, "C": 1200}
DECO_DUP_SHARDS = {"S": 60, "A": 35, "B": 18, "C": 8}
DECO_EXCHANGE_SHARDS = 50
DECO_INITIAL_OWNED = ["aurora", "goldcrest", "shine", "frost", "neon", "abyss"]
DECO_BOXES = [
    {"id": "daily", "name": "デイリーボックス", "price": 0, "desc": "1日1回だけ、無料で引けます。", "probs": {"S": 2, "A": 10, "B": 30, "C": 55, "shards": 3}},
    {"id": "normal", "name": "ノーマルボックス", "price": 199, "desc": "まずはここから。", "probs": {"S": 1, "A": 8, "B": 25, "C": 62, "shards": 4}},
    {"id": "premium", "name": "プレミアムボックス", "price": 399, "desc": "B以上が出やすくなります。", "probs": {"S": 3, "A": 15, "B": 35, "C": 45, "shards": 2}},
    {"id": "rare", "name": "レアボックス", "price": 699, "desc": "A以上が狙えます。", "probs": {"S": 5, "A": 24, "B": 40, "C": 30, "shards": 1}},
    {"id": "excellent", "name": "エクセレントボックス", "price": 999, "desc": "Sの確率が上がります。", "probs": {"S": 10, "A": 37, "B": 38, "C": 15, "shards": 0}},
    {"id": "unlimited", "name": "無制限ボックス", "price": 1299, "desc": "B以上確定。Sもよく出ます。", "probs": {"S": 25, "A": 45, "B": 30, "C": 0, "shards": 0}},
]
_deco_lock = threading.Lock()


def _deco_today() -> str:
    return _deco_dt.now(_DECO_JST).strftime("%Y-%m-%d")


def read_deco_state() -> dict:
    try:
        data = json.loads(DECO_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    owned = data.get("owned") if isinstance(data.get("owned"), list) else []
    owned = [str(x) for x in owned if str(x) in WORK_FRAME_IDS]
    for fid in DECO_INITIAL_OWNED:
        if fid not in owned:
            owned.append(fid)
    return {
        "spent": int(data.get("spent") or 0),
        "shards": int(data.get("shards") or 0),
        "owned": owned,
        "last_daily": str(data.get("last_daily") or ""),
        "pulls": int(data.get("pulls") or 0),
    }


def deco_credits(state: dict) -> int:
    entries, _building = works_index()
    return DECO_BASE_CREDITS + DECO_CREDIT_PER_WORK * len(entries) - int(state.get("spent") or 0)


def deco_state() -> dict:
    state = read_deco_state()
    owned = set(state["owned"])
    return {
        "frames": [
            {**item, "price": DECO_FRAME_PRICES[item["rank"]], "owned": item["id"] in owned}
            for item in WORK_FRAMES
        ],
        "credits": deco_credits(state),
        "shards": int(state["shards"]),
        "exchange_shards": DECO_EXCHANGE_SHARDS,
        "boxes": [
            {**box, "available": box["id"] != "daily" or state["last_daily"] != _deco_today()}
            for box in DECO_BOXES
        ],
        "applied": read_work_frames()["applied"],
        "pulls": int(state["pulls"]),
    }


def deco_gacha(box_id: str) -> dict:
    box = next((b for b in DECO_BOXES if b["id"] == box_id), None)
    if box is None:
        raise ValueError("ボックスを確認してください。")
    with _deco_lock:
        state = read_deco_state()
        if box["id"] == "daily" and state["last_daily"] == _deco_today():
            raise ValueError("デイリーボックスは1日1回までです。")
        price = int(box["price"])
        if deco_credits(state) < price:
            raise ValueError("クレジットが足りません。")
        probs = box["probs"]
        keys = [k for k, w in probs.items() if w > 0]
        rank = random.choices(keys, weights=[probs[k] for k in keys], k=1)[0]
        state["spent"] = int(state["spent"]) + price
        state["pulls"] = int(state["pulls"]) + 1
        if box["id"] == "daily":
            state["last_daily"] = _deco_today()
        if rank == "shards":
            gain = random.randint(10, 30)
            state["shards"] = int(state["shards"]) + gain
            result = {"kind": "shards", "shards": gain}
        else:
            frame = random.choice([f for f in WORK_FRAMES if f["rank"] == rank])
            if frame["id"] in state["owned"]:
                gain = DECO_DUP_SHARDS[rank]
                state["shards"] = int(state["shards"]) + gain
                result = {"kind": "duplicate", "frame": frame, "shards": gain}
            else:
                state["owned"].append(frame["id"])
                result = {"kind": "frame", "frame": frame, "shards": 0}
        write_json_atomic(DECO_PATH, state)
    out = deco_state()
    out["result"] = result
    return out


def deco_buy(frame_id: str) -> dict:
    frame = next((f for f in WORK_FRAMES if f["id"] == frame_id), None)
    if frame is None:
        raise ValueError("フレームを確認してください。")
    with _deco_lock:
        state = read_deco_state()
        if frame_id in state["owned"]:
            raise ValueError("すでに持っているフレームです。")
        price = DECO_FRAME_PRICES[frame["rank"]]
        if deco_credits(state) < price:
            raise ValueError("クレジットが足りません。")
        state["spent"] = int(state["spent"]) + price
        state["owned"].append(frame_id)
        write_json_atomic(DECO_PATH, state)
    return deco_state()


def deco_exchange(frame_id: str) -> dict:
    frame = next((f for f in WORK_FRAMES if f["id"] == frame_id), None)
    if frame is None:
        raise ValueError("フレームを確認してください。")
    with _deco_lock:
        state = read_deco_state()
        if frame_id in state["owned"]:
            raise ValueError("すでに持っているフレームです。")
        if int(state["shards"]) < DECO_EXCHANGE_SHARDS:
            raise ValueError("かけらが足りません。")
        state["shards"] = int(state["shards"]) - DECO_EXCHANGE_SHARDS
        state["owned"].append(frame_id)
        write_json_atomic(DECO_PATH, state)
    return deco_state()
