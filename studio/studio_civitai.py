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
import studio_models
from studio_core import CARDS_PATH, COMFY_DIR, ROOT, _cards_lock, write_json_atomic


# Civitai 連携: 公開APIで表示データを取り、DLは押されたときだけ裏で実行する。
CIVITAI_API_BASE = "https://civitai.com/api/v1"
CIVITAI_TOKEN_PATH = ROOT / "civitai_token.txt"
_civitai_cache: dict = {"stamp": None, "at": 0.0, "models": [], "building": False}
_civitai_lock = threading.Lock()
_civitai_jobs: dict[str, dict] = {}
_civitai_jobs_lock = threading.Lock()


def civitai_token() -> str:
    """DL用のキーが置いてあれば読む。値はログ・画面・ファイルのどこにも出さない。"""
    try:
        text = CIVITAI_TOKEN_PATH.read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    return text.splitlines()[0].strip() if text else ""


def civitai_get(path: str, params: dict | list | None = None, timeout: int = 25) -> dict:
    url = CIVITAI_API_BASE + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, headers={"User-Agent": "AtelierR/1.0 (local studio)"})
    token = civitai_token()
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise RuntimeError(f"Civitai へ接続できませんでした: {error.__class__.__name__}") from error
    if not isinstance(data, dict):
        raise RuntimeError("Civitai の応答を読めませんでした。")
    return data


def _base_key_of(text: str) -> str:
    """ベースモデルの表記ゆれを吸収して内部キーへ寄せる。分からなければ "" を返す。

    Civitai の baseModel 表示と、safetensors メタデータの表記の両方を受ける単一の実装。
    """
    text = (text or "").lower()
    if "flux.2" in text or "flux-2" in text or "flux_2" in text or "flux2" in text or "klein" in text:
        return "flux2"
    if "flux" in text:
        return "flux"
    if "sdxl" in text or "stable-diffusion-xl" in text or "illustrious" in text or "noobai" in text or "pony" in text:
        return "sdxl"
    if "sd 3" in text or "sd3" in text or "stable-diffusion-v3" in text:
        return "sd3"
    if "sd 2" in text or "sd2" in text or "sd_v2" in text or "stable-diffusion-v2" in text:
        return "sd2"
    if "sd 1.5" in text or "sd1.5" in text or "sd_v1" in text or "stable-diffusion-v1" in text:
        return "sd15"
    return ""


def civitai_base_key(base_model: str) -> str:
    return _base_key_of(base_model) or "unknown"


def civitai_kind_of(model_type: str) -> str:
    if model_type in ("LORA", "LoCon"):
        return "loras"
    if model_type == "Checkpoint":
        return "checkpoints"
    return ""


def civitai_local_maps() -> tuple[dict, dict]:
    """カードの出典URLから (model_id -> ローカル名) と ((model_id, version_id) -> ローカル名) を作る。"""
    by_model: dict[str, str] = {}
    by_version: dict[tuple[str, str], str] = {}
    cards = studio_models.read_cards()
    for kind in ("checkpoints", "loras"):
        for filename, card in (cards.get(kind) or {}).items():
            if not isinstance(card, dict):
                continue
            url = str(card.get("url") or "")
            model_id = studio_creator._civitai_model_id(url)
            if not model_id:
                continue
            by_model.setdefault(model_id, filename)
            version_id = studio_creator._civitai_version_id(url)
            if version_id:
                by_version.setdefault((model_id, version_id), filename)
    return by_model, by_version


def _known_ids_by_kind() -> dict[str, set[str]]:
    """種類ごとの実ファイル名一覧。取得に失敗した種類は空集合にする。"""
    known: dict[str, set[str]] = {}
    for kind in ("checkpoints", "loras"):
        try:
            known[kind] = studio_models.known_model_ids(kind)
        except Exception:
            known[kind] = set()
    return known


def _file_backed(kind: str, local_name: str, known_by_kind: dict[str, set[str]]) -> bool:
    """カード登録名が実ファイルとして存在するか。

    カードだけ登録されて実ファイルが無いモデルは「DL済み」とみなさない
    （カード登録＝DL済み扱いでは、未DLモデルの詳細が「創作」ボタンになってしまうため）。
    実ファイルの一覧が取れないときは、従来どおりカード登録を正とする。
    """
    if not local_name:
        return False
    known = known_by_kind.get(kind) or set()
    return not known or local_name in known


