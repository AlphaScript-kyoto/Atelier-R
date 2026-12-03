"""Atelier R。ComfyUI のノード画面の代わりに、ブラウザへこの画面を出します。"""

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

import train_api

ROOT = Path(__file__).resolve().parents[1]
COMFY_DIR = ROOT / "ComfyUI"
STATIC_DIR = Path(__file__).resolve().parent / "static"
EXTRA_WORDS_PATH = Path(__file__).resolve().parent / "extra_words.txt"
TRIGGER_EXTRAS_PATH = Path(__file__).resolve().parent / "lora_triggers.json"
LORA_NAMES_PATH = Path(__file__).resolve().parent / "lora_names.json"
CARDS_PATH = Path(__file__).resolve().parent / "model_cards.json"
PREVIEW_DIR = STATIC_DIR / "previews"
_cards_lock = threading.Lock()
_extra_words_lock = threading.Lock()
_trigger_extras_lock = threading.Lock()
_lora_names_lock = threading.Lock()
AGENT_TOKEN_PATH = ROOT / "agent_token.txt"
COMFY_URL = "http://127.0.0.1:8188"
STUDIO_HOST = "127.0.0.1"
STUDIO_PORT = 8189
TAILSCALE_IPV4: str | None = None
TAILSCALE_DNS: str | None = None
OUTPUT_DIR = COMFY_DIR / "output"
FINISH_ENGINE = ROOT.parent / "i-upscaling"
FINISH_EXE = FINISH_ENGINE / "realesrgan-ncnn-vulkan.exe"
FINISH_MODELS = {
    "anime": "realesrgan-x4plus-anime",
    "photo": "realesrgan-x4plus",
}
FINISH_MAX_SIDE = 8192
_finish_lock = threading.Lock()
CLIENT_ID = str(uuid.uuid4())
_progress_state: dict[str, dict] = {}
_stage: dict[str, str] = {}

CHECKPOINT_NAMES = {
    "1_animemixillustrious_v8.safetensors": "AnimeMix v8",
    "2_EstellaXL.safetensors": "EstellaXL",
    "3_HolyMix_00002_.safetensors": "Holy Mix",
}
LORA_CATALOG = {
    "olivia.safetensors": {
        "name": "Olivia von Ecclesia",
        "preview": "/olivia-preview.png",
        "triggers": [
            "liv (long blonde wavy hair, emerald eyes)",
            "red and black royal dress with gold trim",
            "ornate black gauntlets on both arms",
            "black chest plate",
        ],
    },
    "super-creek.safetensors": {
        "name": "Super Creek",
        "triggers": [
            "d4pv95de878c73flsqv0",
            "super creek \\(umamusume\\)",
        ],
    },
    "hina_flux2klein4b_asianMix_v5.0-lora.safetensors": {
        "name": "Hina Asian Mix v5",
        "triggers": [
            "Hyper-realistic photographic",
            "extremely high-resolution details",
            "realism pushed to extreme",
            "fine texture",
            "incredibly lifelike",
            "asian woman",
        ],
    },
    "Elegg_-_Goddess_of_Victory_Nikke_Various_Outfits.safetensors": {
        "name": "Elegg",
        "triggers": ["EleggNK"],
        "shared": [
            "purple eyes",
            "short hair",
            "blonde hair",
            "hair intakes",
            "hair over eyes",
            "two-tone hair",
            "multicolored hair",
            "ahoge",
        ],
        "outfits": [
            {
                "name": "Default",
                "triggers": [
                    "Elegg_Base",
                    "bare shoulders",
                    "high collar",
                    "black sports bra",
                    "white crop top",
                    "crop top overhang",
                    "long sleeves",
                    "shoulder cutout",
                    "black gloves",
                    "yellow gloves",
                    "two-tone gloves",
                    "suspenders",
                    "grey shorts",
                    "micro shorts",
                    "denim shorts",
                    "black belt",
                    "thigh strap",
                    "whte socks",
                    "tabi",
                    "sandals",
                    "yellow footwear",
                ],
            },
            {
                "name": "Boom and Shock",
                "triggers": [
                    "Elegg_Boom",
                    "underboob",
                    "yellow bikini",
                    "tube top",
                    "see-through",
                    "cleavage cutout",
                    "heart cutout",
                    "rabbit choker",
                    "black choker",
                    "yellow gloves",
                    "single glove",
                    "slingshot swimsuit",
                    "crocs",
                    "white footwear",
                    "body writing",
                    "oficial alternate costume",
                ],
            },
            {
                "name": "Formal Dress",
                "triggers": [
                    "Elegg_Formal",
                    "short dress",
                    "halter dress",
                    "silver dress",
                    "white elbow gloves",
                    "bridal gauntlets",
                    "cleavage cutout",
                    "underboob cutout",
                    "silver skirt",
                    "miniskirt",
                    "jewelry",
                    "thigh strap",
                    "high heels",
                    "strappy heels",
                    "black footwear",
                    "bare shoulders",
                    "sideboob",
                    "alternate costume",
                ],
            },
            {
                "name": "Bunny Girl",
                "triggers": [
                    "Elegg_Bunny",
                    "rabbit ears",
                    "fake animal ears",
                    "playboy bunny",
                    "rabbit tail",
                    "yellow leotard",
                    "strapless leotard",
                    "yellow bowtie",
                    "detached collar",
                    "white elbow gloves",
                    "lace-trimmed gloves",
                    "wrist cuffs",
                    "white pantyhose",
                    "fishnet pantyhose",
                    "thigh strap",
                    "see-through navel",
                    "see-through leotard",
                    "alternate costume",
                ],
            },
            {
                "name": "Harem",
                "triggers": [
                    "Elegg_Harem",
                    "alternate costume",
                    "yellow outfit",
                    "pelvic curtain",
                    "armlet",
                    "dancer",
                    "breast curtains",
                    "harem outfit",
                    "mouth veil",
                ],
            },
            {
                "name": "Cow Girl",
                "triggers": [
                    "Elegg_Cow",
                    "hairband",
                    "fake animal ears",
                    "fake horns",
                    "cow ears",
                    "cow horns",
                    "ear tag",
                    "black choker",
                    "cow tail",
                    "animal print",
                    "micro bikini",
                    "neck bell",
                    "cowbell",
                    "cow print bikini",
                    "print thighhighs",
                    "elbow gloves",
                    "alternate costume",
                ],
            },
        ],
    },
}
RATIOS = [
    {"id": "1:2", "label": "1:2", "width": 768, "height": 1536, "column": "portrait"},
    {"id": "2:1", "label": "2:1", "width": 1536, "height": 768, "column": "landscape"},
    {"id": "9:16", "label": "9:16", "width": 768, "height": 1344, "column": "portrait"},
    {"id": "16:9", "label": "16:9", "width": 1344, "height": 768, "column": "landscape"},
    {"id": "2:3", "label": "2:3", "width": 832, "height": 1216, "column": "portrait"},
    {"id": "3:2", "label": "3:2", "width": 1216, "height": 832, "column": "landscape"},
    {"id": "3:4", "label": "3:4", "width": 896, "height": 1152, "column": "portrait"},
    {"id": "4:3", "label": "4:3", "width": 1152, "height": 896, "column": "landscape"},
    {"id": "4:5", "label": "4:5", "width": 896, "height": 1120, "column": "portrait"},
    {"id": "5:4", "label": "5:4", "width": 1120, "height": 896, "column": "landscape"},
    {"id": "1:1", "label": "1:1", "width": 1024, "height": 1024, "column": "full"},
    {"id": "note", "label": "noteアイキャッチ", "width": 1280, "height": 670, "column": "full"},
    {"id": "custom", "label": "カスタム", "width": 0, "height": 0, "column": "full"},
]
RATIO_BY_ID = {item["id"]: item for item in RATIOS if item["id"] != "custom"}
MIN_SIDE = 512
MAX_SIDE = 7680
MAX_PIXELS = 7680 * 4320
DIRECT_LONG_SIDE = 1536
# 拡大後の画像を1枚あたり幅×高さ×12バイトで持つ。合計4GBを超える枚数は受け付けない。
BYTES_PER_PIXEL = 12
MAX_OUTPUT_BYTES = 4 * 1024 * 1024 * 1024
VARY_COUNT = 3
VARY_DENOISE = 0.55
# 顔リファイン（2026-12-03 持ち主決定）: 生成後に顔だけを切り出して描き直し、貼り戻す任意工程。
# 検出モデルは deepghs/anime_face_detection v1.4_n（YOLO 系 ONNX、MIT）。
# 入手元: https://huggingface.co/deepghs/anime_face_detection （face_detect_v1.4_n/model.onnx）
FACE_REFINE_DENOISE = 0.35
FACE_REFINE_TARGET_SIDE = 768
FACE_REFINE_EYE_SUFFIX = ", detailed eyes, beautiful detailed eyes"
FACE_DETECT_MODEL_PATH = Path(__file__).resolve().parent / "anime_face_detect.onnx"
COLOR_GRADE_V4_ANCHORS = ((0, 0), (60, 31), (120, 53), (170, 66), (205, 93), (230, 131), (252, 169), (255, 175))
COLOR_GRADE_V4_HUE_LOW = 24.0
COLOR_GRADE_V4_HUE_HIGH = 58.0
COLOR_GRADE_V4_FEATHER = 8.0
COLOR_GRADE_V4_OTHER_SCALE = 0.90
FACE_DETECT_THRESHOLD = 0.28
QUEUE_LIMIT = 10
EXPAND_PADS = (128, 256, 384)
EXPAND_PROMPT_SUFFIX = ", extended background, continuing the same background, same curtains, same wall, matching lighting, no extra objects, no extra people"
EXPAND_NEGATIVE_SUFFIX = ", extra person, duplicate, cloned character, umbrella, parasol, new object, frame, border"

