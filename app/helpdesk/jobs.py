"""Estado das tarefas de relatório, na memória do processo: some quando a aplicação reinicia."""
import asyncio
import uuid
from collections.abc import Coroutine

from .ports import ReportJobs
from .schemas import PeriodInput, ReportJob


class MemoryJobs(ReportJobs):
    def __init__(self):
        self._jobs: dict[str, ReportJob] = {}
        self._running: set[asyncio.Task] = set()

    def create(self, period: PeriodInput) -> ReportJob:
        job = ReportJob(id=uuid.uuid4().hex, period=period)
        self._jobs[job.id] = job
        return job

    def get(self, job_id: str) -> ReportJob | None:
        return self._jobs.get(job_id)

    def spawn(self, work: Coroutine) -> None:
        # O event loop guarda só referência fraca: sem o conjunto, a tarefa poderia ser coletada.
        task = asyncio.create_task(work)
        self._running.add(task)
        task.add_done_callback(self._running.discard)