_VIDEO_SUFFIXES = (".mp4", ".webm", ".mov", ".m4v")


def _first_image_url(images: list) -> str:
    """プレビュー用に、動画でない最初のサンプル画像URLを返す。

    Civitai のサンプル先頭が動画（mp4 等）のモデルがあり、<img> では描画できず
    カードが真っ黒になるため、静止画を優先して選ぶ。静止画が無ければ先頭に寄せる。
    """
    fallback = ""
    for img in images:
        if not isinstance(img, dict):
            continue
        url = str(img.get("url") or "")
        if not url:
            continue
        if not fallback:
            fallback = url
        path = url.split("?")[0].lower()
        if str(img.get("type") or "").lower() == "video" or path.endswith(_VIDEO_SUFFIXES):
            continue
        return url
    return fallback


def _first_video_url(images: list) -> str:
    """プレビュー動画用に、最初の動画サンプルURLを返す（無ければ空）。

    Civitai のサンプルには type="video"（実体は mp4 等）のものがあり、
    カード上で <video> として実際に再生するために使う。
    """
    for img in images:
        if not isinstance(img, dict):
            continue
        url = str(img.get("url") or "")
        if not url:
            continue
        path = url.split("?")[0].lower()
        if str(img.get("type") or "").lower() == "video" or path.endswith(_VIDEO_SUFFIXES):
            return url
    return ""


def _civitai_card_record(model: dict, by_model: dict, by_version: dict, known_by_kind: dict[str, set[str]] | None = None) -> dict | None:
    kind = civitai_kind_of(str(model.get("type") or ""))
    if not kind:
        return None
    model_id = str(model.get("id") or "")
    if not model_id:
        return None
    versions = [v for v in (model.get("modelVersions") or []) if isinstance(v, dict)]
    if not versions:
        return None
    local_name = by_model.get(model_id, "")
    chosen = None
    if local_name:
        cards = studio_models.read_cards()
        card = (cards.get(kind) or {}).get(local_name) or {}
        wanted = studio_creator._civitai_version_id(str(card.get("url") or "")) if isinstance(card, dict) else ""
        for version in versions:
            if str(version.get("id")) == wanted:
                chosen = version
                break
    if chosen is None:
        chosen = versions[0]
    version_id = str(chosen.get("id") or "")
    # カードはモデル単位の代表表示。ローカルに同モデルの実ファイルがあれば DL済みとする
    # （バージョン単位の厳密な対応は詳細画面側で持つ）。
    downloaded = _file_backed(kind, local_name, known_by_kind) if known_by_kind is not None else bool(local_name)
    images = [img for img in (chosen.get("images") or []) if isinstance(img, dict)]
    preview = _first_image_url(images)
    # ぼかし判定用: モデル自体の nsfw フラグか、プレビューに選んだ画像の nsfwLevel を見る。
    preview_nsfw = any(_civitai_image_nsfw(img) for img in images if str(img.get("url") or "") == preview)
    nsfw = bool(model.get("nsfw")) or preview_nsfw
    stats = model.get("stats") or {}
    creator = model.get("creator") or {}
    return {
        "id": f"civitai:{model_id}:{version_id}",
        "kind": kind,
        "name": str(model.get("name") or ""),
        "version_name": str(chosen.get("name") or ""),
        "preview": preview,
        "preview_video": _first_video_url(images),
        "source": "civitai",
        "downloaded": downloaded,
        "local_id": local_name if downloaded else "",
        "civitai_model_id": model_id,
        "civitai_version_id": version_id,
        "base": civitai_base_key(str(chosen.get("baseModel") or "")),
        "triggers": [str(word) for word in (chosen.get("trainedWords") or []) if str(word).strip()],
        "rating": (stats.get("rating") if isinstance(stats, dict) else None),
        "downloads": (stats.get("downloadCount") if isinstance(stats, dict) else None),
        "favorites": (stats.get("thumbsUpCount") if isinstance(stats, dict) else None),
        "creator_name": str(creator.get("username") or ""),
        "creator_avatar": str(creator.get("image") or ""),
        "nsfw": nsfw,
        "uses": 0,
        "url": f"https://civitai.com/models/{model_id}?modelVersionId={version_id}",
    }


