"""Image attachments: validation, storage, and LLM data URLs."""

from __future__ import annotations

import base64
import binascii
import hashlib
import re
from pathlib import Path

from . import config

MAX_IMAGE_BYTES = 10 * 1024 * 1024
MAX_ATTACHMENTS = 4
SUPPORTED_MIME = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/gif": ".gif",
    "image/webp": ".webp",
}
IMAGE_EXTS = (".png", ".jpg", ".gif", ".webp")
IDENT_RE = re.compile(r"^[a-f0-9]{24}$")


def sniff_image(data):
    if not isinstance(data, (bytes, bytearray)) or not data:
        return None
    raw = bytes(data)
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png", ".png"
    if raw.startswith(b"\xff\xd8\xff"):
        return "image/jpeg", ".jpg"
    if raw[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif", ".gif"
    if len(raw) >= 12 and raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return "image/webp", ".webp"
    return None


def clean_name(value):
    name = Path(str(value or "image")).name.strip() or "image"
    name = re.sub(r"[^A-Za-z0-9._ -]", "_", name)[:120].strip()
    return (name or "image")


def ensure_dir():
    path = config.media_dir()
    path.mkdir(parents=True, exist_ok=True)
    return path


def save_bytes(data, name=""):
    if not isinstance(data, (bytes, bytearray)):
        raise ValueError("image data must be bytes")
    raw = bytes(data)
    if not raw:
        raise ValueError("image is empty")
    if len(raw) > MAX_IMAGE_BYTES:
        raise ValueError(f"image is too large (max {MAX_IMAGE_BYTES // (1024 * 1024)} MB)")
    kind = sniff_image(raw)
    if not kind:
        raise ValueError("only PNG, JPEG, GIF, or WebP images are supported")
    mime, ext = kind
    ident = hashlib.sha256(raw).hexdigest()[:24]
    directory = ensure_dir()
    path = directory / f"{ident}{ext}"
    if not path.exists():
        tmp = directory / f".{ident}.{hashlib.sha1(str(path).encode()).hexdigest()[:8]}.tmp"
        tmp.write_bytes(raw)
        tmp.replace(path)
    return {
        "id": ident,
        "kind": "image",
        "mime": mime,
        "ext": ext.lstrip("."),
        "size": len(raw),
        "name": clean_name(name),
        "file": path.name,
    }


def decode_data_url(value):
    if not isinstance(value, str):
        raise ValueError("image must be a data URL")
    match = re.match(r"^data:([A-Za-z0-9.+-]+/[A-Za-z0-9.+-]+);base64,(.*)$", value.strip(), re.S)
    if not match:
        raise ValueError("image must be a base64 data URL")
    mime = match.group(1).lower()
    if mime not in SUPPORTED_MIME:
        raise ValueError("only PNG, JPEG, GIF, or WebP images are supported")
    payload = re.sub(r"\s+", "", match.group(2))
    if not payload:
        raise ValueError("image is empty")
    if len(payload) > int(MAX_IMAGE_BYTES * 4 / 3) + 128:
        raise ValueError("image is too large")
    try:
        return base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("image data is not valid base64") from exc


def save_data_url(value, name=""):
    return save_bytes(decode_data_url(value), name)


def save_input_images(raw):
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValueError("images must be a list")
    if len(raw) > MAX_ATTACHMENTS:
        raise ValueError(f"at most {MAX_ATTACHMENTS} images per message")
    attachments = []
    total = 0
    for index, item in enumerate(raw):
        if item is None:
            continue
        if isinstance(item, str):
            data_url, name = item, f"image-{index + 1}"
        elif isinstance(item, dict):
            data_url = item.get("data_url") or item.get("url") or ""
            if not data_url and item.get("data"):
                mime = str(item.get("mime") or item.get("mime_type") or "image/png")
                data_url = f"data:{mime};base64,{item.get('data')}"
            name = str(item.get("name") or f"image-{index + 1}")
        else:
            raise ValueError("bad image attachment")
        saved = save_data_url(data_url, name)
        total += saved["size"]
        if total > 20 * 1024 * 1024:
            raise ValueError("images are too large together (max 20 MB total)")
        attachments.append(saved)
    return attachments


def path_for_meta(meta):
    if not isinstance(meta, dict):
        return None
    ident = str(meta.get("id") or "")
    filename = Path(str(meta.get("file") or "")).name
    if not IDENT_RE.match(ident) or not filename.startswith(ident + "."):
        return None
    if not filename.endswith(IMAGE_EXTS):
        return None
    path = ensure_dir() / filename
    if not path.is_file():
        return None
    return path


def read_bytes(meta):
    path = path_for_meta(meta)
    if not path:
        return b""
    try:
        if path.stat().st_size > MAX_IMAGE_BYTES:
            return b""
        return path.read_bytes()
    except OSError:
        return b""


def data_url(meta):
    raw = read_bytes(meta)
    if not raw:
        return ""
    kind = sniff_image(raw)
    if not kind:
        return ""
    return f"data:{kind[0]};base64,{base64.b64encode(raw).decode('ascii')}"


def reference(meta):
    if not isinstance(meta, dict):
        return ""
    ident = str(meta.get("id") or "")
    return f"dispatch-media:{ident}" if IDENT_RE.match(ident) else ""


def data_url_by_id(ident):
    ident = str(ident or "")
    if not IDENT_RE.match(ident):
        return ""
    directory = ensure_dir()
    for ext in IMAGE_EXTS:
        path = directory / f"{ident}{ext}"
        if not path.is_file():
            continue
        try:
            raw = path.read_bytes()
        except OSError:
            continue
        kind = sniff_image(raw)
        if kind:
            return f"data:{kind[0]};base64,{base64.b64encode(raw).decode('ascii')}"
    return ""


def image_for_id(ident):
    ident = str(ident or "")
    if not IDENT_RE.match(ident):
        return "", b""
    directory = ensure_dir()
    for ext in IMAGE_EXTS:
        path = directory / f"{ident}{ext}"
        if not path.is_file():
            continue
        try:
            raw = path.read_bytes()
        except OSError:
            return "", b""
        kind = sniff_image(raw)
        if kind:
            return kind[0], raw
    return "", b""


def meta_for_id(ident):
    ident = str(ident or "")
    if not IDENT_RE.match(ident):
        return None
    directory = ensure_dir()
    for ext in IMAGE_EXTS:
        path = directory / f"{ident}{ext}"
        if not path.is_file():
            continue
        try:
            raw = path.read_bytes()
        except OSError:
            continue
        kind = sniff_image(raw)
        if not kind:
            continue
        mime, actual_ext = kind
        return {
            "id": ident,
            "kind": "image",
            "mime": mime,
            "ext": actual_ext.lstrip("."),
            "size": len(raw),
            "name": path.name,
            "file": path.name,
        }
    return None
