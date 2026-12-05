"""Bounded contact sheet for the trusted production worker; never visual evidence."""
from __future__ import annotations
import asyncio
import base64
import io
import tempfile
from pathlib import Path
from urllib.parse import urlsplit
from PIL import Image, ImageDraw, ImageOps
from app.media.resolver import download_public_media
from app.media.secure_web import clean_image, identify, download_extended
from app.media.ffmpeg import run_ffmpeg

_PREVIEW_HOSTS = {
    "pixabay": ("pixabay.com",),
    "pexels": ("pexels.com",),
    "wikimedia": ("wikimedia.org",),
    "openverse": ("creativecommons.org", "wikimedia.org", "staticflickr.com", "wikimediausercontent.org"),
    "artic": ("artic.edu",),
    "smithsonian": ("si.edu",),
    "archive": ("archive.org",),
    "polyhaven_preview": ("polyhaven.com",),
}

async def _thumbnail(item: dict) -> Image.Image | None:
    source = item["source"]
    preview = item.get("preview")
    with tempfile.TemporaryDirectory(prefix="galingtosh-thumbnail-") as tmp:
        original = Path(tmp) / "source"
        clean = Path(tmp) / "thumb.jpg"
        try:
            if not preview and item["kind"] == "image" and source in _PREVIEW_HOSTS:
                preview = item.get("download_url")
            if not preview and source == "archive" and item["kind"] == "video":
                parsed = urlsplit(item.get("url") or "")
                if parsed.hostname == "archive.org" and parsed.path.startswith("/details/"):
                    preview = "https://archive.org/services/img/" + parsed.path.split("/")[2]
            if preview and source in _PREVIEW_HOSTS:
                _, mime = await download_public_media(preview, original, 5 * 1024 * 1024,
                                                      allowed_hosts=_PREVIEW_HOSTS[source])
                identify(original, "image", mime)
            elif source == "web":
                kind = item["kind"]
                await download_extended({"kind": kind,"provenance": item}, original)
                if kind == "video":
                    extracted = Path(tmp) / "first.jpg"
                    await run_ffmpeg(["-f","mov","-i",str(original),"-an","-frames:v","1","-vf",
                                      "scale=320:320:force_original_aspect_ratio=decrease",str(extracted)],timeout=3)
                    original = extracted
            else:
                return None
            await asyncio.to_thread(clean_image, original, clean, 320)
            with Image.open(clean) as im:
                return im.copy()
        except (ValueError, OSError, KeyError, TypeError):
            return None

async def make_shortlist_sheet(items: list[dict]) -> dict:
    semaphore = asyncio.Semaphore(5)
    async def bounded(item):
        async with semaphore:
            try:
                return await asyncio.wait_for(_thumbnail(item), timeout=8)
            except Exception:
                return None
    images = await asyncio.gather(*(bounded(x) for x in items))
    available = [(item["label"], im) for item, im in zip(items, images) if im is not None]
    if not available:
        return {"labels": [], "jpegBase64": None}
    cols = min(3, len(available))
    sheet = Image.new("RGB", (cols*284, ((len(available)+cols-1)//cols)*192), "#151e2c")
    draw = ImageDraw.Draw(sheet)
    for i, (label, im) in enumerate(available):
        x, y = (i % cols)*284, (i // cols)*192
        tile = ImageOps.contain(im, (272,157))
        sheet.paste(tile, (x+(284-tile.width)//2, y+(157-tile.height)//2))
        draw.text((x+12,y+165), label, fill="white", stroke_width=1)
    out = io.BytesIO()
    sheet.save(out, "JPEG", quality=80, optimize=True)
    return {"labels": [label for label,_ in available], "jpegBase64": base64.b64encode(out.getvalue()).decode()}