def _scan_civitai_catalog(stamp: tuple) -> None:
    try:
        by_model, by_version = civitai_local_maps()
        known_by_kind = _known_ids_by_kind()
        records: list[dict] = []
        seen: set[str] = set()
        for model_id in sorted(by_model, key=lambda value: int(value) if value.isdigit() else 0):
            if model_id in seen:
                continue
            seen.add(model_id)
            try:
                model = civitai_get(f"/models/{model_id}")
            except RuntimeError:
                continue
            record = _civitai_card_record(model, by_model, by_version, known_by_kind)
            if record:
                records.append(record)
        with _civitai_lock:
            _civitai_cache["stamp"] = stamp
            _civitai_cache["at"] = time.time()
            _civitai_cache["models"] = records
    finally:
        # 途中で例外が出ても、作成中フラグは必ず下ろす（下ろし忘れると二度と再取得されない）。
        with _civitai_lock:
            _civitai_cache["building"] = False


def civitai_catalog() -> dict:
    """出典URLに Civitai を持つローカルモデルと同系列の Civitai モデル一覧（裏で取得）。"""
    try:
        stat = CARDS_PATH.stat()
        stamp = (stat.st_mtime_ns, stat.st_size)
    except OSError:
        stamp = (0, 0)
    with _civitai_lock:
        fresh = _civitai_cache["stamp"] == stamp and (time.time() - _civitai_cache["at"] < 1800)
        models = list(_civitai_cache["models"])
        building = bool(_civitai_cache["building"])
        if not fresh and not building:
            _civitai_cache["building"] = True
            threading.Thread(target=_scan_civitai_catalog, args=(stamp,), daemon=True).start()
            building = True
    return {"models": models, "building": building}


def civitai_search(query: str) -> dict:
    query = query.strip()[:200]
    if not query:
        return {"models": []}
    data = civitai_get("/models", [("query", query), ("limit", 20), ("types", "Checkpoint"), ("types", "LORA"), ("sort", "Most Downloaded")])
    by_model, by_version = civitai_local_maps()
    known_by_kind = _known_ids_by_kind()
    records = []
    for model in data.get("items") or []:
        if isinstance(model, dict):
            record = _civitai_card_record(model, by_model, by_version, known_by_kind)
            if record:
                records.append(record)
    return {"models": records}


# ライブフィード: カード登録の有無に関係なく、Civitai 本家の最新一覧をそのまま引く。
# カタログ（登録分のみ）とは別に持ち、ソート×件数ごとに30分キャッシュする。
_FEED_SORTS = {"newest": "Newest", "downloaded": "Most Downloaded", "rated": "Highest Rated"}
_FEED_TTL = 1800
_feed_cache: dict[tuple[str, int], dict] = {}
_feed_lock = threading.Lock()


def civitai_feed(sort: str = "newest", limit: int = 100) -> dict:
    """Civitai の新着・人気モデル一覧（公開APIの実データ）。

    取得に失敗したときは、前回分があれば stale を明示してそれを返し、
    無ければ error を返して画面側に正直に伝える（無言で空にはしない）。
    ローカルDL済みのモデルは _civitai_card_record 側で downloaded / local_id が付き、
    詳細の主ボタン仕様（DL済み→「創作」）とそのまま揃う。
    """
    sort_key = sort if sort in _FEED_SORTS else "newest"
    try:
        limit = max(1, min(100, int(limit)))
    except (TypeError, ValueError):
        limit = 100
    key = (sort_key, limit)
    with _feed_lock:
        cached = _feed_cache.get(key)
        if cached and time.time() - cached["at"] < _FEED_TTL:
            return {"models": cached["models"], "sort": sort_key, "stale": False, "error": ""}
    try:
        data = civitai_get("/models", [("limit", limit), ("sort", _FEED_SORTS[sort_key]), ("types", "Checkpoint"), ("types", "LORA")])
    except RuntimeError as error:
        with _feed_lock:
            cached = _feed_cache.get(key)
        if cached:
            return {"models": cached["models"], "sort": sort_key, "stale": True, "error": str(error)}
        return {"models": [], "sort": sort_key, "stale": False, "error": str(error)}
    by_model, by_version = civitai_local_maps()
    known_by_kind = _known_ids_by_kind()
    records = []
    for model in data.get("items") or []:
        if isinstance(model, dict):
            record = _civitai_card_record(model, by_model, by_version, known_by_kind)
            if record:
                records.append(record)
    with _feed_lock:
        _feed_cache[key] = {"at": time.time(), "models": records}
    return {"models": records, "sort": sort_key, "stale": False, "error": ""}


