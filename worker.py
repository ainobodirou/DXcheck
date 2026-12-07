from task_queue import TaskQueue
from jobstore import JobStore
from graph_builder import GraphBuilder
from models import SBOMReviewJob
from diff_service import DiffService
from ILLmclient import ILLM_client
import asyncio
from prompt import build_review_prompt
from config import SYSTEM_PROMPT
import logging 

logger = logging.getLogger(__name__)


class Worker:
    def __init__(
        self,
        queue: TaskQueue,
        job_store: JobStore,
        llm_client: ILLM_client,
        diff: DiffService,
        graph: GraphBuilder
    ):
        self._queue = queue
        self._store = job_store
        self._llm_client= llm_client
        self._diff = diff
        self._graph = graph

    ## retrieve a job from the store, build a graph, calculate diff, call LLM service for summary, wait for output, open a PR

    async def run(self):
        while True:
            job = await self._queue.dequeue()
            try:
                await self.process_job(job)
            except asyncio.CancelledError:
                self._store.fail(job.job_id, "Job processing cancelled")
                raise
            except Exception:
                logger.exception("Job %s failed", job.job_id)

                self._store.fail(
                job.job_id,
                "Job processing failed"
            )
            finally:
                self._queue.task_done()

    async def process_job(self,job: SBOMReviewJob):
        self._store.mark_processing(job.job_id, error)

        head = self._graph.build(job.head_sbom)
        base = self._graph.build(job.base_sbom)
        diff = self._diff.get_diff(base, head)

        message = build_review_prompt(diff)
        response = await self._llm_client.generate(message, SYSTEM_PROMPT)

        ## V2: vulnerability lookup

        self._store.complete(job.job_id, response.content)



        


        






