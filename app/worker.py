from __future__ import annotations

import logging
from typing import ClassVar

from arq.connections import RedisSettings

from app.artifacts import ArtifactStore
from app.config import get_settings
from app.db import get_session_factory
from app.services.runs import RunExecutor

settings = get_settings()
logger = logging.getLogger(__name__)


async def execute_run_job(ctx: dict[str, object], run_id: str) -> None:
    logger.info("Worker received run job run_id=%s", run_id)
    executor = RunExecutor(get_session_factory(), ArtifactStore(settings.artifacts_root))
    await executor.execute_run(run_id)


class WorkerSettings:
    functions: ClassVar[list[object]] = [execute_run_job]
    redis_settings = RedisSettings.from_dsn(settings.redis_url)
