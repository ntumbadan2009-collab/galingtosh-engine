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


@pytest.mark.asyncio
async def test_prepared_montage_does_not_patch_a_gap_or_insert_a_quote(tmp_path):
    from app.core.editorial_repair import repair_unavailable_media
    from app.core.renderer import FilmRenderer, RenderError

    base = {"info": {"title": "Test"},
            "format": {"aspect": "16:9", "fps": 24}, "render": {"resolution": "720p"},
            "scenes": [{"id": "s1", "order": 1, "durationSec": 2,
                        "shots": [{"id": "p1", "order": 1, "inSec": 0, "outSec": 1}]}]}
    base["info"]["preparedMontage"] = True
    with pytest.raises(RenderError, match="ne couvre pas"):
        await FilmRenderer().render(base, {}, tmp_path / "reject.mp4")
    shot = base["scenes"][0]["shots"][0]
    shot.update(outSec=2, visualMode="programmatic", visualText="La lumière traverse l’air.")
    with pytest.raises(RenderError, match="cartes de texte"):
        await FilmRenderer().render(base, {}, tmp_path / "reject.mp4")
    base["info"].update(editorialLevel=3, visualPolicy="strict")
    shot.update(mediaRef="missing")
    assert await repair_unavailable_media(base, {}) == []
    assert shot["mediaRef"] == "missing"


@pytest.mark.asyncio
async def test_prepared_excerpt_cannot_silently_restart_or_loop(tmp_path):
    from app.media.ffmpeg import FFmpegError, run_ffmpeg
    from app.media.video import normalize_video

    source = tmp_path / "clip.mp4"
    await run_ffmpeg(["-f", "lavfi", "-i", "testsrc2=s=320x180:r=24:d=1",
                      "-c:v", "libx264", "-pix_fmt", "yuv420p", str(source)])
    for start, duration in [(1.0, .4), (.5, 1.0)]:
        with pytest.raises(FFmpegError, match="images source approuvées"):
            await normalize_video(source, tmp_path / "reject.mp4", 320, 180, 24,
                                  start, duration, strict=True)
    assert await normalize_video(source, tmp_path / "approved.mp4", 320, 180, 24, .1, .6, strict=True) is None


def test_prepared_voice_leaves_media_intervals_unchanged():
    from app.core.narration import align_scene_narrations

    shot = {"inSec": 0, "outSec": 5, "sourceInSec": 8}
    film = {"info": {"preparedMontage": True},
            "scenes": [{"id": "one", "order": 1, "durationSec": 5,
                        "shots": [shot], "narration": {"text": "Phrase mesurée"}}]}
    before = deepcopy(film)
    tracks, warnings = align_scene_narrations(film, {"one": 4.75})
    assert not warnings and film == before
    assert tracks[0]["events"] == [{"startSec": 0, "durationSec": 4.75}]
    with pytest.raises(ValueError, match="dépasse"):
        align_scene_narrations(film, {"one": 5.2})
    assert film == before
