"""RQ queues + DB-backed job records.

Queues (a worker listens to all, in priority order): ``ai`` (quick content/thumbnail jobs),
``export`` (clip renders), ``process`` (long stream analysis).
"""
from __future__ import annotations

from functools import lru_cache
from typing import Any

import redis
from rq import Queue, Retry
from rq.job import Dependency

from ..config import get_settings
from ..db import session_scope
from ..events import publish
from ..models import Job

QUEUE_ORDER = ["ai", "export", "process"]
TASKS = {
    "process": ("process", "app.worker.tasks.run_process"),
    "export": ("export", "app.worker.tasks.run_export"),
    "batch": ("export", "app.worker.tasks.run_batch_zip"),
    "content": ("ai", "app.worker.tasks.run_content"),
    "thumbnails": ("ai", "app.worker.tasks.run_thumbnails"),
}


@lru_cache
def rq_conn() -> redis.Redis:
    return redis.Redis.from_url(get_settings().redis_url)


def queue(name: str) -> Queue:
    return Queue(name, connection=rq_conn())


def submit(job: Job, depends_on: list[str] | None = None) -> None:
    """(Re)submit an existing Job row to RQ under the same id."""
    qname, func = TASKS[job.kind]
    kwargs: dict[str, Any] = dict(job_id=job.id, job_timeout=get_settings().job_timeout_s, result_ttl=86400, failure_ttl=7 * 86400,
                                  retry=Retry(max=3, interval=[10, 30, 90]), description=f"{job.kind}:{job.project_id or ''}")
    if depends_on:
        kwargs["depends_on"] = Dependency(jobs=depends_on, allow_failure=True)
    queue(qname).enqueue(func, job.id, **kwargs)


def enqueue(kind: str, *, project_id: str | None = None, clip_id: str | None = None, payload: dict | None = None,
            depends_on: list[str] | None = None) -> Job:
    with session_scope() as s:
        job = Job(kind=kind, project_id=project_id, clip_id=clip_id, payload=payload or {}, status="queued")
        s.add(job)
        s.flush()
        job.rq_id = job.id
    submit(job, depends_on)
    publish("job.queued", job_id=job.id, kind=kind, project_id=project_id, clip_id=clip_id)
    return job


def cancel(job_id: str) -> None:
    from rq.command import send_stop_job_command
    from rq.job import Job as RQJob

    try:
        rj = RQJob.fetch(job_id, connection=rq_conn())
        if rj.get_status() == "started":
            send_stop_job_command(rq_conn(), job_id)
        else:
            rj.cancel()
    except Exception:
        pass
