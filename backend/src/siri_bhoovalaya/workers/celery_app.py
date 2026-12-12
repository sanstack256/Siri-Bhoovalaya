"""Celery + Redis background processing and caching configuration."""

import json
import time
from celery import Celery
import redis

from siri_bhoovalaya.config import get_settings

settings = get_settings()

celery_app = Celery(
    "siri_bhoovalaya",
    broker=settings.redis_broker_url,
    backend=settings.redis_result_url,
    include=["siri_bhoovalaya.workers.tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_track_started=True,
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    task_time_limit=settings.task_time_limit_seconds,
    task_soft_time_limit=settings.task_soft_time_limit_seconds,
    broker_connection_retry_on_startup=True,
    task_default_queue="default",
)

_redis_cache_client: redis.Redis | None = None


def get_redis_cache() -> redis.Redis:
    global _redis_cache_client
    if _redis_cache_client is None:
        cfg = get_settings()
        _redis_cache_client = redis.Redis.from_url(
            cfg.redis_cache_url,
            decode_responses=True,
            socket_timeout=5.0,
            socket_connect_timeout=5.0,
        )
    return _redis_cache_client


def cache_get_json(key: str) -> dict | list | None:
    try:
        raw = get_redis_cache().get(key)
        if raw is None:
            return None
        return json.loads(raw)
    except Exception:  # noqa: BLE001
        return None


def cache_set_json(key: str, value: dict | list, ttl_seconds: int = 86400) -> None:
    try:
        get_redis_cache().setex(key, ttl_seconds, json.dumps(value))
    except Exception:  # noqa: BLE001
        pass


def check_redis_health() -> tuple[bool, float, dict | None, str | None]:
    start = time.perf_counter()
    try:
        client = get_redis_cache()
        pong = client.ping()
        if not pong:
            return False, (time.perf_counter() - start) * 1000.0, None, "Redis PING returned false"
        info = client.info("server")
        return (
            True,
            (time.perf_counter() - start) * 1000.0,
            {"redis_version": info.get("redis_version")},
            None,
        )
    except Exception as exc:  # noqa: BLE001
        return False, (time.perf_counter() - start) * 1000.0, None, str(exc)
