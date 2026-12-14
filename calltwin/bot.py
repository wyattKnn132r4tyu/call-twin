"""One call: ears -> brain -> your voice, plus the recorder. Used for phone calls and for local mic tests."""

from __future__ import annotations

import asyncio
import datetime as dt
import time

from loguru import logger

from pipecat.frames.frames import EndWorkerFrame, TTSSpeakFrame
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams, PipelineWorker, ProcessorUnusablePolicy
from pipecat.processors.aggregators.llm_context import LLMContext
from pipecat.audio.vad.silero import SileroVADAnalyzer
from pipecat.processors.aggregators.llm_response_universal import (
    LLMContextAggregatorPair,
    LLMUserAggregatorParams,
)
from pipecat.processors.audio.audio_buffer_processor import AudioBufferProcessor
from pipecat.services.anthropic.llm import AnthropicLLMService
from pipecat.services.llm_service import FunctionCallParams
from pipecat.workers.runner import WorkerRunner

from .aftercall import CallResult, transcript_from_context
from .config import Config
from .ears import make_stt
from .persona import Caller, build_system_prompt
from .voices import make_tts


async def run_call(
    cfg: Config,
    transport,
    caller: Caller,
    call_sid: str,
    *,
    sample_rate_in: int = 8000,
    sample_rate_out: int = 8000,
    handle_sigint: bool = False,
    greet_when_connected: bool = True,
) -> CallResult:
    """Runs until the call ends. Phone transports greet on connect; the local mic greets right away."""
    started = dt.datetime.now(dt.timezone.utc)
    t0 = time.monotonic()
    state = {"urgent": False, "ending": False}
    audio: dict = {}
    audio_done = asyncio.Event()

    async def end_call(params: FunctionCallParams, urgent: bool = False):
        """Hang up. Call this right after you've said goodbye.

        Args:
            urgent: True if this was an emergency or something that can't wait.
        """
        state["urgent"] = state["urgent"] or bool(urgent)
        state["ending"] = True
        await params.result_callback({"ok": True})
        # Queued behind the goodbye that's already on its way to the speaker.
        await params.llm.push_frame(EndWorkerFrame())

    llm = AnthropicLLMService(
        api_key=cfg.anthropic_api_key,
        settings=AnthropicLLMService.Settings(
            model=cfg.llm_model,
            system_instruction=build_system_prompt(cfg, caller),
            enable_prompt_caching=True,
            max_tokens=1024,  # thinking counts against this too
        ),
    )
    stt = make_stt(cfg)
    tts = make_tts(cfg)
    recorder = AudioBufferProcessor(num_channels=1, auto_start_recording=True)

    context = LLMContext(tools=[end_call])
    # Without a VAD nothing ever marks "the caller stopped talking", so Whisper
    # (which transcribes whole utterances) never runs and the twin goes silent.
    user_agg, assistant_agg = LLMContextAggregatorPair(
        context, user_params=LLMUserAggregatorParams(vad_analyzer=SileroVADAnalyzer())
    )

    pipeline = Pipeline([transport.input(), stt, user_agg, llm, tts, transport.output(), recorder, assistant_agg])
    worker = PipelineWorker(
        pipeline,
        params=PipelineParams(audio_in_sample_rate=sample_rate_in, audio_out_sample_rate=sample_rate_out, enable_metrics=True),
        idle_timeout_secs=90,  # nobody talking for 90 s -> hang up
        processor_unusable_policy=ProcessorUnusablePolicy.END,
    )
    runner = WorkerRunner(handle_sigint=handle_sigint)
    await runner.add_workers(worker)

    @recorder.event_handler("on_audio_data")
    async def _on_audio(_buf, pcm, rate, channels):
        audio.update(pcm=bytes(pcm), rate=rate, channels=channels)
        audio_done.set()

    async def greet():
        # Spoken straight away; no brain round-trip, so the caller isn't left in silence.
        await worker.queue_frames([TTSSpeakFrame(caller.greeting(), append_to_context=True)])

    async def time_limit():
        await asyncio.sleep(cfg.max_call_minutes * 60)
        if not state["ending"]:
            logger.info("Call hit the time limit; wrapping up")
            state["ending"] = True
            await worker.queue_frames([TTSSpeakFrame("Hey, I gotta run. I'll hit you back later, okay? Bye."), EndWorkerFrame()])

    if greet_when_connected:

        @transport.event_handler("on_client_connected")
        async def _connected(_t, _client):
            await greet()

        @transport.event_handler("on_client_disconnected")
        async def _disconnected(_t, _client):
            await runner.cancel()

    else:
        await greet()

    limiter = asyncio.create_task(time_limit())
    try:
        await runner.run()
    finally:
        limiter.cancel()

    try:
        await asyncio.wait_for(audio_done.wait(), timeout=3)
    except asyncio.TimeoutError:
        logger.warning("No call audio came back from the recorder")

    return CallResult(
        call_sid=call_sid,
        caller=caller,
        started_at=started,
        duration_s=time.monotonic() - t0,
        handled_by="ai",
        transcript=transcript_from_context(context.get_messages()),
        urgent_flag=state["urgent"],
        audio_pcm=audio.get("pcm", b""),
        audio_rate=audio.get("rate", sample_rate_out),
        audio_channels=audio.get("channels", 1),
    )
