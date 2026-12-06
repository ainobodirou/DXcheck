from config import Q_PUT_TIMEOUT,Q_SIZE, LITELLM_API_KEY, LITELLM_BASE_URL, LITELLM_MODEL
from models import SBOMReviewJob, SBOMReviewRequest, JobRecord
from llmclient import LLMclient
from jobstore import JobStore
from task_queue import TaskQueue
from worker import Worker
from diff_service import DiffService
from graph_builder import GraphBuilder
from fastapi import FastAPI, Request, Depends, HTTPException
from auth import authenticate
from httpx import AsyncClient
import asyncio
from uuid import UUID
from contextlib import asynccontextmanager


@asynccontextmanager
async def lifespan(app: FastAPI):
    task_queue = TaskQueue(Q_SIZE, Q_PUT_TIMEOUT)
    job_store = JobStore()

    async with AsyncClient(
        base_url = LITELLM_BASE_URL,
        headers = {
            "Authorization": f"Bearer {LITELLM_API_KEY}"
        },
        timeout = 60,
        follow_redirects= True,
        verify = False,
        trust_env=False
        ) as http_client:
        diff_service = DiffService()
        llm_client = LLMclient(http_client, LITELLM_MODEL)
        graph = GraphBuilder()
        worker = Worker(
            task_queue,
            job_store,
            llm_client,
            diff_service,
            graph
        )
        app.state.task_queue = task_queue
        app.state.job_store = job_store

        worker_task = asyncio.create_task(worker.run())
        try:
            yield
        finally:
            worker_task.cancel()
            try:
                await worker_task
            except asyncio.CancelledError:
                pass
            finally:
                await http_client.aclose()


app = FastAPI(lifespan=lifespan,
              docs_url=None,
              redoc_url=None,
              openapi_url=None,
              max_body_size = 10 * 1024 * 1024)



@app.post("/reviews", status_code=202)
async def submit_review(
    request: SBOMReviewRequest,
    claims: dict = Depends(authenticate)
    ):
    job = SBOMReviewJob(
        repository_id = claims["repository_id"],
        base_sbom=request.base_sbom,
        head_sbom=request.head_sbom
    )

    app.state.job_store.register(job)

    try:
        await app.state.task_queue.submit(job)
    except TimeoutError:
        app.state.job_store.remove(job.job_id)
        raise HTTPException(503,"Job queue is full")
    except asyncio.CancelledError:
        app.state.job_store.remove(job.job_id)
        raise
    return{
        "job_id": job.job_id,
        "status": "queued"
    }

@app.get("/reviews/{job_id}", status_code=200, response_model = JobRecord)
async def get_review(job_id: UUID,
                    request: Request,
                    caller: dict = Depends(authenticate)):

    store: JobStore = request.app.state.job_store
    job = store.get(job_id)

    if job is None or job.repository_id != caller["repository_id"]:
        raise HTTPException(
            status_code=404,
            detail="Job not found"
        )
    return job



    

