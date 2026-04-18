from __future__ import annotations

from typing import Any

from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.config import Settings


async def build_readiness_report(
    *,
    session_factory: async_sessionmaker,
    settings: Settings,
) -> tuple[dict[str, Any], bool]:
    components: dict[str, dict[str, str]] = {}
    ready = True

    try:
        async with session_factory() as session:
            await session.execute(text("SELECT 1"))
        components["database"] = {"status": "ok"}
    except Exception as exc:
        ready = False
        components["database"] = {"status": "error", "detail": str(exc)}

    try:
        settings.artifacts_root.mkdir(parents=True, exist_ok=True)
        components["artifacts"] = {"status": "ok", "path": str(settings.artifacts_root)}
    except Exception as exc:
        ready = False
        components["artifacts"] = {"status": "error", "detail": str(exc)}

    if settings.run_jobs_inline:
        components["redis"] = {
            "status": "skipped",
            "detail": "RUN_JOBS_INLINE=true",
        }
    else:
        client = Redis.from_url(settings.redis_url)
        try:
            await client.ping()
            components["redis"] = {"status": "ok"}
        except Exception as exc:
            ready = False
            components["redis"] = {"status": "error", "detail": str(exc)}
        finally:
            await client.aclose()

    return (
        {
            "status": "ok" if ready else "error",
            "mode": settings.runtime_mode,
            "components": components,
        },
        ready,
    )
