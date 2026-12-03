import asyncio
from contextlib import asynccontextmanager, suppress
from types import SimpleNamespace
from unittest.mock import Mock, AsyncMock, call, sentinel

import httpx
import pytest

import worker as worker_module

from worker import Worker
from models import SBOMReviewJob, LLMResponse
from task_queue import TaskQueue
from jobstore import JobStore
from graph_builder import GraphBuilder
from diff_service import DiffService
from ILLmclient import ILLM_client


TEST_TIMEOUT = 2.0
REVIEW = "Dependency review completed."
GENERATED_PROMPT = "Review the dependency changes."

## Fixtures: worker & dependancies 
@pytest.fixture
def dependencies(monkeypatch):

    native_queue = asyncio.Queue()

    queue = Mock(spec=TaskQueue)

    queue.dequeue = AsyncMock(
        side_effect=native_queue.get
    )

    queue.task_done = Mock(
        side_effect=native_queue.task_done
    )

    store = Mock(spec=JobStore)

    graph = Mock(spec=GraphBuilder)
    graph.build.return_value = sentinel.graph

    diff = Mock(spec=DiffService)
    diff.get_diff.return_value = sentinel.diff

    llm = Mock(spec=ILLM_client)

    llm.generate = AsyncMock(
        return_value=LLMResponse(
            content=REVIEW,
            model="dependency-review"
        )
    )

    prompt_builder = Mock(
        return_value=GENERATED_PROMPT
    )

    monkeypatch.setattr(
        worker_module,
        "build_review_prompt",
        prompt_builder
    )

    worker = Worker(
        queue=queue,
        job_store=store,
        llm_client=llm,
        diff=diff,
        graph=graph
    )

    return SimpleNamespace(
        worker=worker,
        queue=queue,
        native_queue=native_queue,
        store=store,
        graph=graph,
        diff=diff,
        llm=llm,
        prompt_builder=prompt_builder
    )


## Additional helpers:

def make_job():
    return SBOMReviewJob(
        repository_id="123456",
        base_sbom={"components": []},
        head_sbom={"components": []}
    )
@asynccontextmanager
async def running_worker(worker):

    task = asyncio.create_task(worker.run())

    try:
        yield task
    finally:
        task.cancel()

        with suppress(asyncio.CancelledError):
            await task

async def wait_for_completion(dependencies):

    await asyncio.wait_for(
        dependencies.native_queue.join(),
        timeout=TEST_TIMEOUT
    )

## assert processing
@pytest.mark.asyncio
async def test_successful_job_processing(dependencies):

    d = dependencies
    job = make_job()

    await d.native_queue.put(job)

    async with running_worker(d.worker):

        await wait_for_completion(d)

        d.store.mark_processing.assert_called_once_with(
            job.job_id
        )

        d.store.complete.assert_called_once_with(
            job.job_id,
            REVIEW
        )

        d.store.fail.assert_not_called()
        d.queue.task_done.assert_called_once()
## assert job state transition order
@pytest.mark.asyncio
async def test_job_state_transition_order(dependencies):

    d = dependencies
    job = make_job()

    await d.native_queue.put(job)

    async with running_worker(d.worker):

        await wait_for_completion(d)

        assert d.store.method_calls == [
            call.mark_processing(job.job_id),
            call.complete(job.job_id, REVIEW)
        ]

## assert orcehstration between services

@pytest.mark.asyncio
async def test_graph_construction_and_diff(dependencies):

    d = dependencies

    job = SBOMReviewJob(
        repository_id="123456",
        base_sbom={"components": ["base"]},
        head_sbom={"components": ["head"]}
    )

    d.graph.build.side_effect = [
        sentinel.head_graph,
        sentinel.base_graph
    ]

    await d.native_queue.put(job)

    async with running_worker(d.worker):

        await wait_for_completion(d)

        assert d.graph.build.call_args_list == [
            call(job.head_sbom),
            call(job.base_sbom)
        ]

        d.diff.get_diff.assert_called_once_with(
            sentinel.base_graph,
            sentinel.head_graph
        )

## assert promp constructioon and LLM invocation 
@pytest.mark.asyncio
async def test_llm_invocation(dependencies):

    d = dependencies
    job = make_job()

    await d.native_queue.put(job)

    async with running_worker(d.worker):

        await wait_for_completion(d)

        d.prompt_builder.assert_called_once_with(
            sentinel.diff
        )

        d.llm.generate.assert_awaited_once_with(
            GENERATED_PROMPT,
            worker_module.SYSTEM_PROMPT
        )
## assert state transition at inference time 

@pytest.mark.asyncio
async def test_state_at_inference(dependencies):
    d = dependencies
    job = make_job()

    async def generate(prompt, system_prompt):
        d.store.mark_processing.assert_called_once_with(
            job.job_id
        )
        d.store.complete.assert_not_called()
        d.store.fail.assert_not_called()
        return LLMResponse(
            content=REVIEW,
            model="dependency-review"
        )
    d.llm.generate.side_effect = generate
    await d.native_queue.put(job)
    async with running_worker(d.worker):

        await wait_for_completion(d)

        d.store.complete.assert_called_once_with(
            job.job_id,
            REVIEW
        )