def _strip_html(text: str) -> str:
    import html as html_module

    text = re.sub(r"(?i)<br\s*/?>", "\n", text or "")
    text = re.sub(r"(?i)</p\s*>", "\n\n", text)
    text = re.sub(r"<[^>]+>", "", text)
    return html_module.unescape(text).strip()


def _civitai_image_nsfw(image: dict) -> bool:
    """Civitai 側が付けた NSFW 情報（nsfwLevel / nsfw）を、ぼかし判定に使える形へ寄せる。"""
    level = image.get("nsfwLevel")
    if isinstance(level, int):
        return level > 1
    flag = image.get("nsfw")
    if isinstance(flag, bool):
        return flag
    if isinstance(flag, str):
        return flag.strip().lower() not in ("", "none", "false")
    return False


def civitai_model_detail(model_id: str) -> dict | None:
    if not model_id or not model_id.isdigit():
        return None
    model = civitai_get(f"/models/{model_id}")
    kind = civitai_kind_of(str(model.get("type") or ""))
    if not kind:
        return None
    by_model, by_version = civitai_local_maps()
    known_by_kind = _known_ids_by_kind()
    stats = model.get("stats") or {}
    creator = model.get("creator") or {}
    raw_versions = [v for v in (model.get("modelVersions") or []) if isinstance(v, dict)]
    versions = []
    for index, version in enumerate(raw_versions):
        version_id = str(version.get("id") or "")
        local_id = by_version.get((model_id, version_id), "")
        if not local_id and index == 0:
            # バージョン id の対応が取れないカードは、先頭バージョンに寄せて表示する。
            if by_model.get(model_id) and not any(key[0] == model_id for key in by_version):
                local_id = by_model.get(model_id, "")
        if local_id and not _file_backed(kind, local_id, known_by_kind):
            # カードだけあって実ファイルが無いバージョンは未DLとして扱う。
            local_id = ""
        images = []
        for image in (version.get("images") or [])[:12]:
            if not isinstance(image, dict):
                continue
            meta = image.get("meta") if isinstance(image.get("meta"), dict) else {}
            # 巨大な meta で応答や画面が膨らまないよう、各項目は長さを切って渡す。
            clamped_meta = {}
            for key in ("prompt", "negativePrompt", "seed", "sampler", "steps", "cfgScale", "Size"):
                value = meta.get(key)
                if value is None:
                    continue
                clamped_meta[key] = value[:2000] if isinstance(value, str) else value
            images.append({
                "url": str(image.get("url") or ""),
                "type": str(image.get("type") or "image"),
                "width": image.get("width"),
                "height": image.get("height"),
                "nsfw": _civitai_image_nsfw(image),
                "meta": clamped_meta,
            })
        files = []
        for file_info in version.get("files") or []:
            if not isinstance(file_info, dict):
                continue
            files.append({
                "name": str(file_info.get("name") or ""),
                "size_kb": file_info.get("sizeKB"),
                "format": str((file_info.get("metadata") or {}).get("format") or ""),
                "type": str(file_info.get("type") or ""),
                "primary": bool(file_info.get("primary")),
            })
        vstats = version.get("stats") or {}
        versions.append({
            "id": version_id,
            "name": str(version.get("name") or ""),
            "base_model": str(version.get("baseModel") or ""),
            "base": civitai_base_key(str(version.get("baseModel") or "")),
            "published_at": str(version.get("publishedAt") or ""),
            "trained_words": [str(word) for word in (version.get("trainedWords") or []) if str(word).strip()],
            "downloads": vstats.get("downloadCount") if isinstance(vstats, dict) else None,
            "favorites": vstats.get("thumbsUpCount") if isinstance(vstats, dict) else None,
            "images": images,
            "files": files,
            "local_id": local_id,
        })
    return {
        "id": f"civitai:{model_id}",
        "kind": kind,
        "name": str(model.get("name") or ""),
        "description": _strip_html(str(model.get("description") or "")),
        "source": "civitai",
        "civitai_model_id": model_id,
        "rating": stats.get("rating") if isinstance(stats, dict) else None,
        "downloads": stats.get("downloadCount") if isinstance(stats, dict) else None,
        "favorites": stats.get("thumbsUpCount") if isinstance(stats, dict) else None,
        "creator_name": str(creator.get("username") or ""),
        "creator_avatar": str(creator.get("image") or ""),
        "versions": versions,
        "url": f"https://civitai.com/models/{model_id}",
    }


