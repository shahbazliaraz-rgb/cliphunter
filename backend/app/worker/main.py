"""Worker entry point: init DB, recover interrupted jobs, then run an RQ worker.

    python -m app.worker.main
"""
from __future__ import annotations

import logging
import os
import socket

from rq import Worker
from rq.job import Job as RQJob
from sqlalchemy import select

from ..db import init_db, session_scope
from ..models import Export, Job, Project
from .queue import QUEUE_ORDER, rq_conn, submit

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("cliphunter.worker")


def recover() -> int:
    """Re-submit jobs that were queued/running when a worker or Redis died.

    A job is considered live if RQ still has it queued/scheduled/deferred, or a live worker is
    executing it. Everything else in state queued/running is resubmitted; finished stages are
    cached on disk, so a resumed process job continues where it left off."""
    conn = rq_conn()
    lock = conn.lock("cliphunter:recovery", timeout=120)
    if not lock.acquire(blocking=False):
        return 0
    try:
        busy = {w.get_current_job_id() for w in Worker.all(connection=conn)} - {None}
        count = 0
        with session_scope() as s:
            for job in s.scalars(select(Job).where(Job.status.in_(["queued", "running"]))):
                try:
                    status = RQJob.fetch(job.id, connection=conn).get_status(refresh=True)
                except Exception:
                    status = None
                if job.id in busy or status in ("queued", "scheduled", "deferred"):
                    continue
                log.warning("recovering %s job %s (rq status: %s)", job.kind, job.id, status)
                job.status = "queued"
                s.flush()
                s.expunge(job)
                try:
                    RQJob.fetch(job.id, connection=conn).delete()
                except Exception:
                    pass
                submit(job)
                count += 1
            # projects/exports stuck mid-way without a live job
            for p in s.scalars(select(Project).where(Project.status == "processing")):
                active = s.scalars(select(Job).where(Job.project_id == p.id, Job.kind == "process",
                                                     Job.status.in_(["queued", "running"]))).first()
                if not active:
                    p.status, p.error = "failed", "interrupted — click Reprocess to resume"
            for e in s.scalars(select(Export).where(Export.status.in_(["queued", "running"]))):
                if e.job_id and s.get(Job, e.job_id) and s.get(Job, e.job_id).status in ("queued", "running"):
                    continue
                e.status, e.error = "failed", "interrupted — click Retry"
        return count
    finally:
        lock.release()


def main() -> None:
    init_db()
    n = recover()
    if n:
        log.info("recovered %d interrupted job(s)", n)
    from ..media.ffmpeg import detect_encoder

    log.info("video encoder: %s", detect_encoder())
    worker = Worker(QUEUE_ORDER, connection=rq_conn(), name=f"cliphunter-{socket.gethostname()}-{os.getpid()}")
    worker.work(with_scheduler=True)


if __name__ == "__main__":
    main()
