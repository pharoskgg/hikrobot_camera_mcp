from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from threading import RLock
from uuid import uuid4

from .models import JobInfo


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


@dataclass
class JobRecord:
    job_id: str
    type: str
    status: str = "pending"
    progress: int = 0
    message: str = ""
    result: dict | None = None
    created_at: str = field(default_factory=_now)
    started_at: str | None = None
    finished_at: str | None = None

    def info(self) -> JobInfo:
        return JobInfo(
            job_id=self.job_id,
            type=self.type,
            status=self.status,  # type: ignore[arg-type]
            progress=self.progress,
            message=self.message,
            result=self.result,
            created_at=self.created_at,
            started_at=self.started_at,
            finished_at=self.finished_at,
        )


class JobRegistry:
    """长任务登记表；升级、抓包、诊断分析后续都挂到这里。"""

    def __init__(self) -> None:
        self._jobs: dict[str, JobRecord] = {}
        self._lock = RLock()

    def create(self, job_type: str, message: str = "") -> JobInfo:
        with self._lock:
            job = JobRecord(job_id=uuid4().hex, type=job_type, message=message)
            self._jobs[job.job_id] = job
            return job.info()

    def get(self, job_id: str) -> JobInfo:
        with self._lock:
            return self._require_job(job_id).info()

    def list_jobs(self) -> list[JobInfo]:
        with self._lock:
            return [job.info() for job in self._jobs.values()]

    def start(self, job_id: str, message: str = "") -> JobInfo:
        with self._lock:
            job = self._require_job(job_id)
            job.status = "running"
            job.started_at = _now()
            if message:
                job.message = message
            return job.info()

    def update_progress(self, job_id: str, progress: int, message: str = "") -> JobInfo:
        with self._lock:
            job = self._require_job(job_id)
            if job.status not in {"pending", "running"}:
                return job.info()
            job.progress = max(0, min(100, int(progress)))
            if message:
                job.message = message
            return job.info()

    def succeed(self, job_id: str, result: dict | None = None, message: str = "") -> JobInfo:
        with self._lock:
            job = self._require_job(job_id)
            job.status = "succeeded"
            job.progress = 100
            job.result = result
            job.finished_at = _now()
            if message:
                job.message = message
            return job.info()

    def fail(self, job_id: str, message: str, result: dict | None = None) -> JobInfo:
        with self._lock:
            job = self._require_job(job_id)
            job.status = "failed"
            job.message = message
            job.result = result
            job.finished_at = _now()
            return job.info()

    def _require_job(self, job_id: str) -> JobRecord:
        try:
            return self._jobs[job_id]
        except KeyError as exc:
            raise ValueError(f"任务不存在：{job_id}") from exc
