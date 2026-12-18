from __future__ import annotations

import shutil
import subprocess
from copy import deepcopy

import httpx
import pytest
from fastapi import FastAPI

from app.api import narration
from app.core.voice_lock import voice_scope
from app.media import tts
from app.media.ffmpeg import probe_media

USER = "7bed3fcc-3d63-4fa2-8e31-24c8d8564d11"
PROJECT = "3a388def-1b36-4cb3-a90c-cabfb38a44c2"
OTHER = "c2e45712-924b-48f4-aedc-5b6d0c3174c8"


class Storage:
    key = "fixture-only"

    def __init__(self):
        self.objects = {}

    async def authenticated_user_id(self, token):
        return USER if token == "fixture" else None

    async def owns_project(self, user, project):
        return (user, project) == (USER, PROJECT)

    async def upload_file(self, bucket, path, source, media_type):
        self.objects[bucket, path] = source.read_bytes()

    async def upload_storage_bytes(self, bucket, path, content, media_type):
        self.objects[bucket, path] = content

    async def download_storage_bytes(self, bucket, path, max_bytes=65536):
        return self.objects[bucket, path]

    async def download_storage_file(self, bucket, path, target, max_bytes):
        target.write_bytes(self.objects[bucket, path])


@pytest.mark.asyncio
async def test_preflight_exact_voice_used_on_render_and_cannot_be_reassigned(monkeypatch, tmp_path):
    original = tmp_path / "voice.mp3"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                    "sine=frequency=480:duration=1.5", str(original)], check=True)
    real_duration = float((await probe_media(str(original)))["format"]["duration"])
    calls = []

    async def synthesize(text, language, voice, target, *other):
        calls.append(text)
        shutil.copyfile(original, target)
        return real_duration, "piper"

    monkeypatch.setattr(narration, "_rate", {})
    monkeypatch.setattr(narration, "synthesize_text_with_provider", synthesize)
    monkeypatch.setattr(tts, "synthesize_text_with_provider", synthesize)
    app = FastAPI()
    app.include_router(narration.router)
    store = Storage()
    app.state.supabase = store
    spec = {"sceneId": "one", "text": "Le ciel change de couleur.", "language": "fr"}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        owned = {"projectId": PROJECT, "segments": [spec]}
        assert (await client.post("/narration/measure", json=owned)).status_code == 401
        headers = {"Authorization": "Bearer fixture"}
        assert (await client.post("/narration/measure", headers=headers,
                                 json={**owned, "projectId": OTHER})).status_code == 404
        good = await client.post("/narration/measure", headers=headers, json=owned)
        assert good.status_code == 200
        measured = good.json()["segments"][0]
        assert measured["durationSec"] == round(real_duration, 3)
        assert "voiceReceipt" in measured

    film = {"scenes": [{"id": "one", "narration": {**spec, **measured}}]}
    root = tmp_path / "render"
    root.mkdir()
    scoped = voice_scope(store, USER, PROJECT)
    files, durations, warnings = await tts.synthesize_scene_narrations(film, root, locked_voices=scoped)
    assert durations == {"one": real_duration}
    assert files["__scene_narration_one"].read_bytes() == original.read_bytes()
    assert not warnings
    changed = deepcopy(film)
    changed["scenes"][0]["narration"]["text"] = "Un autre texte"
    assert (await tts.synthesize_scene_narrations(changed, root, locked_voices=scoped))[2]
    assert (await tts.synthesize_scene_narrations(film, root, locked_voices=voice_scope(store, USER, OTHER)))[2]
    for storage_key in list(store.objects):
        if storage_key[1].endswith("voice.bin"):
            store.objects[storage_key] = b"not the approved audio"
    assert (await tts.synthesize_scene_narrations(film, root, locked_voices=scoped))[2]
    assert calls == [spec["text"]]
