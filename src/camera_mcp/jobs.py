from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from uuid import uuid4

from .models import JobInfo


@dataclass
class JobRecord:
    job_id: str
    type: str
    status: str = "pending"
    message: str = ""
    result: dict | None = None
    created_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))

    def info(self) -> JobInfo:
        return JobInfo(
            job_id=self.job_id,
            type=self.type,
            status=self.status,  # type: ignore[arg-type]
            message=self.message,
            result=self.result,
        )


class JobRegistry:
    """长任务登记表；升级、抓包、诊断分析后续都挂到这里。"""

    def __init__(self) -> None:
        self._jobs: dict[str, JobRecord] = {}

    def create(self, job_type: str, message: str = "") -> JobInfo:
        job = JobRecord(job_id=uuid4().hex, type=job_type, message=message)
        self._jobs[job.job_id] = job
        return job.info()

    def list_jobs(self) -> list[JobInfo]:
        return [job.info() for job in self._jobs.values()]