# DL の宛先は Civitai 公式ドメインだけに限る。リダイレクトで公式ドメインの外へ出るときは
# キー（Authorization）を外してから進む（CDN 側の署名付きURLにキーは要らない）。
def _civitai_host(url: str) -> str:
    try:
        return (urllib.parse.urlparse(url).hostname or "").lower()
    except ValueError:
        return ""


def _is_civitai_host(url: str) -> bool:
    host = _civitai_host(url)
    return host == "civitai.com" or host.endswith(".civitai.com")


class _CivitaiRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        request = super().redirect_request(req, fp, code, msg, headers, newurl)
        if request is not None and not _is_civitai_host(newurl):
            request.remove_header("Authorization")
        return request


# 同じファイルの DL が同時に走ると .part が競合するため、ファイル名単位で1本に絞る。
_civitai_dl_targets: set[str] = set()
_civitai_dl_targets_lock = threading.Lock()
# 宣言サイズが無いときの受信上限（これを超える流れは異常として止める）。
_CIVITAI_DL_HARD_CAP = 12 * 1024 * 1024 * 1024


def _prune_civitai_jobs() -> None:
    """終わった DL ジョブを溜め続けない（10分経過で削除し、全体にも上限を設ける）。"""
    now = time.time()
    with _civitai_jobs_lock:
        stale = [
            job_id
            for job_id, job in _civitai_jobs.items()
            if job.get("state") in ("done", "error") and now - float(job.get("created") or now) > 600
        ]
        for job_id in stale:
            _civitai_jobs.pop(job_id, None)
        finished = sorted(
            (job_id for job_id, job in _civitai_jobs.items() if job.get("state") in ("done", "error")),
            key=lambda job_id: float(_civitai_jobs[job_id].get("created") or 0),
        )
        while len(_civitai_jobs) > 50 and finished:
            _civitai_jobs.pop(finished.pop(0), None)


