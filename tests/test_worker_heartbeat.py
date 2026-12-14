import asyncio
import logging

import pytest

from app.config import Settings
from app.core.task_manager import TaskManager


class HeartbeatDB:
    def __init__(self):
        self.manager = None
        self.heartbeat = asyncio.Event()
        self.patches = []

    async def get_render_job(self, job_id):
        return {"status": "running", "worker_id": self.manager.worker_id}

    async def patch_render_job(self, job_id, fields, worker_id=None):
        self.patches.append(fields)
        if "progress" not in fields:
            self.heartbeat.set()


@pytest.mark.asyncio
async def test_worker_refreshes_lease_during_long_job(monkeypatch):
    db = HeartbeatDB()
    manager = TaskManager(Settings(max_render_seconds=30), db)
    db.manager = manager
    release = asyncio.Event()

    async def long_job(_):
        await release.wait()

    original_wait = asyncio.wait

    async def short_wait(tasks, timeout=None):
        return await original_wait(tasks, timeout=0.01 if timeout is not None else None)

    monkeypatch.setattr(manager, "_process_job", long_job)
    monkeypatch.setattr(asyncio, "wait", short_wait)

    worker = asyncio.create_task(manager.process_job({"id": "job-1"}))
    try:
        async with asyncio.timeout(1):
            await db.heartbeat.wait()
    finally:
        release.set()
    async with asyncio.timeout(1):
        await worker

    assert any("updated_at" in fields for fields in db.patches)


@pytest.mark.asyncio
async def test_worker_failure_log_names_processing_stage(tmp_path, caplog):
    class FailingDB:
        async def get_render_job(self, job_id):
            return {
                "status": "running",
                "worker_id": manager.worker_id,
                "project_id": "project-1",
                "user_id": "user-1",
                "film_version": 1,
            }

        async def read_film(self, project_id, version):
            raise RuntimeError("simulated database failure")

        async def patch_render_job(self, job_id, fields, worker_id=None):
            return None

    manager = TaskManager(Settings(temp_dir=str(tmp_path)), FailingDB())

    with caplog.at_level(logging.ERROR, logger="galingtosh.worker"):
        await manager._process_job({"id": "job-1"})

    assert "Échec de la tâche de rendu job-1 pendant l'étape lecture du Film JSON." in caplog.text