## processing failures
@pytest.mark.asyncio
@pytest.mark.parametrize(
    "stage, error",
    [
        ("graph", ValueError("Invalid SBOM")),
        ("diff", ValueError("Invalid graph")),
        ("prompt", ValueError("Prompt construction failed")),
        ("llm", httpx.ReadTimeout("Inference timed out")),
        ("llm", httpx.ConnectError("Gateway unavailable")),
        ("llm", ValueError("Malformed LLM response"))
    ],
    ids=[
        "invalid-sbom",
        "invalid-graph",
        "prompt-failure",
        "llm-timeout",
        "llm-connection-failure",
        "malformed-llm-response"
    ]
)
async def test_processing_failure(
    dependencies,
    stage,
    error
):

    d = dependencies
    job = make_job()

    failing_methods = {
        "graph": d.graph.build,
        "diff": d.diff.get_diff,
        "prompt": d.prompt_builder,
        "llm": d.llm.generate
    }

    failing_methods[stage].side_effect = error

    await d.native_queue.put(job)

    async with running_worker(d.worker) as task:

        await wait_for_completion(d)

        d.store.mark_processing.assert_called_once_with(
            job.job_id
        )

        d.store.fail.assert_called_once_with(
            job.job_id,
            "Job processing failed"
        )

        d.store.complete.assert_not_called()

        d.queue.task_done.assert_called_once()

        assert not task.done()

## processing halt after earlier failure

@pytest.mark.asyncio
async def test_graph_failure_stops_pipeline(dependencies):

    d = dependencies
    job = make_job()

    d.graph.build.side_effect = ValueError(
        "Invalid SBOM"
    )

    await d.native_queue.put(job)

    async with running_worker(d.worker):

        await wait_for_completion(d)

        d.diff.get_diff.assert_not_called()
        d.prompt_builder.assert_not_called()
        d.llm.generate.assert_not_awaited()

        d.store.fail.assert_called_once_with(
            job.job_id,
            "Job processing failed"
        )

## consecutive jobs & failure isolation

@pytest.mark.asyncio
async def test_multiple_jobs(dependencies):

    d = dependencies

    first_job = make_job()
    second_job = make_job()

    await d.native_queue.put(first_job)
    await d.native_queue.put(second_job)

    async with running_worker(d.worker):

        await wait_for_completion(d)

        assert d.store.complete.call_args_list == [
            call(first_job.job_id, REVIEW),
            call(second_job.job_id, REVIEW)
        ]

        assert d.llm.generate.await_count == 2

        assert d.queue.task_done.call_count == 2

        d.store.fail.assert_not_called()

## successful job after failing job 

@pytest.mark.asyncio
async def test_failed_job_does_not_stop_worker(
    dependencies
):

    d = dependencies

    first_job = make_job()
    second_job = make_job()

    d.llm.generate.side_effect = [
        httpx.ReadTimeout("Inference timed out"),
        LLMResponse(
            content=REVIEW,
            model="dependency-review"
        )
    ]

    await d.native_queue.put(first_job)
    await d.native_queue.put(second_job)

    async with running_worker(d.worker) as task:

        await wait_for_completion(d)

        d.store.fail.assert_called_once_with(
            first_job.job_id,
            "Job processing failed"
        )

        d.store.complete.assert_called_once_with(
            second_job.job_id,
            REVIEW
        )

        assert d.llm.generate.await_count == 2

        assert d.queue.task_done.call_count == 2

        assert not task.done()

## cancellation and shutdown
@pytest.mark.asyncio
async def test_cancellation_during_processing(
    dependencies
):

    d = dependencies
    job = make_job()

    inference_started = asyncio.Event()
    inference_blocked = asyncio.Event()

    async def blocked_inference(prompt, system_prompt):

        inference_started.set()

        await inference_blocked.wait()

    d.llm.generate.side_effect = blocked_inference

    await d.native_queue.put(job)

    async with running_worker(d.worker) as task:

        await asyncio.wait_for(
            inference_started.wait(),
            timeout=TEST_TIMEOUT
        )

        task.cancel()

        with pytest.raises(asyncio.CancelledError):

            await asyncio.wait_for(
                task,
                timeout=TEST_TIMEOUT
            )

        d.store.fail.assert_called_once_with(
            job.job_id,
            "Job processing cancelled"
        )

        d.store.complete.assert_not_called()

        d.queue.task_done.assert_called_once()

        assert task.cancelled()
## cancellation when awaiting job

@pytest.mark.asyncio
async def test_cancellation_while_idle(dependencies):

    d = dependencies

    dequeue_started = asyncio.Event()

    async def blocked_dequeue():

        dequeue_started.set()

        return await d.native_queue.get()

    d.queue.dequeue.side_effect = blocked_dequeue

    async with running_worker(d.worker) as task:

        await asyncio.wait_for(
            dequeue_started.wait(),
            timeout=TEST_TIMEOUT
        )

        task.cancel()

        with pytest.raises(asyncio.CancelledError):

            await asyncio.wait_for(
                task,
                timeout=TEST_TIMEOUT
            )

        d.store.mark_processing.assert_not_called()
        d.store.complete.assert_not_called()
        d.store.fail.assert_not_called()

        d.queue.task_done.assert_not_called()

        assert task.cancelled()

## que acknowledgement and accounting

@pytest.mark.asyncio
async def test_queue_accounting(dependencies):

    d = dependencies

    jobs = [make_job() for _ in range(3)]

    d.llm.generate.side_effect = [
        LLMResponse(
            content=REVIEW,
            model="dependency-review"
        ),
        httpx.ReadTimeout("Inference timed out"),
        LLMResponse(
            content=REVIEW,
            model="dependency-review"
        )
    ]

    for job in jobs:
        await d.native_queue.put(job)

    async with running_worker(d.worker):

        await wait_for_completion(d)

        assert d.queue.task_done.call_count == 3

        assert d.store.complete.call_count == 2
        assert d.store.fail.call_count == 1

        assert d.native_queue.empty()