def _civitai_download_worker(job_id: str, model_id: str, version_id: str) -> None:
    def update(**fields: object) -> None:
        with _civitai_jobs_lock:
            job = _civitai_jobs.get(job_id)
            if job is not None:
                job.update(fields)

    claimed: str | None = None
    try:
        version = civitai_get(f"/model-versions/{version_id}")
        model_info = version.get("model") or {}
        # バージョンが、指定されたモデルに属するものか照合する（取り違え防止）。
        owner_id = str(model_info.get("id") or "")
        if owner_id and owner_id != str(model_id):
            raise RuntimeError("モデルの情報が一致しませんでした。")
        kind = civitai_kind_of(str(model_info.get("type") or ""))
        if not kind:
            raise RuntimeError("この種類のモデルはダウンロード対象にしていません。")
        files = [f for f in (version.get("files") or []) if isinstance(f, dict) and f.get("downloadUrl")]
        if not files:
            raise RuntimeError("ダウンロードできるファイルが見つかりませんでした。")
        chosen = next((f for f in files if f.get("primary")), files[0])
        filename = Path(str(chosen.get("name") or f"civitai_{version_id}.safetensors")).name
        if not filename:
            raise RuntimeError("ファイル名を確認できませんでした。")
        download_url = str(chosen["downloadUrl"])
        if not _is_civitai_host(download_url):
            raise RuntimeError("ダウンロード先が Civitai の公式ドメインではありませんでした。")
        folders = studio_models.model_folders(kind)
        folder = folders[0] if folders else (ROOT / "models" / "loras" if kind == "loras" else COMFY_DIR / "models" / "checkpoints")
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / filename
        if target.is_file():
            update(state="done", local_id=filename, kind=kind, received=int(target.stat().st_size), total=int(target.stat().st_size))
            return
        with _civitai_dl_targets_lock:
            if filename in _civitai_dl_targets:
                raise RuntimeError("同じファイルのダウンロードが進行中です。終わってから、もう一度押してください。")
            _civitai_dl_targets.add(filename)
            claimed = filename
        total = int(float(chosen.get("sizeKB") or 0) * 1024)
        # 宣言サイズの2割増し（宣言が無いときは固定の上限）を超えたら、異常な流れとして止める。
        cap = int(total * 1.2) if total > 0 else _CIVITAI_DL_HARD_CAP
        update(state="downloading", total=total, kind=kind)
        request = urllib.request.Request(download_url, headers={"User-Agent": "AtelierR/1.0 (local studio)"})
        token = civitai_token()
        if token:
            request.add_header("Authorization", f"Bearer {token}")
        temporary = folder / (filename + ".part")
        received = 0
        downloaded = False
        try:
            opener = urllib.request.build_opener(_CivitaiRedirectHandler())
            with opener.open(request, timeout=120) as response, temporary.open("wb") as handle:
                while True:
                    chunk = response.read(1024 * 512)
                    if not chunk:
                        break
                    received += len(chunk)
                    if received > cap:
                        raise RuntimeError("ファイルが想定より大きいため、ダウンロードを中断しました。")
                    handle.write(chunk)
                    update(received=received)
            downloaded = True
        except urllib.error.HTTPError as error:
            if error.code in (401, 403):
                raise RuntimeError("Civitai の認証で弾かれました。キー（civitai_token.txt）の権限ではダウンロードできない可能性があります。") from error
            raise RuntimeError(f"ダウンロードに失敗しました（HTTP {error.code}）。") from error
        except urllib.error.URLError as error:
            raise RuntimeError("ダウンロードに失敗しました（接続エラー）。") from error
        finally:
            # 成功・失敗・例外のどの経路でも、未完成の .part は残さない。
            if not downloaded:
                temporary.unlink(missing_ok=True)
        if received <= 0:
            raise RuntimeError("ファイルを取得できませんでした。")
        os.replace(temporary, target)
        # カード登録: 出典URLは必須。プレビューはバージョンのサンプル画像から作る（失敗しても登録は続ける）。
        url = f"https://civitai.com/models/{model_id}?modelVersionId={version_id}"
        preview_name = ""
        images = [img for img in (version.get("images") or []) if isinstance(img, dict) and img.get("url")]
        if images:
            try:
                preview_url = _first_image_url(images)
                if _is_civitai_host(preview_url):
                    img_request = urllib.request.Request(preview_url, headers={"User-Agent": "AtelierR/1.0 (local studio)"})
                    with urllib.request.urlopen(img_request, timeout=30) as response:
                        preview_name = studio_models.write_preview(kind, filename, response.read())
            except Exception:
                preview_name = ""
        with _cards_lock:
            cards = studio_models.read_cards()
            bucket = cards.setdefault(kind, {})
            current = bucket.get(filename) if isinstance(bucket.get(filename), dict) else {}
            stored = dict(current)
            stored["preview"] = preview_name or str(current.get("preview") or "")
            stored["url"] = url
            bucket[filename] = stored
            write_json_atomic(CARDS_PATH, cards)
        update(state="done", local_id=filename, received=received)
    except RuntimeError as error:
        update(state="error", error=str(error))
    except Exception as error:  # 予期しない失敗でもジョブは必ず終わらせる
        update(state="error", error=f"ダウンロードに失敗しました: {error.__class__.__name__}")
    finally:
        if claimed is not None:
            with _civitai_dl_targets_lock:
                _civitai_dl_targets.discard(claimed)


def start_civitai_download(model_id: str, version_id: str) -> dict:
    if not model_id.isdigit() or not version_id.isdigit():
        raise ValueError("モデルを確認してください。")
    _prune_civitai_jobs()
    job_id = uuid.uuid4().hex[:12]
    with _civitai_jobs_lock:
        _civitai_jobs[job_id] = {"state": "starting", "received": 0, "total": 0, "error": "", "local_id": "", "kind": "", "created": time.time()}
    threading.Thread(target=_civitai_download_worker, args=(job_id, model_id, version_id), daemon=True).start()
    return {"job": job_id}


def civitai_download_status(job_id: str) -> dict | None:
    _prune_civitai_jobs()
    with _civitai_jobs_lock:
        job = _civitai_jobs.get(job_id)
        return dict(job) if job is not None else None
