from __future__ import annotations

import logging

from arq import create_pool
from arq.connections import RedisSettings

from app.artifacts import ArtifactStore
from app.config import get_settings
from app.db import get_session_factory
from app.services.runs import RunExecutor

logger = logging.getLogger(__name__)


async def enqueue_run(run_id: str) -> str | None:
    settings = get_settings()
    if settings.run_jobs_inline:
        executor = RunExecutor(get_session_factory(), ArtifactStore(settings.artifacts_root))
        await executor.execute_run(run_id)
        logger.info("Executed run inline run_id=%s", run_id)
        return "inline"

    redis = await create_pool(RedisSettings.from_dsn(settings.redis_url))
    try:
        job = await redis.enqueue_job("execute_run_job", run_id)
        job_id = job.job_id if job else None
        logger.info("Enqueued run run_id=%s job_id=%s", run_id, job_id)
        return job_id
    finally:
        await redis.aclose()
