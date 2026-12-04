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
# V5（2026-12-04 持ち主決定の新標準）: 金帯カーブのブレンド t=0.52 で再計算したアンカー。
# 方式（色相帯・フェザー・他色相倍率）は V4 と同一。髪の彩度は約130が目安。
COLOR_GRADE_V5_ANCHORS = ((0, 0), (60, 51), (120, 98), (170, 136), (205, 169), (230, 198), (252, 225), (255, 229))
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


def write_json_atomic(path: Path, payload: object) -> None:
    """JSON を temp ファイル経由で書き換える（途中で落ちても元のファイルを壊さない）。"""
    temporary = path.with_name(path.name + ".saving")
    temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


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
