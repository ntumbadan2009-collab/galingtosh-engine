"""Content-addressed, account/project-bound preflight narration artifacts."""
from __future__ import annotations

import hmac
import re
import uuid
from pathlib import Path

from app.core.checkpoints import SceneCheckpoints, fingerprint, sha256_file


def voice_scope(db, user_id: str, project_id: str) -> SceneCheckpoints:
    return SceneCheckpoints(db, user_id, project_id, str(uuid.NAMESPACE_OID))


def _receipt(scope: SceneCheckpoints, source: Path, scene_id: str, spec: dict, provider: str) -> str:
    payload = fingerprint({
        "context": "galingtosh/locked-narration/v1",
        "scope": scope.base,
        "scene": scene_id,
        "text": str(spec["text"]).strip(),
        "language": str(spec.get("language") or "fr"),
        "voice": spec.get("voice") or "default",
        "rate": spec.get("ratePercent", 0),
        "pitch": spec.get("pitchHz", 0),
        "provider": provider,
        "bytes": sha256_file(source),
    })
    return hmac.digest(scope.db.key.encode(), payload.encode(), "sha256").hex()


async def save_locked_voice(scope: SceneCheckpoints, source: Path, scene_id: str, spec: dict, provider: str) -> str | None:
    receipt = _receipt(scope, source, scene_id, spec, provider)
    return receipt if await scope.save_voice(receipt, source, provider) else None


async def restore_locked_voice(scope: SceneCheckpoints, target: Path, receipt: str, scene_id: str, spec: dict) -> str | None:
    if not isinstance(receipt, str) or not re.fullmatch("[0-9a-f]{64}", receipt):
        return None
    provider = await scope.restore_voice(receipt, target)
    if provider and provider == spec.get("ttsProvider") and hmac.compare_digest(
        receipt, _receipt(scope, target, scene_id, spec, provider)
    ):
        return provider
    target.unlink(missing_ok=True)
    return None