_comfy_process: subprocess.Popen | None = None
_jobs: dict[str, dict] = {}
_jobs_lock = threading.Lock()
_refine_jobs: dict[str, dict] = {}
_refine_lock = threading.Lock()
_face_session = None
_face_session_lock = threading.Lock()


def comfy_is_up() -> bool:
    try:
        with urllib.request.urlopen(f"{COMFY_URL}/system_stats", timeout=2) as response:
            return response.status == 200
    except (OSError, urllib.error.URLError):
        return False


def is_tailscale_ipv4(address: str) -> bool:
    parts = address.split(".")
    if len(parts) != 4:
        return False
    try:
        numbers = [int(part) for part in parts]
    except ValueError:
        return False
    return numbers[0] == 100 and 64 <= numbers[1] <= 127 and all(0 <= number <= 255 for number in numbers)


def refresh_tailscale_names() -> None:
    """このPCの Tailscale アドレスを起動のたびに読み直します。"""
    global TAILSCALE_IPV4, TAILSCALE_DNS
    TAILSCALE_IPV4 = None
    TAILSCALE_DNS = None
    try:
        ip_result = subprocess.run(
            ["tailscale", "ip", "-4"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return
    lines = [line.strip() for line in (ip_result.stdout or "").splitlines() if line.strip()]
    if ip_result.returncode == 0 and lines and is_tailscale_ipv4(lines[0]):
        TAILSCALE_IPV4 = lines[0]
    try:
        status = subprocess.run(
            ["tailscale", "status", "--json"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if status.returncode == 0 and status.stdout:
            payload = json.loads(status.stdout)
            name = str((payload.get("Self") or {}).get("DNSName") or "").strip().rstrip(".").lower()
            if name and "." in name:
                TAILSCALE_DNS = name
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        return


def read_agent_token() -> str:
    try:
        token = AGENT_TOKEN_PATH.read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    if len(token) < 32 or any(character.isspace() for character in token):
        return ""
    return token


def ensure_agent_token() -> None:
    if read_agent_token():
        print(f"Muse用の合言葉: {AGENT_TOKEN_PATH.name}", flush=True)
        return
    AGENT_TOKEN_PATH.write_text(secrets.token_urlsafe(32) + "\n", encoding="utf-8")
    print(f"Muse用の合言葉を作りました: {AGENT_TOKEN_PATH.name}", flush=True)
    print("このファイルは GitHub には上げません。中身を人に見せないでください。", flush=True)


_agent_peer_ips: set[str] = set()
_agent_peer_checked = 0.0
_agent_peer_lock = threading.Lock()


def agent_peer_ips() -> set[str]:
    """tag:agent が付いた端末の Tailscale アドレスです。番号は起動のたびに読み直します。"""
    global _agent_peer_ips, _agent_peer_checked
    now = time.time()
    with _agent_peer_lock:
        if _agent_peer_checked and now - _agent_peer_checked < 30:
            return set(_agent_peer_ips)
    found: set[str] = set()
    try:
        status = subprocess.run(
            ["tailscale", "status", "--json"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if status.returncode != 0 or not status.stdout:
            raise OSError("tailscale status failed")
        payload = json.loads(status.stdout)
        peers = payload.get("Peer") or {}
        values = peers.values() if isinstance(peers, dict) else peers
        for peer in values:
            tags = [str(tag) for tag in (peer.get("Tags") or [])]
            if "tag:agent" not in tags:
                continue
            for address in peer.get("TailscaleIPs") or []:
                text = str(address).strip()
                if text:
                    found.add(text)
    except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
        with _agent_peer_lock:
            return set(_agent_peer_ips)
    with _agent_peer_lock:
        _agent_peer_ips = found
        _agent_peer_checked = time.time()
        return set(found)


def studio_hosts() -> set[str]:
    hosts = {f"{STUDIO_HOST}:{STUDIO_PORT}"}
    if TAILSCALE_IPV4:
        hosts.add(f"{TAILSCALE_IPV4}:{STUDIO_PORT}")
    if TAILSCALE_DNS:
        hosts.add(f"{TAILSCALE_DNS}:{STUDIO_PORT}")
    return hosts


def port_is_open(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.4)
        return sock.connect_ex((STUDIO_HOST, port)) == 0


APP_NAME = "Atelier R"


def start_comfy_if_needed() -> None:
    global _comfy_process
    if comfy_is_up():
        print("画像エンジンはすでに起動しています。", flush=True)
        return
    if port_is_open(8188):
        print("画像エンジンの起動を待っています。", flush=True)
        for _ in range(30):
            if comfy_is_up():
                return
            time.sleep(1)
        print("画像エンジンが応答しません。この画面のメッセージを確認してください。", flush=True)
        return
    python = COMFY_DIR / ".venv" / "Scripts" / "python.exe"
    if not python.exists():
        raise SystemExit("ComfyUI の Python が見つかりません。README の「最初の準備」を実行してください。")
    print("画像エンジンを起動しています。初回は 30 秒ほどかかります。")
    _comfy_process = subprocess.Popen(
        [str(python), "main.py", "--listen", "127.0.0.1", "--port", "8188"],
        cwd=COMFY_DIR,
    )


def stop_comfy_if_we_started() -> None:
    if _comfy_process is None or _comfy_process.poll() is not None:
        return
    _comfy_process.terminate()
    try:
        _comfy_process.wait(timeout=8)
    except subprocess.TimeoutExpired:
        _comfy_process.kill()


def comfy_json(method: str, path: str, payload: dict | None = None, timeout: int = 30):
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        COMFY_URL + path,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read()
            if not raw:
                return {}
            return json.loads(raw.decode("utf-8"))
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", errors="replace")
        raise RuntimeError(detail or error.reason) from error
    except (urllib.error.URLError, TimeoutError) as error:
        raise RuntimeError("画像エンジンに接続できませんでした。") from error


def read_extra_words() -> list[str]:
    if not EXTRA_WORDS_PATH.is_file():
        return []
    try:
        lines = EXTRA_WORDS_PATH.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    words = []
    seen = set()
    for line in lines:
        word = line.strip()
        if not word or word.startswith("#"):
            continue
        word = word[:200]
        if word in seen:
            continue
        seen.add(word)
        words.append(word)
        if len(words) >= 300:
            break
    return words


def clean_extra_word(word: str) -> str:
    """入力欄の中身を、改行で割れない1つの言葉にする。"""
    return " ".join(str(word or "").replace("\u3000", " ").split())


def _append_extra_word(word: str) -> None:
    EXTRA_WORDS_PATH.parent.mkdir(parents=True, exist_ok=True)
    prefix = ""
    if EXTRA_WORDS_PATH.is_file() and EXTRA_WORDS_PATH.stat().st_size:
        with EXTRA_WORDS_PATH.open("rb") as handle:
            handle.seek(-1, os.SEEK_END)
            if handle.read(1) not in {b"\n", b"\r"}:
                prefix = "\n"
    with EXTRA_WORDS_PATH.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(f"{prefix}{word}\n")


def _drop_extra_word(word: str) -> None:
    if not EXTRA_WORDS_PATH.is_file():
        return
    kept = []
    removed = False
    for line in EXTRA_WORDS_PATH.read_text(encoding="utf-8").splitlines():
        if not removed and clean_extra_word(line) == word and not line.strip().startswith("#"):
            removed = True
            continue
        kept.append(line)
    temporary = EXTRA_WORDS_PATH.with_suffix(".txt.saving")
    temporary.write_text("\n".join(kept) + ("\n" if kept else ""), encoding="utf-8", newline="\n")
    os.replace(temporary, EXTRA_WORDS_PATH)


def save_extra_word(word: str, *, remove: bool = False) -> list[str]:
    cleaned = clean_extra_word(word)
    if not cleaned:
        raise ValueError("追加したい言葉を入力してください。")
    if cleaned.startswith("#"):
        raise ValueError("＃で始まる言葉は登録できません。")
    if len(cleaned) > 200:
        raise ValueError("言葉は200文字までです。")
    with _extra_words_lock:
        current = read_extra_words()
        known = {clean_extra_word(item) for item in current}
        if remove:
            if cleaned not in known:
                raise ValueError("その言葉は一覧にありません。")
            _drop_extra_word(cleaned)
        else:
            if cleaned in known:
                raise ValueError("その言葉は、すでに1つのボタンになっています。")
            if len(current) >= 300:
                raise ValueError("追加ワードは300個までです。")
            _append_extra_word(cleaned)
        return read_extra_words()


def tag_key(tag: str) -> str:
    return " ".join(tag.lower().split())


def split_tags(text: str) -> list[str]:
    """カンマで分けます。括弧の中のカンマは、一つの言葉として残します。"""
    tags: list[str] = []
    buf: list[str] = []
    depth = 0
    escaped = False
    for char in text:
        if escaped:
            buf.append(char)
            escaped = False
            continue
        if char == "\\":
            buf.append(char)
            escaped = True
            continue
        if char == "(":
            depth += 1
        elif char == ")":
            depth = max(0, depth - 1)
        if char == "," and depth == 0:
            tag = "".join(buf).strip()
            if tag:
                tags.append(tag)
            buf = []
            continue
        buf.append(char)
    tail = "".join(buf).strip()
    if tail:
        tags.append(tail)
    return tags


def strip_expand_suffix(text: str) -> str:
    cleaned = text.strip()
    if cleaned.endswith(EXPAND_PROMPT_SUFFIX):
        cleaned = cleaned[: -len(EXPAND_PROMPT_SUFFIX)]
    return cleaned.strip().strip(",")


def positive_text(raw: bytes) -> str:
    try:
        graph = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return ""
    if not isinstance(graph, dict):
        return ""
    for node in graph.values():
        if not isinstance(node, dict) or node.get("class_type") != "KSampler":
            continue
        ref = (node.get("inputs") or {}).get("positive")
        if not isinstance(ref, list) or not ref:
            continue
        target = graph.get(str(ref[0]))
        if not isinstance(target, dict):
            continue
        text = (target.get("inputs") or {}).get("text")
        if isinstance(text, str) and text.strip():
            return strip_expand_suffix(text)
    return ""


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


def _output_stamp() -> tuple[int, int]:
    if not OUTPUT_DIR.is_dir():
        return (0, 0)
    files = [path for path in OUTPUT_DIR.glob("studio_*.png") if not path.name.startswith("studio_expand_")]
    newest = max((path.stat().st_mtime for path in files), default=0)
    return (len(files), int(newest))


def _scan_lora_uses(stamp: tuple[int, int]) -> None:
    try:
        counts: dict[str, int] = {}
        if OUTPUT_DIR.is_dir():
            for path in OUTPUT_DIR.glob("studio_*.png"):
                if path.name.startswith("studio_expand_"):
                    continue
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
    cards = read_cards()
    seen: set[str] = set()
    found = []
    folders = model_folders("loras") or [ROOT / "models" / "loras"]
    for folder in folders:
        folder_path = Path(folder)
        if not folder_path.is_dir():
            continue
        for path in sorted(folder_path.glob("*.safetensors")):
            if path.name in seen:
                continue
            seen.add(path.name)
            header = read_safetensors_header(path)
            meta = header.get("__metadata__") if isinstance(header, dict) else {}
            if not isinstance(meta, dict):
                meta = {}
            listing = lora_listing(path.name)
            triggers = listing["triggers"]
            found.append({
                "id": path.name,
                "name": listing["name"],
                "trigger": triggers[0] if triggers else "",
                "triggers": triggers,
                "extra_triggers": listing.get("extra_triggers") or [],
                "mine": bool(meta.get("atelier_name") or meta.get("atelier_trigger")),
                "uses": counts.get(path.name, 0),
                **card_fields(cards, "loras", path.name),
                **base_fields("loras", path.name),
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
            files = [
                path
                for path in OUTPUT_DIR.glob("studio_*.png")
                if not path.name.startswith("studio_expand_")
            ]
            files.sort(key=lambda path: path.stat().st_mtime, reverse=True)
            for path in files:
                try:
                    stat = path.stat()
                except OSError:
                    continue
                params = work_params(png_prompt_graph(path))
                size = png_size(path)
                entries.append({
                    "filename": path.name,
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
    if not filename or Path(filename).name != filename or not filename.startswith("studio_"):
        return None
    path = OUTPUT_DIR / filename
    if not path.is_file():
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
    options = list_options()
    counts = lora_use_counts()
    entries, _building = works_index()
    checkpoint_uses: dict[str, int] = {}
    for entry in entries:
        name = entry.get("checkpoint") or ""
        if name:
            checkpoint_uses[name] = checkpoint_uses.get(name, 0) + 1
    return {
        "ready": bool(options.get("ready")),
        "checkpoints": [
            _with_source_fields({**item, "uses": checkpoint_uses.get(item["id"])})
            for item in options.get("checkpoints", [])
        ],
        "loras": [
            _with_source_fields({**item, "uses": counts.get(item["id"], 0)})
            for item in options.get("loras", [])
        ],
    }


def creator_thumb(filename: str, width: int) -> tuple[bytes, str] | None:
    """作品のサムネイル（JPEG）。作って保存し、次からは使い回す。"""
    if not filename or Path(filename).name != filename or not filename.startswith("studio_"):
        return None
    source = OUTPUT_DIR / filename
    if not source.is_file():
        return None
    width = max(160, min(960, int(width or 480)))
    try:
        stamp = int(source.stat().st_mtime)
    except OSError:
        stamp = 0
    cache = THUMB_DIR / f"{Path(filename).stem}_{stamp}_{width}.jpg"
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
    "ahegao", "sex toy", "anal", "deepthroat", "creampie",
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
]
WORK_FRAME_IDS = {item["id"] for item in WORK_FRAMES}
FRAMES_PATH = Path(__file__).resolve().parent / "work_frames.json"
_frames_lock = threading.Lock()


def write_json_atomic(path: Path, payload: object) -> None:
    """JSON を temp ファイル経由で書き換える（途中で落ちても元のファイルを壊さない）。"""
    temporary = path.with_name(path.name + ".saving")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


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
    return {"frames": WORK_FRAMES, "applied": read_work_frames()["applied"]}


def set_work_frame(filename: str, frame_id: str) -> dict:
    if not filename or Path(filename).name != filename or not filename.startswith("studio_"):
        raise ValueError("作品を確認してください。")
    if not (OUTPUT_DIR / filename).is_file():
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
    cards = read_cards()
    for kind in ("checkpoints", "loras"):
        for filename, card in (cards.get(kind) or {}).items():
            if not isinstance(card, dict):
                continue
            url = str(card.get("url") or "")
            model_id = _civitai_model_id(url)
            if not model_id:
                continue
            by_model.setdefault(model_id, filename)
            version_id = _civitai_version_id(url)
            if version_id:
                by_version.setdefault((model_id, version_id), filename)
    return by_model, by_version


def _civitai_card_record(model: dict, by_model: dict, by_version: dict) -> dict | None:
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
        cards = read_cards()
        card = (cards.get(kind) or {}).get(local_name) or {}
        wanted = _civitai_version_id(str(card.get("url") or "")) if isinstance(card, dict) else ""
        for version in versions:
            if str(version.get("id")) == wanted:
                chosen = version
                break
    if chosen is None:
        chosen = versions[0]
    version_id = str(chosen.get("id") or "")
    # カードはモデル単位の代表表示。ローカルに同モデルのファイルがあれば DL済みとする
    # （バージョン単位の厳密な対応は詳細画面側で持つ）。
    downloaded = bool(local_name)
    images = [img for img in (chosen.get("images") or []) if isinstance(img, dict)]
    preview = str(images[0].get("url") or "") if images else ""
    stats = model.get("stats") or {}
    creator = model.get("creator") or {}
    return {
        "id": f"civitai:{model_id}:{version_id}",
        "kind": kind,
        "name": str(model.get("name") or ""),
        "version_name": str(chosen.get("name") or ""),
        "preview": preview,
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
        "uses": 0,
        "url": f"https://civitai.com/models/{model_id}?modelVersionId={version_id}",
    }


def _scan_civitai_catalog(stamp: tuple) -> None:
    try:
        by_model, by_version = civitai_local_maps()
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
            record = _civitai_card_record(model, by_model, by_version)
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
    records = []
    for model in data.get("items") or []:
        if isinstance(model, dict):
            record = _civitai_card_record(model, by_model, by_version)
            if record:
                records.append(record)
    return {"models": records}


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
        folders = model_folders(kind)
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
                preview_url = str(images[0]["url"])
                if _is_civitai_host(preview_url):
                    img_request = urllib.request.Request(preview_url, headers={"User-Agent": "AtelierR/1.0 (local studio)"})
                    with urllib.request.urlopen(img_request, timeout=30) as response:
                        preview_name = write_preview(kind, filename, response.read())
            except Exception:
                preview_name = ""
        with _cards_lock:
            cards = read_cards()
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
    _private_word_cache["at"] = 0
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
    _private_word_cache["at"] = 0
    return {"ok": True, "id": path.name}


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
    extras = read_trigger_extras()
    for folder in model_folders("loras"):
        if not folder.is_dir():
            continue
        for path in folder.glob("*.safetensors"):
            header = read_safetensors_header(path)
            meta = header.get("__metadata__") if isinstance(header, dict) else None
            if not isinstance(meta, dict):
                meta = {}
            learned = clean_trigger_word(str(meta.get("atelier_trigger") or ""))
            for text in extras.get(path.name, []):
                if private_lora_token(text):
                    add_private_word(owners, path.name, text)
            if path.name in LORA_CATALOG:
                continue
            for text in lora_trigger_list(meta, path.name):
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
    return _base_key_of(text)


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
        saved = ((read_cards().get("loras") or {}).get(loras[0][0]) or {})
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


def png_size(path: Path) -> tuple[int, int] | None:
    try:
        with path.open("rb") as handle:
            header = handle.read(24)
    except OSError:
        return None
    if len(header) < 24 or header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
        return None
    width, height = struct.unpack(">II", header[16:24])
    if width < 64 or height < 64:
        return None
    return width, height


def output_image_path(source: object) -> Path:
    if not isinstance(source, dict):
        raise ValueError("元の絵が見つかりません。一覧の絵をもう一度開いてください。")
    filename = str(source.get("filename") or "")
    subfolder = str(source.get("subfolder") or "").replace("\\", "/").strip("/")
    if not filename or Path(filename).name != filename or filename.startswith("."):
        raise ValueError("元の絵が見つかりません。一覧の絵をもう一度開いてください。")
    if Path(filename).suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp"}:
        raise ValueError("この形式の絵からは作れません。")
    parts = [part for part in subfolder.split("/") if part] if subfolder else []
    if any(part in {".", ".."} for part in parts):
        raise ValueError("元の絵が見つかりません。一覧の絵をもう一度開いてください。")
    path = OUTPUT_DIR.joinpath(*parts, filename).resolve()
    root = OUTPUT_DIR.resolve()
    if path != root and root not in path.parents:
        raise ValueError("元の絵が見つかりません。一覧の絵をもう一度開いてください。")
    return path


def output_image_file(source: object) -> tuple[Path, str]:
    path = output_image_path(source)
    if not path.is_file():
        raise ValueError("元の絵が見つかりません。一覧の絵をもう一度開いてください。")
    relative = path.relative_to(OUTPUT_DIR.resolve()).as_posix()
    return path, f"{relative} [output]"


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
    return [item for item in loras if lora_fits(checkpoint_base, lora_bases.get(item[0], "unknown"))]


def skipped_loras(loras: list[tuple[str, float]], checkpoint_base: str, lora_bases: dict) -> list[str]:
    return [item[0] for item in loras if not lora_fits(checkpoint_base, lora_bases.get(item[0], "unknown"))]


def flux_tuning(body: dict) -> dict:
    """FLUX のときだけ使う設定。指定がなければ steps 20、guidance 3.5。"""
    try:
        steps = int(body.get("steps") or FLUX_DEFAULT_STEPS)
        guidance = float(body.get("guidance") if body.get("guidance") not in (None, "") else FLUX_DEFAULT_GUIDANCE)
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
    if steps not in SDXL_AGENT_STEPS:
        raise ValueError("steps は 8 / 20 / 28 のいずれかにしてください。")
    return dict(SDXL_AGENT_SAMPLER[steps])


def flux2_tuning(body: dict, entry: dict) -> dict:
    """FLUX.2 Klein の設定。既定は公式ワークフロー（蒸留版 4 ステップ / cfg 1、base 版 20 ステップ / cfg 5）。"""
    preset = FLUX2_DISTILLED if entry.get("distilled", True) else FLUX2_BASE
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
    options = list_options()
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
        fitted = [(SDXL_LIGHTNING_LORA, 1.0)] + fitted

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
            "inputs": {"steps": spec.get("steps", FLUX2_DISTILLED["steps"]), "width": width, "height": height},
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
                "cfg": spec.get("cfg", FLUX2_DISTILLED["cfg"]),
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
            "inputs": {"conditioning": ["4", 0], "guidance": spec.get("guidance", FLUX_DEFAULT_GUIDANCE)},
        }
        graph["7"] = {
            "class_type": "KSampler",
            "inputs": {
                "model": model_ref,
                "seed": seed,
                "steps": spec.get("steps", FLUX_DEFAULT_STEPS),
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
        graph = build_vary(face_refine_spec(spec, annotation, draw_w, draw_h), "muse/refine")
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
    if grade != "v4":
        return False
    import numpy as np
    from PIL import Image
    from PIL.PngImagePlugin import PngInfo

    image = Image.open(path)
    saved_info = {key: value for key, value in image.info.items() if isinstance(value, str)}
    hsv = np.asarray(image.convert("RGB").convert("HSV")).astype(np.float32)
    hue_deg = hsv[..., 0] * (360.0 / 255.0)
    sat = hsv[..., 1]
    anchor_in = np.array([point[0] for point in COLOR_GRADE_V4_ANCHORS], dtype=np.float32)
    anchor_out = np.array([point[1] for point in COLOR_GRADE_V4_ANCHORS], dtype=np.float32)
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
            extras["steps"] = spec.get("steps", FLUX_DEFAULT_STEPS)
            extras["guidance"] = spec.get("guidance", FLUX_DEFAULT_GUIDANCE)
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
        with _frames_lock:
            state = read_work_frames()
            changed = False
            for record in deleted:
                if record["subfolder"]:
                    continue
                if state["applied"].pop(record["filename"], None) is not None:
                    changed = True
            if changed:
                write_json_atomic(FRAMES_PATH, state)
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


def remember_job(prompt_id: str, seed: int, source: str, token: str | None = None) -> None:
    with _jobs_lock:
        if token:
            _jobs.pop(token, None)
        _jobs[prompt_id] = {
            "seed": seed,
            "created": time.time(),
            "source": source,
            "finished": False,
        }
        trim_jobs()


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
    if images and face_refine_pending(prompt_id, images):
        with _jobs_lock:
            _stage[prompt_id] = postprocess_stage(prompt_id)
        return running_status(prompt_id, known)
    finish_job(prompt_id)
    folders = {image["subfolder"] for image in images}
    saved_dir = OUTPUT_DIR / folders.pop() if len(folders) == 1 else OUTPUT_DIR
    return {"state": "done", "seed": known["seed"], "images": images, "videos": videos, "output_dir": str(saved_dir)}


class StudioHandler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:
        if str(args[1:2]) not in {"('200',)", "('304',)"}:
            super().log_message(fmt, *args)

    def log_error(self, fmt: str, *args) -> None:
        if args and args[0] == 404:
            return
        super().log_error(fmt, *args)

    def bearer_token(self) -> str:
        header = self.headers.get("Authorization") or ""
        scheme, _, value = header.partition(" ")
        if scheme.lower() != "bearer":
            return ""
        return value.strip()

    def client_ip(self) -> str:
        host = str(self.client_address[0] if self.client_address else "")
        if host.startswith("::ffff:"):
            return host.removeprefix("::ffff:")
        return host

    def agent_authorized(self) -> bool:
        presented = self.bearer_token()
        expected = read_agent_token()
        if presented and expected and hmac.compare_digest(presented, expected):
            return True
        # 合言葉をチャットに出さず、tag:agent の端末だけを通す。
        return self.client_ip() in agent_peer_ips()

    def reject_agent(self) -> None:
        self.send_json({"error": "合言葉が違います。"}, status=401)

    def for_agent(self, payload: dict) -> dict:
        images = payload.get("images")
        if not images:
            return payload
        copied = dict(payload)
        copied["images"] = []
        for image in images:
            item = dict(image)
            query = urllib.parse.urlparse(str(item.get("url") or "")).query
            if query:
                item["url"] = "/api/agent/image?" + query
            copied["images"].append(item)
        return copied

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/agent/options":
            if not self.agent_authorized():
                self.reject_agent()
                return
            self.send_json(list_options())
            return
        if parsed.path.startswith("/api/agent/jobs/"):
            if not self.agent_authorized():
                self.reject_agent()
                return
            prompt_id = parsed.path.removeprefix("/api/agent/jobs/")
            self.send_json(self.for_agent(job_status(prompt_id)))
            return
        if parsed.path == "/api/agent/image":
            if not self.agent_authorized():
                self.reject_agent()
                return
            self.send_image(urllib.parse.parse_qs(parsed.query))
            return
        if parsed.path == "/api/options":
            self.send_json(list_options())
            return
        if parsed.path.startswith("/api/jobs/"):
            prompt_id = parsed.path.removeprefix("/api/jobs/")
            self.send_json(job_status(prompt_id))
            return
        if parsed.path == "/api/image":
            self.send_image(urllib.parse.parse_qs(parsed.query))
            return
        if parsed.path == "/api/video-file":
            self.send_video(urllib.parse.parse_qs(parsed.query))
            return
        if parsed.path == "/api/train/history":
            if not self.from_studio_get():
                self.send_json({"error": "この操作は Atelier R の画面からだけ受け付けます。"}, status=403)
                return
            self.send_json({"datasets": train_api.list_history(), "tasks": train_api.list_tasks(), "loras": atelier_loras()})
            return
        if parsed.path == "/api/train/status":
            if not self.from_studio_get():
                self.send_json({"error": "この操作は Atelier R の画面からだけ受け付けます。"}, status=403)
                return
            self.send_json(train_api.job_status())
            return
        if parsed.path == "/api/train/dataset":
            query = urllib.parse.parse_qs(parsed.query)
            if not self.from_studio_get():
                self.send_json({"error": "この操作は Atelier R の画面からだけ受け付けます。"}, status=403)
                return
            try:
                self.send_json(train_api.dataset_view((query.get("id") or [""])[0]))
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
            return
        if parsed.path == "/api/train/preview":
            query = urllib.parse.parse_qs(parsed.query)
            if not self.from_studio_get():
                self.send_error(403)
                return
            try:
                path = train_api.preview_file((query.get("dataset") or [""])[0], (query.get("name") or [""])[0])
            except ValueError:
                self.send_error(404)
                return
            data = path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
            return
        if parsed.path == "/api/train/image":
            query = urllib.parse.parse_qs(parsed.query)
            if not self.from_studio_get():
                self.send_error(403)
                return
            try:
                path = train_api.image_file((query.get("dataset") or [""])[0], (query.get("name") or [""])[0])
            except ValueError:
                self.send_error(404)
                return
            data = path.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "image/jpeg")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
            return
        if parsed.path == "/api/creator/works":
            if not self.from_studio_get():
                self.send_json({"error": "この操作は Atelier R の画面からだけ受け付けます。"}, status=403)
                return
            query = urllib.parse.parse_qs(parsed.query)
            try:
                offset = max(0, int((query.get("offset") or ["0"])[0]))
                limit = max(1, min(60, int((query.get("limit") or ["30"])[0])))
            except ValueError:
                offset, limit = 0, 30
            self.send_json(creator_works(
                (query.get("creator") or [""])[0], offset, limit,
                (query.get("checkpoint") or [""])[0], (query.get("lora") or [""])[0]))
            return
        if parsed.path == "/api/creator/work":
            if not self.from_studio_get():
                self.send_json({"error": "この操作は Atelier R の画面からだけ受け付けます。"}, status=403)
                return
            query = urllib.parse.parse_qs(parsed.query)
            detail = creator_work_detail((query.get("filename") or [""])[0])
            if detail is None:
                self.send_json({"error": "作品が見つかりませんでした。"}, status=404)
                return
            self.send_json(detail)
            return
        if parsed.path == "/api/creator/models":
            if not self.from_studio_get():
                self.send_json({"error": "この操作は Atelier R の画面からだけ受け付けます。"}, status=403)
                return
            self.send_json(creator_models())
            return
        if parsed.path == "/api/creator/thumb":
            query = urllib.parse.parse_qs(parsed.query)
            try:
                width = int((query.get("w") or ["480"])[0])
            except ValueError:
                width = 480
            found = creator_thumb((query.get("filename") or [""])[0], width)
            if found is None:
                self.send_error(404)
                return
            data, content_type = found
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)
            return
        if parsed.path == "/api/creator/frames":
            if not self.from_studio_get():
                self.send_json({"error": "この操作は Atelier R の画面からだけ受け付けます。"}, status=403)
                return
            self.send_json(work_frames_state())
            return
        if parsed.path == "/api/creator/civitai":
            if not self.from_studio_get():
                self.send_json({"error": "この操作は Atelier R の画面からだけ受け付けます。"}, status=403)
                return
            self.send_json(civitai_catalog())
            return
        if parsed.path == "/api/creator/civitai-model":
            if not self.from_studio_get():
                self.send_json({"error": "この操作は Atelier R の画面からだけ受け付けます。"}, status=403)
                return
            query = urllib.parse.parse_qs(parsed.query)
            try:
                detail = civitai_model_detail((query.get("model_id") or [""])[0])
            except RuntimeError as error:
                self.send_json({"error": str(error)}, status=502)
                return
            if detail is None:
                self.send_json({"error": "モデルが見つかりませんでした。"}, status=404)
                return
            self.send_json(detail)
            return
        if parsed.path == "/api/creator/civitai-search":
            if not self.from_studio_get():
                self.send_json({"error": "この操作は Atelier R の画面からだけ受け付けます。"}, status=403)
                return
            query = urllib.parse.parse_qs(parsed.query)
            try:
                self.send_json(civitai_search((query.get("q") or [""])[0]))
            except RuntimeError as error:
                self.send_json({"error": str(error)}, status=502)
                return
            return
        if parsed.path == "/api/creator/civitai-download":
            if not self.from_studio_get():
                self.send_json({"error": "この操作は Atelier R の画面からだけ受け付けます。"}, status=403)
                return
            query = urllib.parse.parse_qs(parsed.query)
            job = civitai_download_status((query.get("id") or [""])[0])
            if job is None:
                self.send_json({"error": "ダウンロードジョブが見つかりませんでした。"}, status=404)
                return
            self.send_json(job)
            return
        self.send_static(parsed.path)

    def request_host(self) -> str:
        return (self.headers.get("Host") or "").split(",")[0].strip().lower()

    def request_origin(self) -> str:
        return (self.headers.get("Origin") or "").strip().rstrip("/").lower()

    def from_local_screen(self) -> bool:
        host = f"{STUDIO_HOST}:{STUDIO_PORT}"
        return self.request_host() == host and self.request_origin() == f"http://{host}"

    def from_studio_screen(self) -> bool:
        """別のサイトからの操作は拒む。Origin を付けないスマホブラウザも、この画面なら受け付ける。"""
        host = self.request_host()
        if host not in studio_hosts():
            return False
        origin = self.request_origin()
        return origin in {"", "null", f"http://{host}"}

    def from_studio_get(self) -> bool:
        """GET は Origin が付かないブラウザがある。別のサイトからの Origin は拒む。"""
        host = self.request_host()
        if host not in studio_hosts():
            return False
        origin = self.request_origin()
        return origin in {"", f"http://{host}"}

    def read_json_object(self, *, local_only: bool = False) -> dict | None:
        if local_only:
            allowed = self.from_local_screen()
            denied = "保存フォルダを開くのは、このPCの画面からだけです。"
        else:
            allowed = self.from_studio_screen()
            denied = "この操作は Atelier R の画面からだけ受け付けます。"
        if not allowed:
            self.send_json({"error": denied}, status=403)
            return None
        return self.read_body_object()

    def read_agent_json(self) -> dict | None:
        if not self.agent_authorized():
            self.reject_agent()
            return None
        return self.read_body_object()

    def read_body_object(self) -> dict | None:
        content_type = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if content_type != "application/json":
            self.send_json({"error": "送信形式が正しくありません。"}, status=415)
            return None
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            self.send_json({"error": "送信内容を読めませんでした。"}, status=400)
            return None
        if length < 0 or length > 100_000:
            self.send_json({"error": "送信データが大きすぎます。"}, status=400)
            return None
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            self.send_json({"error": "送信内容を読めませんでした。"}, status=400)
            return None
        if not isinstance(body, dict):
            self.send_json({"error": "送信内容を読めませんでした。"}, status=400)
            return None
        return body

    def read_model_card(self) -> dict | None:
        if not self.from_studio_screen():
            self.send_json({"error": "この操作は Atelier R の画面からだけ受け付けます。"}, status=403)
            return None
        content_type = self.headers.get("Content-Type") or ""
        if "multipart/form-data" not in content_type.lower():
            self.send_json({"error": "送信形式が正しくありません。"}, status=415)
            return None
        boundary = ""
        for piece in content_type.split(";"):
            piece = piece.strip()
            if piece.lower().startswith("boundary="):
                boundary = piece.split("=", 1)[1].strip().strip('"')
        if not boundary:
            self.send_json({"error": "送信形式が正しくありません。"}, status=400)
            return None
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            self.send_json({"error": "送信内容を読めませんでした。"}, status=400)
            return None
        if length <= 0 or length > 6_000_000:
            self.send_json({"error": "画像が大きすぎます。5MBまでです。"}, status=400)
            return None
        return parse_multipart(self.rfile.read(length), boundary)

    def do_POST(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        if path == "/api/random-prompt":
            body = self.read_json_object()
            if body is None:
                return
            current = body.get("prompt") or ""
            hints = body.get("hints") or []
            loras = body.get("loras") or []
            if not isinstance(current, str) or not isinstance(hints, list) or not isinstance(loras, list):
                self.send_json({"error": "文章を読めませんでした。"}, status=400)
                return
            self.send_json(build_random_prompt(current[:4000], hints, loras))
            return
        if path == "/api/extra-words":
            body = self.read_json_object()
            if body is None:
                return
            try:
                words = save_extra_word(str(body.get("word") or ""), remove=bool(body.get("remove")))
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
                return
            except OSError:
                self.send_json({"error": "言葉を保存できませんでした。"}, status=500)
                return
            self.send_json({"extra_words": words})
            return
        if path == "/api/model-card":
            fields = self.read_model_card()
            if fields is None:
                return
            image = fields.get("image")
            image_bytes = image.get("data") if isinstance(image, dict) else None
            if image_bytes == b"":
                image_bytes = None
            try:
                saved = save_model_card(
                    str(fields.get("kind") or ""),
                    str(fields.get("id") or ""),
                    str(fields.get("url") or ""),
                    image_bytes,
                )
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
                return
            except RuntimeError:
                self.send_json({"error": "モデル一覧を確認できませんでした。"}, status=502)
                return
            self.send_json(saved)
            return
        if path == "/api/creator/work-frame":
            body = self.read_json_object()
            if body is None:
                return
            try:
                saved = set_work_frame(str(body.get("filename") or ""), str(body.get("frame") or ""))
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
                return
            except OSError:
                self.send_json({"error": "フレームを保存できませんでした。"}, status=500)
                return
            self.send_json(saved)
            return
        if path == "/api/creator/civitai-download":
            body = self.read_json_object()
            if body is None:
                return
            try:
                started = start_civitai_download(str(body.get("model_id") or ""), str(body.get("version_id") or ""))
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
                return
            self.send_json(started)
            return
        if path == "/api/lora-negative":
            body = self.read_json_object()
            if body is None:
                return
            try:
                saved = set_lora_negative(str(body.get("id") or ""), str(body.get("negative") or ""))
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
                return
            except OSError:
                self.send_json({"error": "避けたい内容を保存できませんでした。"}, status=500)
                return
            self.send_json(saved)
            return
        if path == "/api/train/dataset":
            body = self.read_json_object()
            if body is None:
                return
            try:
                dataset_id = str(body.get("id") or "")
                if dataset_id:
                    saved = train_api.update_dataset(dataset_id, str(body.get("name") or ""), str(body.get("goal") or ""), str(body.get("trigger") or ""))
                else:
                    saved = train_api.create_dataset(str(body.get("name") or ""), str(body.get("goal") or ""), str(body.get("trigger") or ""))
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
                return
            self.send_json(saved)
            return
        if path == "/api/train/image":
            fields = self.read_train_image()
            if fields is None:
                return
            image = fields.get("image")
            data = image.get("data") if isinstance(image, dict) else None
            try:
                saved = train_api.add_image(str(fields.get("dataset") or ""), data or b"")
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
                return
            self.send_json(saved)
            return
        if path == "/api/train/caption":
            body = self.read_json_object()
            if body is None:
                return
            try:
                train_api.write_caption(str(body.get("dataset") or ""), str(body.get("name") or ""), str(body.get("text") or ""))
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
                return
            self.send_json({"ok": True})
            return
        if path == "/api/train/delete-image":
            body = self.read_json_object()
            if body is None:
                return
            try:
                train_api.delete_image(str(body.get("dataset") or ""), str(body.get("name") or ""))
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
                return
            self.send_json({"ok": True})
            return
        if path == "/api/train/autotag":
            body = self.read_json_object()
            if body is None:
                return
            try:
                saved = train_api.autotag(
                    str(body.get("dataset") or ""),
                    trigger=str(body.get("trigger") or ""),
                    goal=str(body.get("goal") or ""),
                    drop_face=bool(body.get("drop_face")),
                    overwrite=bool(body.get("overwrite")),
                )
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
                return
            except Exception as error:
                print(f"自動タグ付けに失敗しました: {error}", flush=True)
                self.send_json({"error": "自動の説明を付けられませんでした。通信を確認してもう一度押してください。"}, status=500)
                return
            self.send_json(saved)
            return
        if path == "/api/train/tags":
            body = self.read_json_object()
            if body is None:
                return
            try:
                saved = train_api.edit_tags(
                    str(body.get("dataset") or ""),
                    name=str(body.get("name") or ""),
                    action=str(body.get("action") or ""),
                    tag=str(body.get("tag") or ""),
                )
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
                return
            self.send_json(saved)
            return
        if path == "/api/train/trigger":
            body = self.read_json_object()
            if body is None:
                return
            try:
                saved = change_lora_triggers(
                    str(body.get("id") or ""),
                    str(body.get("word") or body.get("trigger") or ""),
                    remove=bool(body.get("remove")),
                )
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
                return
            self.send_json(saved)
            return
        if path == "/api/train/name":
            body = self.read_json_object()
            if body is None:
                return
            try:
                saved = set_lora_name(str(body.get("id") or ""), str(body.get("name") or ""))
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
                return
            self.send_json(saved)
            return
        if path == "/api/train/delete-lora":
            body = self.read_json_object()
            if body is None:
                return
            try:
                saved = delete_atelier_lora(str(body.get("id") or ""))
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
                return
            self.send_json(saved)
            return
        if path == "/api/train/start":
            body = self.read_json_object()
            if body is None:
                return
            try:
                self.begin_training(body)
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
            return
        if path == "/api/train/keep":
            body = self.read_json_object()
            if body is None:
                return
            try:
                saved = train_api.take_candidates(str(body.get("dataset") or ""), body.get("files"))
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
                return
            names = []
            for item in saved:
                name = str(item["name"])
                image = item.get("image")
                names.append(name)
                if not image:
                    continue
                for _ in range(5):
                    try:
                        save_model_card("loras", name, "", image)
                        break
                    except ValueError:
                        time.sleep(1)
                    except Exception as error:
                        print(f"保存した LoRA のサムネイルを付けられませんでした: {error}", flush=True)
                        break
            self.send_json({"ok": True, "saved": names})
            return
        if path == "/api/train/stop":
            if self.read_json_object() is None:
                return
            self.send_json(train_api.stop_training())
            return
        if path == "/api/jobs/cancel":
            body = self.read_json_object()
            if body is None:
                return
            try:
                self.send_json(cancel_prompt(str(body.get("prompt_id") or "")))
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
            return
        if path == "/api/images/finish":
            body = self.read_json_object()
            if body is None:
                return
            try:
                self.send_json(finish_output_image(body))
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
            return
        if path == "/api/images/delete":
            body = self.read_json_object()
            if body is None:
                return
            try:
                self.send_json(delete_output_images(body.get("images")))
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
            return
        if path == "/api/open-folder":
            if self.read_json_object(local_only=True) is None:
                return
            OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
            os.startfile(OUTPUT_DIR)
            self.send_json({"ok": True, "path": str(OUTPUT_DIR)})
            return
        if path == "/api/video/upload":
            form = self.read_train_image()
            if form is None:
                return
            file = form.get("image")
            if not isinstance(file, dict) or not file.get("data"):
                self.send_json({"error": "画像が届きませんでした。"}, status=400)
                return
            ext = Path(str(file.get("filename") or "")).suffix.lower()
            if ext not in {".png", ".jpg", ".jpeg", ".webp"}:
                ext = ".png"
            name = "vstart_" + secrets.token_hex(6) + ext
            input_dir = COMFY_DIR / "input"
            input_dir.mkdir(parents=True, exist_ok=True)
            (input_dir / name).write_bytes(file["data"])
            self.send_json({"name": name})
            return
        if path == "/api/video/generate":
            body = self.read_json_object()
            if body is not None:
                self.begin_video_generation(body)
            return
        if path == "/api/agent/generate":
            body = self.read_agent_json()
            if body is not None:
                self.begin_generation(body, for_muse=True)
            return
        if path != "/api/generate":
            self.send_error(404)
            return
        body = self.read_json_object()
        if body is None:
            return
        self.begin_generation(body, for_muse=False)

    def begin_generation(self, body: dict, *, for_muse: bool) -> None:
        token = None
        if not for_muse:
            try:
                token = reserve_studio_job()
            except ValueError as error:
                self.send_json({"error": str(error)}, status=400)
                return
        try:
            prefix = "muse/studio" if for_muse else "studio"
            extras: dict = {}
            graph, seed, size = build_graph(body, prefix, extras, fill_negative=for_muse, for_muse=for_muse)
            result = comfy_json("POST", "/prompt", {"prompt": graph, "client_id": CLIENT_ID})
        except ValueError as error:
            if token:
                cancel_studio_job(token)
            print(f"生成を始められませんでした: {error}", flush=True)
            self.send_json({"error": str(error)}, status=400)
            return
        except RuntimeError as error:
            if token:
                cancel_studio_job(token)
            self.send_json({"error": "生成を開始できませんでした。" + str(error)[:300]}, status=502)
            return
        prompt_id = result.get("prompt_id")
        if not prompt_id or result.get("node_errors"):
            if token:
                cancel_studio_job(token)
            self.send_json({"error": "ワークフローを開始できませんでした。"}, status=502)
            return
        remember_job(prompt_id, seed, "muse" if for_muse else "studio", token)
        spec = extras.pop("_spec", None)
        face_refine = body.get("face_refine")
        if isinstance(face_refine, str):
            face_refine = face_refine.strip().lower() in {"true", "1", "yes"}
        color_grade = body.get("color_grade")
        if isinstance(color_grade, str):
            color_grade = color_grade.strip().lower()
        if color_grade != "v4":
            color_grade = None
        want_refine = bool(face_refine) and spec is not None
        if for_muse and (want_refine or color_grade) and str(body.get("mode") or "create") == "create":
            with _refine_lock:
                _refine_jobs[prompt_id] = {
                    "spec": spec,
                    "state": "waiting",
                    "images": [],
                    "refine": want_refine,
                    "grade": color_grade,
                }
        payload = {"prompt_id": prompt_id, "seed": seed, "width": size[0], "height": size[1], **extras}
        if for_muse:
            payload["status_url"] = f"/api/agent/jobs/{prompt_id}"
        self.send_json(payload)

    def begin_video_generation(self, body: dict) -> None:
        try:
            token = reserve_studio_job()
        except ValueError as error:
            self.send_json({"error": str(error)}, status=400)
            return
        try:
            start_comfy_if_needed()
            for _ in range(60):
                if comfy_is_up():
                    break
                time.sleep(2)
            graph, seed, size = build_video_graph(body, "studio")
            result = comfy_json("POST", "/prompt", {"prompt": graph, "client_id": CLIENT_ID})
        except ValueError as error:
            cancel_studio_job(token)
            self.send_json({"error": str(error)}, status=400)
            return
        except RuntimeError as error:
            cancel_studio_job(token)
            self.send_json({"error": "動画生成を開始できませんでした。" + str(error)[:300]}, status=502)
            return
        prompt_id = result.get("prompt_id")
        if not prompt_id or result.get("node_errors"):
            cancel_studio_job(token)
            self.send_json({"error": "ワークフローを開始できませんでした。"}, status=502)
            return
        remember_job(prompt_id, seed, "studio", token)
        self.send_json({"prompt_id": prompt_id, "seed": seed, "width": size[0], "height": size[1]})

    def read_train_image(self) -> dict | None:
        if not self.from_studio_screen():
            self.send_json({"error": "この操作は Atelier R の画面からだけ受け付けます。"}, status=403)
            return None
        content_type = self.headers.get("Content-Type") or ""
        if "multipart/form-data" not in content_type.lower():
            self.send_json({"error": "送信形式が正しくありません。"}, status=415)
            return None
        boundary = ""
        for piece in content_type.split(";"):
            piece = piece.strip()
            if piece.lower().startswith("boundary="):
                boundary = piece.split("=", 1)[1].strip().strip('"')
        if not boundary:
            self.send_json({"error": "送信形式が正しくありません。"}, status=400)
            return None
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            self.send_json({"error": "送信内容を読めませんでした。"}, status=400)
            return None
        if length <= 0 or length > 12_000_000:
            self.send_json({"error": "画像が大きすぎます。1枚12MBまでです。"}, status=400)
            return None
        return parse_multipart(self.rfile.read(length), boundary)

    def begin_training(self, body: dict) -> None:
        try:
            queue = comfy_json("GET", "/queue")
        except RuntimeError as error:
            raise ValueError("画像エンジンに接続できませんでした。") from error
        if not isinstance(queue, dict):
            raise ValueError("画像エンジンの様子を確認できませんでした。")
        if queue.get("queue_running") or queue.get("queue_pending"):
            raise ValueError("生成が終わるまで待ってから、学習を始めてください。")
        checkpoint_name = str(body.get("checkpoint") or "")
        checkpoint = model_file("checkpoints", checkpoint_name)
        if checkpoint is None or model_base("checkpoints", checkpoint_name) != "sdxl":
            raise ValueError("SDXL の基礎モデルを選んでください。")
        try:
            comfy_json("POST", "/free", {"unload_models": True, "free_memory": True})
        except RuntimeError:
            pass
        spec = dict(body)
        spec["checkpoint"] = str(checkpoint)
        self.send_json(train_api.start_training(spec))

    def view_params(self, query: dict) -> str | None:
        """ComfyUI /view への転送パラメータを検証して組み立てる。不正なら None。

        filename は名前だけ、subfolder は「..」や絶対パスを含まない相対パスだけ、
        type は ComfyUI の決まった区分だけを通す（output_image_path と同じ水準）。
        """
        filename = (query.get("filename") or [""])[0]
        if not filename or Path(filename).name != filename or filename.startswith("."):
            return None
        subfolder = (query.get("subfolder") or [""])[0].replace("\\", "/").strip("/")
        parts = [part for part in subfolder.split("/") if part] if subfolder else []
        if any(part in {".", ".."} for part in parts):
            return None
        view_type = (query.get("type") or ["output"])[0]
        if view_type not in {"output", "temp", "input"}:
            return None
        return urllib.parse.urlencode(
            {"filename": filename, "subfolder": "/".join(parts), "type": view_type}
        )

    def send_video(self, query: dict) -> None:
        params = self.view_params(query)
        if params is None:
            self.send_error(400)
            return
        try:
            with urllib.request.urlopen(f"{COMFY_URL}/view?{params}", timeout=30) as response:
                data = response.read()
                content_type = response.headers.get("Content-Type", "video/mp4")
        except (OSError, urllib.error.URLError):
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def send_json(self, payload: dict, status: int = 200) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def send_image(self, query: dict) -> None:
        params = self.view_params(query)
        if params is None:
            self.send_error(400)
            return
        try:
            with urllib.request.urlopen(f"{COMFY_URL}/view?{params}", timeout=30) as response:
                data = response.read()
                content_type = response.headers.get("Content-Type", "image/png")
        except (OSError, urllib.error.URLError):
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def send_static(self, path: str) -> None:
        relative = "index.html" if path in {"", "/", "/lora"} else path.lstrip("/")
        file_path = (STATIC_DIR / relative).resolve()
        if STATIC_DIR.resolve() not in file_path.parents and file_path != STATIC_DIR.resolve():
            self.send_error(404)
            return
        if not file_path.is_file():
            self.send_error(404)
            return
        data = file_path.read_bytes()
        content_type = mimetypes.guess_type(file_path.name)[0] or "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)


def note_progress(message: dict) -> None:
    kind = message.get("type")
    data = message.get("data") or {}
    prompt_id = data.get("prompt_id")
    if not prompt_id:
        return
    with _jobs_lock:
        if kind == "progress":
            _progress_state[prompt_id] = {"value": data.get("value") or 0, "max": data.get("max") or 0}
            _stage[prompt_id] = "画像を描いています"
        elif kind == "executing":
            node = str(data.get("node") or "")
            if node in {"1", "2"} or (node.isdigit() and 20 <= int(node) <= 29):
                _stage[prompt_id] = "モデルを読み込んでいます"
            elif node == "11":
                _stage[prompt_id] = "元の絵を読み込んでいます"
            elif node in {"12", "13", "14"}:
                _stage[prompt_id] = "元の絵を取り込んでいます"
            elif node == "15":
                _stage[prompt_id] = "周りに余白を足しています"
            elif node in {"16", "17", "18", "19", "21", "22", "23"}:
                _stage[prompt_id] = "元の絵の位置を合わせています"
            elif node == "7":
                _stage[prompt_id] = "画像を描いています"
            elif node == "10":
                _stage[prompt_id] = "指定サイズまで拡大しています"
            elif node in {"8", "9"}:
                _stage[prompt_id] = "画像を保存しています"
            elif node:
                _stage[prompt_id] = "準備しています"


def take_bytes(sock: socket.socket, buf: bytes, size: int) -> bytes | None:
    while len(buf) < size:
        chunk = sock.recv(65536)
        if not chunk:
            return None
        buf += chunk
    return buf


def read_ws_frame(sock: socket.socket, buf: bytes) -> tuple[tuple[int, bytes] | None, bytes]:
    buf = take_bytes(sock, buf, 2)
    if buf is None:
        return None, b""
    first, second = buf[0], buf[1]
    buf = buf[2:]
    opcode = first & 0x0F
    length = second & 0x7F
    if length == 126:
        buf = take_bytes(sock, buf, 2)
        if buf is None:
            return None, b""
        length = struct.unpack("!H", buf[:2])[0]
        buf = buf[2:]
    elif length == 127:
        buf = take_bytes(sock, buf, 8)
        if buf is None:
            return None, b""
        length = struct.unpack("!Q", buf[:8])[0]
        buf = buf[8:]
    if length > 16_000_000:
        return None, b""
    buf = take_bytes(sock, buf, length)
    if buf is None:
        return None, b""
    return (opcode, buf[:length]), buf[length:]


def send_ws_frame(sock: socket.socket, opcode: int, payload: bytes) -> None:
    mask = os.urandom(4)
    header = bytes([0x80 | opcode])
    size = len(payload)
    if size < 126:
        header += bytes([0x80 | size])
    elif size < 65536:
        header += bytes([0x80 | 126]) + struct.pack("!H", size)
    else:
        header += bytes([0x80 | 127]) + struct.pack("!Q", size)
    masked = bytes(byte ^ mask[index % 4] for index, byte in enumerate(payload))
    sock.sendall(header + mask + masked)


def listen_for_progress() -> None:
    while True:
        try:
            if not comfy_is_up():
                time.sleep(1)
                continue
            sock = socket.create_connection(("127.0.0.1", 8188), timeout=10)
            key = base64.b64encode(os.urandom(16)).decode()
            request = (
                f"GET /ws?clientId={CLIENT_ID} HTTP/1.1\r\n"
                "Host: 127.0.0.1:8188\r\n"
                "Upgrade: websocket\r\n"
                "Connection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {key}\r\n"
                "Sec-WebSocket-Version: 13\r\n\r\n"
            )
            sock.sendall(request.encode())
            handshake = b""
            while b"\r\n\r\n" not in handshake:
                chunk = sock.recv(4096)
                if not chunk:
                    raise OSError("websocket handshake failed")
                handshake += chunk
            if b" 101 " not in handshake.split(b"\r\n", 1)[0]:
                raise OSError("websocket upgrade failed")
            buf = handshake.split(b"\r\n\r\n", 1)[1]
            sock.settimeout(None)
            while True:
                frame, buf = read_ws_frame(sock, buf)
                if frame is None:
                    break
                opcode, payload = frame
                if opcode == 0x8:
                    break
                if opcode == 0x9:
                    send_ws_frame(sock, 0xA, payload)
                    continue
                if opcode != 0x1:
                    continue
                note_progress(json.loads(payload.decode("utf-8")))
        except (OSError, json.JSONDecodeError, TimeoutError):
            time.sleep(1)


def studio_url() -> str:
    return f"http://{STUDIO_HOST}:{STUDIO_PORT}"


def open_studio_page() -> None:
    url = studio_url()
    if sys.platform == "win32":
        opened = subprocess.run(["cmd", "/c", "start", "", url], check=False)
        if opened.returncode == 0:
            print(f"ブラウザで開きました: {url}", flush=True)
            return
        print("ブラウザを自動で開けませんでした。", flush=True)
    if not webbrowser.open(url):
        print(f"自分でこのアドレスを開いてください: {url}", flush=True)


def notify_already_open() -> None:
    message = f"{APP_NAME} はすでに開いています。\nブラウザで開きました。\n{studio_url()}"
    print(message, flush=True)
    if sys.platform != "win32" or os.environ.get("STUDIO_SKIP_DIALOG") == "1":
        return
    ctypes.windll.user32.MessageBoxW(None, message, APP_NAME, 0x00050040)


def bind_studio_servers() -> list[ThreadingHTTPServer]:
    ThreadingHTTPServer.allow_reuse_address = True
    servers = [ThreadingHTTPServer((STUDIO_HOST, STUDIO_PORT), StudioHandler)]
    if not TAILSCALE_IPV4:
        print("Tailscale のアドレスが見つかりません。このPCの中からだけ開けます。", flush=True)
        return servers
    try:
        servers.append(ThreadingHTTPServer((TAILSCALE_IPV4, STUDIO_PORT), StudioHandler))
    except OSError as error:
        print(f"スマホ向けの待ち受けを開けませんでした: {error}", flush=True)
    return servers


def main() -> None:
    ensure_agent_token()
    refresh_tailscale_names()
    peers = ", ".join(sorted(agent_peer_ips()))
    if peers:
        print(f"合言葉なしで通す端末: {peers}", flush=True)
    else:
        print("tag:agent の端末は見つかりません。Muse には合言葉が必要です。", flush=True)
    if port_is_open(STUDIO_PORT):
        if os.environ.get("STUDIO_SKIP_DIALOG") != "1":
            open_studio_page()
            notify_already_open()
        raise SystemExit(2)
    start_comfy_if_needed()
    threading.Thread(target=listen_for_progress, daemon=True).start()
    atexit.register(stop_comfy_if_we_started)
    servers = bind_studio_servers()
    print(f"{APP_NAME}: {studio_url()}", flush=True)
    if TAILSCALE_IPV4:
        print(f"スマホから: http://{TAILSCALE_IPV4}:{STUDIO_PORT}", flush=True)
    if TAILSCALE_DNS:
        print(f"スマホから（名前）: http://{TAILSCALE_DNS}:{STUDIO_PORT}", flush=True)
    print("終了するときは、この画面で Ctrl+C を押してください。", flush=True)
    workers = []
    for server in servers:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        workers.append(worker)
    open_studio_page()
    try:
        while any(worker.is_alive() for worker in workers):
            for worker in workers:
                worker.join(0.5)
    except KeyboardInterrupt:
        print("\n終了します。", flush=True)
    finally:
        for server in servers:
            server.shutdown()
            server.server_close()
        stop_comfy_if_we_started()


if __name__ == "__main__":
    os.chdir(ROOT)
    main()
