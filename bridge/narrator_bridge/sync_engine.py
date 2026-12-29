from __future__ import annotations

import asyncio
import random
import time
from dataclasses import dataclass, field
from typing import AsyncIterator, Awaitable, Callable

from loguru import logger

from . import __version__
from .audio.player import StreamingAudioPlayer
from .config import BridgeSettings, mask_api_key
from .llm.base import LLMProvider, SentenceChunker
from .llm.gemini_provider import GeminiStreamingProvider
from .llm.openai_provider import OpenAICompatibleProvider, is_official_openai
from .memory import NarrativeMemory
from .models_manager import ModelManager
from .prompt import PromptBuilder
from .schemas import GameLifecycleState, LivePulsePayload, SnapshotPayload, WireEnvelope
from .tts.base import AudioChunk, TTSProvider
from .tts.elevenlabs_tts_provider import ElevenLabsTTSProvider
from .tts.gemini_tts_provider import GeminiTTSProvider
from .tts.kokoro_provider import KokoroOnnxProvider
from .tts.noop_provider import NoopTTSProvider
from .tts.openai_tts_provider import OpenAITTSProvider
from .tts.piper_provider import PiperOnnxProvider

SendFn = Callable[[dict], Awaitable[None]]

# Jobs the player asked for explicitly: they also play in menus and while the game is paused
PREVIEW_TRIGGERS = frozenset({"manual_test", "manual_say"})
LOCAL_TTS_ENGINES = ("kokoro", "piper")
CLOUD_TTS_ENGINES = ("gemini", "openai", "elevenlabs")
KEY_PROVIDERS = ("gemini", "openai", "gemini_tts", "openai_tts", "elevenlabs_tts")
# How long before a sentence ends the next one is queued, so playback has no gap
_HANDOFF_S = 0.12


@dataclass
class ActiveJob:
    job_id: int
    session_id: str
    priority: str
    captured_wall_ms: int
    max_ttl_ms: int
    trigger: str
    cancel_event: asyncio.Event = field(default_factory=asyncio.Event)
    task: asyncio.Task | None = None

    @property
    def is_preview(self) -> bool:
        return self.trigger in PREVIEW_TRIGGERS


class SyncEngine:
    """
    Latency-aware, pause-proof orchestration engine for NarratorJoe v2.

    Guarantees:
    - Advances spacing timers strictly on ACTIVE game time (freezes on ESC/loading/menu).
    - Randomized spacing with configurable variance (jitter): [spacing - variance, spacing + variance].
    - Predictive lookahead snapshot requests driven by measured EMA latency (LLM + TTS).
    - At most 1 active job; URGENT interrupts cancel NORMAL jobs cleanly via cancel_event.
    - TTL staleness checks against live pulses prevent narrating obsolete events.
    - Short ESC pause (< resume_pause_max_s) resumes audio smoothly; long pause discards stale audio.
    """

    def __init__(
        self,
        settings: BridgeSettings,
        send_to_mod: SendFn,
        llm_provider: LLMProvider | None = None,
        tts_providers: dict[str, TTSProvider] | None = None,
        audio_player: StreamingAudioPlayer | None = None,
        rng: random.Random | None = None,
    ):
        self.settings = settings
        self.send_to_mod = send_to_mod
        self.prompt_builder = PromptBuilder(max_memory=5)
        self.audio = audio_player or StreamingAudioPlayer()
        self.audio.set_volume_percent(settings.runtime.volume_percent)
        self._rng = rng or random.Random()

        self._tts_providers: dict[str, TTSProvider] = tts_providers or {
            "kokoro": KokoroOnnxProvider(settings.models_dir, num_threads=settings.tts_threads),
            "piper": PiperOnnxProvider(settings.models_dir),
            "gemini": GeminiTTSProvider(settings.secrets),
            "openai": OpenAITTSProvider(settings.secrets),
            "elevenlabs": ElevenLabsTTSProvider(settings.secrets),
            "off": NoopTTSProvider(),
        }
        self._llm_override = llm_provider
        self._gemini: GeminiStreamingProvider | None = None
        self._openai = OpenAICompatibleProvider()
        self._init_llm()
        self.models = ModelManager(settings.models_dir, on_finished=self._on_model_download_finished)
        self._background: set[asyncio.Task] = set()
        self._notice_until_s: dict[str, float] = {}
        self._warm_engine: str = settings.runtime.tts_engine

        # Session & lifecycle state
        self.session_id: str = ""
        self.world_id: str = ""
        self.game_state: GameLifecycleState = GameLifecycleState.IN_MENU
        self.bridge_state: str = "IDLE"
        self.last_game_active_ms: int = 0
        self.latest_pulse: LivePulsePayload | None = None

        # Pause tracking
        self._paused_wall_s: float | None = None

        # Active-game-time cadence, dynamic bursts, and silence scheduler
        self._next_speak_target_active_ms: int = 0
        self._snapshot_requested_for_target: bool = False
        self._burst_remaining: int = 0
        self._job_counter: int = 0
        self._active_job: ActiveJob | None = None
        self._no_key_notified: bool = False

        # Exponential Moving Averages of real pipeline latency
        self.ema_llm_ms: float = 950.0
        self.ema_tts_ms: float = 450.0
        self.ema_tts_rtf: float = 0.35

        self._scheduler_task: asyncio.Task | None = None
        self._stopped = False

    def _init_llm(self) -> None:
        if self._llm_override is not None:
            return
        if self.settings.runtime.llm_provider == "openai":
            cfg = self.settings.runtime
            self._openai.reconfigure(
                self.settings.secrets.get_api_key("openai") or "", cfg.llm_model, cfg.llm_base_url
            )
            return
        api_key = self.settings.secrets.get_api_key("gemini") or ""
        if self._gemini is None:
            self._gemini = GeminiStreamingProvider(api_key=api_key, model=self.settings.runtime.llm_model)
        else:
            self._gemini.reconfigure(api_key=api_key, model=self.settings.runtime.llm_model)

    @property
    def llm(self) -> LLMProvider:
        if self._llm_override is not None:
            return self._llm_override
        self._init_llm()
        if self.settings.runtime.llm_provider == "openai":
            return self._openai
        assert self._gemini is not None
        return self._gemini

    def _llm_needs_key(self) -> bool:
        """True when the selected AI cannot work yet. Local servers (Ollama, LM Studio) need no key."""
        if self._llm_override is not None:
            return False
        cfg = self.settings.runtime
        if cfg.llm_provider == "openai":
            return is_official_openai(cfg.llm_base_url) and not self.settings.secrets.get_api_key("openai")
        return not self.settings.secrets.get_api_key("gemini")

    @property
    def tts(self) -> TTSProvider:
        engine = self.settings.runtime.tts_engine
        return self._tts_providers.get(engine, self._tts_providers["off"])

    def expected_delay_s(self) -> float:
        return (self.ema_llm_ms + self.ema_tts_ms) / 1000.0

    def sample_spacing_ms(self, for_burst: bool = False, quiet_breather: bool = False) -> int:
        cfg = self.settings.runtime
        mode = cfg.pacing_mode
        var = cfg.clamped_variance()
        low = max(1.5, cfg.spacing_s - var)
        high = max(low, cfg.spacing_s + var)
        base_s = self._rng.uniform(low, high)

        if for_burst:
            # Faster follow-up lines during exciting action/discoveries
            factor = 0.50 if mode == "dynamic" else 0.65
            return int(max(4.5, base_s * factor) * 1000.0)

        if quiet_breather and cfg.smart_silence:
            if mode == "minimal":
                return int(self._rng.uniform(120.0, 270.0) * 1000.0)
            if mode == "dynamic":
                return int(self._rng.uniform(60.0, 150.0) * 1000.0)
            if mode == "organic":
                return int(self._rng.uniform(55.0, 140.0) * 1000.0)

        if mode == "minimal":
            return int(max(60.0, base_s * 3.5) * 1000.0)
        return int(base_s * 1000.0)

    def start(self) -> None:
        self._stopped = False
        if self._scheduler_task is None or self._scheduler_task.done():
            self._scheduler_task = asyncio.create_task(self._scheduler_loop(), name="sync-scheduler")

    async def stop(self) -> None:
        self._stopped = True
        self.models.cancel()
        await self._cancel_active_job(reason="bridge_shutdown")
        if self._scheduler_task is not None:
            self._scheduler_task.cancel()
            try:
                await self._scheduler_task
            except asyncio.CancelledError:
                pass
        self.audio.close()
        for provider in self._tts_providers.values():
            provider.close()

    # ------------------------------------------------------------------
    # Inbound Wire Protocol Handlers
    # ------------------------------------------------------------------

    async def handle_envelope(self, raw: dict) -> None:
        env = WireEnvelope.model_validate(raw)
        if env.game_active_ms > 0:
            self.last_game_active_ms = max(self.last_game_active_ms, env.game_active_ms)

        # Detect new world session cleanly (resets timers, memory, and cancels old jobs)
        if env.session_id and env.session_id != self.session_id:
            logger.info("New session detected: {} (prev={})", env.session_id, self.session_id or "none")
            await self._reset_session(env.session_id, env.game_active_ms)

        match env.type:
            case "HELLO":
                await self._on_hello(env)
            case "STATE_CHANGE":
                await self._on_state_change(env)
            case "LIVE_PULSE":
                self._on_live_pulse(env)
            case "SNAPSHOT":
                await self._on_snapshot(env)
            case "CONFIG_UPDATE":
                await self._on_config_update(env)
            case "API_KEY_SET":
                await self._on_api_key_set(env)
            case "API_KEY_CLEAR":
                await self._on_api_key_clear(env)
            case "API_KEY_STATUS":
                await self._on_api_key_status(env)
            case "TEST_NARRATION":
                await self._on_test_narration(env)
            case "SAY":
                await self._on_say(env)
            case "MODEL_DOWNLOAD":
                await self._on_model_download(env)
            case "MODEL_DOWNLOAD_CANCEL":
                self.models.cancel()
            case "MEMORY_CLEAR":
                await self._on_memory_clear()
            case _:
                logger.debug("Ignoring unknown message type: {}", env.type)

    async def _reset_session(self, new_session_id: str, active_ms: int) -> None:
        await self._cancel_active_job(reason="session_reset")
        self.session_id = new_session_id
        self.world_id = ""
        self.last_game_active_ms = active_ms
        self.latest_pulse = None
        self.prompt_builder.clear_memory()
        self._paused_wall_s = None
        self._burst_remaining = 0
        self._no_key_notified = False
        self._schedule_next_target(from_active_ms=active_ms, initial=True)

    async def on_mod_disconnected(self) -> None:
        """Stops talking to nobody: the next HELLO restores the real game state."""
        await self._cancel_active_job(reason="mod_disconnected")
        self.game_state = GameLifecycleState.IN_MENU
        self._paused_wall_s = None

    # ------------------------------------------------------------------
    # Narrative memory that survives between sessions of the same world
    # ------------------------------------------------------------------

    def _bind_world(self, world_id: str) -> None:
        if not world_id or world_id == self.world_id:
            return
        self.world_id = world_id
        if self.settings.runtime.persistent_memory:
            memory = self.prompt_builder.narrative_memory
            if memory.load(NarrativeMemory.path_for_world(self.settings.memory_dir, world_id)):
                logger.info("Restored narrative memory ({} milestones)", len(memory.timeline))

    def _save_memory(self) -> None:
        if not self.world_id or not self.settings.runtime.persistent_memory:
            return
        try:
            self.prompt_builder.narrative_memory.save(
                NarrativeMemory.path_for_world(self.settings.memory_dir, self.world_id)
            )
        except OSError as exc:
            logger.warning("Could not save narrative memory: {}", exc)

    async def _on_memory_clear(self) -> None:
        self.prompt_builder.clear_memory()
        if self.world_id:
            NarrativeMemory.path_for_world(self.settings.memory_dir, self.world_id).unlink(missing_ok=True)
        await self._send_notice(True, "Memória da jornada neste mundo apagada.")

    async def _on_hello(self, env: WireEnvelope) -> None:
        payload = env.payload
        if isinstance(payload.get("config"), dict):
            self.settings.update_runtime(payload["config"])
            self._apply_runtime_settings()
        self._bind_world(str(payload.get("world_id") or ""))
        raw_state = payload.get("game_state", "IN_MENU")
        await self._apply_lifecycle_state(GameLifecycleState(raw_state))
        await self.push_bridge_status()

    async def _on_state_change(self, env: WireEnvelope) -> None:
        raw_state = env.payload.get("state", "IN_MENU")
        await self._apply_lifecycle_state(GameLifecycleState(raw_state))
        await self.push_bridge_status()

    async def _apply_lifecycle_state(self, new_state: GameLifecycleState) -> None:
        prev = self.game_state
        if prev == new_state:
            return
        self.game_state = new_state
        logger.info("Game lifecycle: {} -> {}", prev.value, new_state.value)

        preview = self._active_job is not None and self._active_job.is_preview
        if preview and new_state in (GameLifecycleState.PAUSED_ESC, GameLifecycleState.ACTIVE):
            return  # Opening or closing the pause/config screen must not cut a test the player asked for

        if new_state == GameLifecycleState.PAUSED_ESC:
            # Instant pause with zero leak; keep active-game timer frozen!
            self._paused_wall_s = time.monotonic()
            self.audio.pause()
            if self._active_job is not None:
                self.bridge_state = "PAUSED"
            return

        if new_state in (GameLifecycleState.IN_MENU, GameLifecycleState.LOADING, GameLifecycleState.PAUSED_USER):
            self._paused_wall_s = None
            await self._cancel_active_job(reason=f"lifecycle_{new_state.value.lower()}")
            self.bridge_state = "PAUSED" if new_state == GameLifecycleState.PAUSED_USER else "IDLE"
            return

        if new_state == GameLifecycleState.ACTIVE:
            if prev == GameLifecycleState.PAUSED_ESC and self._paused_wall_s is not None:
                pause_dur = time.monotonic() - self._paused_wall_s
                self._paused_wall_s = None
                max_resume = self.settings.runtime.resume_pause_max_s
                if pause_dur <= max_resume and self.audio.has_buffered_audio():
                    logger.info("Short ESC pause ({:.1f}s <= {:.1f}s): resuming audio smoothly.", pause_dur, max_resume)
                    self.audio.resume()
                    self.bridge_state = "SPEAKING"
                else:
                    logger.info("Long ESC pause ({:.1f}s > {:.1f}s) or no audio: discarding stale job.", pause_dur, max_resume)
                    await self._cancel_active_job(reason="long_esc_pause")
                    self._schedule_next_target(from_active_ms=self.last_game_active_ms, initial=False)
            else:
                if self._next_speak_target_active_ms <= self.last_game_active_ms:
                    self._schedule_next_target(from_active_ms=self.last_game_active_ms, initial=True)

    def _on_live_pulse(self, env: WireEnvelope) -> None:
        pulse = LivePulsePayload.model_validate(env.payload)
        self.latest_pulse = pulse
        self.last_game_active_ms = max(self.last_game_active_ms, pulse.game_active_ms)

    async def _on_config_update(self, env: WireEnvelope) -> None:
        self.settings.update_runtime(env.payload)
        self._apply_runtime_settings()
        # Reschedule next target relative to new spacing/variance if idle
        if self._active_job is None and self.game_state == GameLifecycleState.ACTIVE:
            self._schedule_next_target(from_active_ms=self.last_game_active_ms, initial=False)
        await self.push_bridge_status()

    def _apply_runtime_settings(self) -> None:
        self.audio.set_volume_percent(self.settings.runtime.volume_percent)
        self._init_llm()
        engine = self.settings.runtime.tts_engine
        if engine != self._warm_engine:
            # Load the newly selected voice now instead of stalling the next line
            self._warm_engine = engine
            self._spawn(self.tts.warmup())

    def _spawn(self, coro) -> None:
        task = asyncio.ensure_future(coro)
        self._background.add(task)
        task.add_done_callback(self._background.discard)

    async def _on_api_key_set(self, env: WireEnvelope) -> None:
        provider = str(env.payload.get("provider", "gemini"))
        raw_key = str(env.payload.get("api_key", "")).strip()
        if len(raw_key) < 12:
            await self._send_api_key_result(False, "Chave inválida (muito curta).")
            return
        masked = self.settings.secrets.set_api_key(raw_key, provider=provider)
        self._no_key_notified = False
        self._init_llm()
        label = {
            "gemini": "Gemini",
            "openai": "OpenAI",
            "gemini_tts": "Gemini TTS",
            "openai_tts": "OpenAI TTS",
            "elevenlabs_tts": "ElevenLabs TTS",
        }.get(provider, provider)
        logger.info("Updated local {} API key ({})", provider, masked)
        await self._send_api_key_result(True, f"API key de {label} salva localmente ({masked}) e ativada!")
        await self.push_bridge_status()

    async def _on_api_key_clear(self, env: WireEnvelope) -> None:
        provider = str(env.payload.get("provider", "gemini"))
        self.settings.secrets.clear_api_key(provider=provider)
        self._init_llm()
        logger.info("Cleared local {} API key", provider)
        await self._send_api_key_result(True, f"API key de {provider} removida do armazenamento local.")
        await self.push_bridge_status()

    async def _on_api_key_status(self, env: WireEnvelope) -> None:
        provider = str(env.payload.get("provider", self.settings.runtime.llm_provider))
        key = self.settings.secrets.get_api_key(provider)
        if not key and provider == "gemini_tts":
            key = self.settings.secrets.get_api_key("gemini")
            if key:
                await self._send_api_key_result(
                    True, f"Gemini TTS usando a mesma chave do Gemini LLM ({mask_api_key(key)})."
                )
                return
        if key:
            await self._send_api_key_result(True, f"API key ({provider}) configurada: {mask_api_key(key)}")
        else:
            cmd = (
                f"/narrator ttskey {provider.replace('_tts', '')} <chave>"
                if provider.endswith("_tts")
                else "/narrator apikey <chave>"
            )
            await self._send_api_key_result(False, f"Nenhuma API key configurada para {provider}. Use {cmd}.")

    async def _on_test_narration(self, env: WireEnvelope) -> None:
        snap_data = env.payload.get("snapshot")
        if isinstance(snap_data, dict):
            snapshot = SnapshotPayload.model_validate(snap_data)
        else:
            snapshot = SnapshotPayload()
            snapshot.sync.trigger = "manual_test"
            snapshot.sync.priority = "URGENT"
            snapshot.sync.captured_wall_ms = int(time.time() * 1000)
            snapshot.sync.max_ttl_ms = 12_000
        # `urgent_*` semantics do not apply to a test, whatever the mod labelled it
        snapshot.sync.trigger = "manual_test"
        await self._start_job(snapshot, force_interrupt=True)

    async def _on_say(self, env: WireEnvelope) -> None:
        """Speaks the player's own text with the current voice. Needs no AI key, so it doubles as a voice test."""
        text = " ".join(str(env.payload.get("text", "")).split())[:500]
        if not text:
            return
        snapshot = SnapshotPayload()
        snapshot.sync.trigger = "manual_say"
        snapshot.sync.priority = "URGENT"
        snapshot.sync.captured_wall_ms = int(time.time() * 1000)
        await self._start_job(snapshot, force_interrupt=True, literal_text=text)

    async def _on_model_download(self, env: WireEnvelope) -> None:
        engine = str(env.payload.get("engine", ""))
        if self.models.start(engine):
            logger.info("Downloading voice model '{}' ({} MB)", engine, self.models.total_mb(engine))
        await self.push_bridge_status()

    def _on_model_download_finished(self, engine: str, ok: bool, error: str) -> None:
        self._notice_until_s.pop("tts", None)
        provider = self._tts_providers.get(engine)
        if ok and provider is not None and self.settings.runtime.tts_engine == engine:
            self._spawn(provider.warmup())
        self._spawn(self._send_notice(ok, "Voz local instalada e pronta!" if ok else f"Voz local: {error}"))

    async def _on_snapshot(self, env: WireEnvelope) -> None:
        if self.game_state != GameLifecycleState.ACTIVE:
            logger.debug("Dropping snapshot while game_state={}", self.game_state.value)
            return
        snapshot = SnapshotPayload.model_validate(env.payload)
        if snapshot.sync.captured_wall_ms <= 0:
            snapshot.sync.captured_wall_ms = int(time.time() * 1000)

        is_urgent = snapshot.sync.priority == "URGENT"
        if not is_urgent and self._active_job is not None:
            logger.debug("Skipping NORMAL snapshot seq={} because another job is active", snapshot.sync.seq)
            return
        await self._start_job(snapshot, force_interrupt=is_urgent)

    # ------------------------------------------------------------------
    # Scheduler & Predictive Lookahead Loop
    # ------------------------------------------------------------------

    def _schedule_next_target(self, from_active_ms: int, initial: bool = False, after_extended: bool = False) -> None:
        cfg = self.settings.runtime
        mode = cfg.pacing_mode

        if initial:
            wait_ms = min(5000, self.sample_spacing_ms()) if mode != "events_only" else 15_000
        elif self._burst_remaining > 0:
            self._burst_remaining -= 1
            wait_ms = self.sample_spacing_ms(for_burst=True)
            logger.debug("Burst follow-up scheduled in {:.1f}s (remaining={})", wait_ms / 1000.0, self._burst_remaining)
        else:
            # Occasionally take a natural multi-minute silence breather in organic/minimal/dynamic modes
            breather_chance = 0.0
            if cfg.smart_silence:
                if mode == "minimal":
                    breather_chance = 0.65
                elif mode == "dynamic":
                    breather_chance = 0.45 if after_extended else 0.30
                elif mode == "organic":
                    breather_chance = 0.38 if after_extended else 0.22
            quiet_breather = self._rng.random() < breather_chance
            wait_ms = self.sample_spacing_ms(quiet_breather=quiet_breather)
            if quiet_breather:
                logger.info("Natural silence breather scheduled ({:.0f}s, mode={})", wait_ms / 1000.0, mode)

        self._next_speak_target_active_ms = from_active_ms + wait_ms
        self._snapshot_requested_for_target = False

    def _should_stay_silent_now(self) -> bool:
        cfg = self.settings.runtime
        mode = cfg.pacing_mode
        pulse = self.latest_pulse

        if mode == "events_only":
            # Only speak on URGENT interrupts or high-tension / notable activity bursts
            if pulse is None:
                return True
            return not (pulse.tension >= 0.40 or (pulse.has_activity and pulse.threat_count > 0))

        if not cfg.smart_silence or mode == "chatty" or pulse is None:
            return False

        # If nothing meaningful happened and tension is low, stay quiet instead of rambling about nothing
        if not pulse.has_activity and pulse.tension < 0.25:
            max_silent_ms = 240_000 if mode == "minimal" else 150_000
            if pulse.window_age_ms < max_silent_ms:
                return True
        return False

    async def _scheduler_loop(self) -> None:
        last_status_s = 0.0
        try:
            while not self._stopped:
                await asyncio.sleep(0.25)
                now_s = time.monotonic()

                if self.game_state == GameLifecycleState.ACTIVE and self._active_job is None:
                    # Trigger burst cadence immediately when high tension spikes in dynamic/organic modes
                    pulse = self.latest_pulse
                    mode = self.settings.runtime.pacing_mode
                    if (
                        pulse is not None
                        and pulse.tension >= 0.50
                        and self._burst_remaining == 0
                        and mode in ("dynamic", "organic")
                    ):
                        self._burst_remaining = 2 if mode == "dynamic" else 1
                        # Pull target closer so the narrator wakes up from a long silence when action starts!
                        soon_ms = self.last_game_active_ms + 3000
                        if self._next_speak_target_active_ms > soon_ms + 4000:
                            self._next_speak_target_active_ms = soon_ms
                            self._snapshot_requested_for_target = False

                    lead_ms = int(min(6000.0, self.ema_llm_ms + self.ema_tts_ms + 350.0))
                    trigger_at = self._next_speak_target_active_ms - lead_ms
                    if not self._snapshot_requested_for_target and self.last_game_active_ms >= trigger_at:
                        if self._should_stay_silent_now():
                            # Quietly extend silence without calling the LLM
                            extra_ms = 25_000 if mode == "events_only" else int(self._rng.uniform(25.0, 55.0) * 1000.0)
                            self._next_speak_target_active_ms = self.last_game_active_ms + extra_ms
                            logger.debug("Smart silence active (mode={}): staying quiet +{}s", mode, extra_ms // 1000)
                        else:
                            self._snapshot_requested_for_target = True
                            await self.send_to_mod(
                                {
                                    "type": "REQUEST_SNAPSHOT",
                                    "payload": {
                                        "reason": "lookahead_ready",
                                        "max_ttl_ms": max(8000, int((self.expected_delay_s() + 5.0) * 1000)),
                                    },
                                }
                            )

                if now_s - last_status_s >= 1.5:
                    last_status_s = now_s
                    await self.push_bridge_status()
        except asyncio.CancelledError:
            return

    # ------------------------------------------------------------------
    # Job Execution (LLM Stream -> Sentence Chunker -> Local TTS -> Audio)
    # ------------------------------------------------------------------

    async def _cancel_active_job(self, reason: str) -> None:
        job = self._active_job
        self._active_job = None
        if job is not None:
            logger.debug("Cancelling job #{} ({})", job.job_id, reason)
            job.cancel_event.set()
            self.audio.abort()
            if job.task is not None and not job.task.done():
                job.task.cancel()
                try:
                    await job.task
                except (asyncio.CancelledError, Exception):
                    pass
            await self.send_to_mod({"type": "SPEAKING_END", "payload": {"reason": reason}})
        else:
            self.audio.abort()
        self.bridge_state = "IDLE"

    async def _start_job(
        self, snapshot: SnapshotPayload, force_interrupt: bool, literal_text: str = ""
    ) -> None:
        if force_interrupt and self._active_job is not None:
            await self._cancel_active_job(reason="urgent_interrupt")

        # Validate API key before spawning an AI job
        if not literal_text and self._llm_needs_key():
            if not self._no_key_notified or snapshot.sync.trigger == "manual_test":
                self._no_key_notified = True
                await self._send_notice(
                    False, "Falta a chave da IA. Abra a tela do NarratorJoe com /narrator config e cole sua API key."
                )
            self._schedule_next_target(from_active_ms=self.last_game_active_ms, initial=False)
            return

        self._job_counter += 1
        job = ActiveJob(
            job_id=self._job_counter,
            session_id=self.session_id,
            priority=snapshot.sync.priority,
            captured_wall_ms=snapshot.sync.captured_wall_ms,
            max_ttl_ms=snapshot.sync.max_ttl_ms,
            trigger=snapshot.sync.trigger,
        )
        self._active_job = job
        if job.is_preview:
            self.audio.resume()  # ESC may have left the player paused
        job.task = asyncio.create_task(self._run_job(job, snapshot, literal_text), name=f"narration-job-{job.job_id}")

    async def _run_job(self, job: ActiveJob, snapshot: SnapshotPayload, literal_text: str = "") -> None:
        """
        Two stages joined by a queue: the producer turns AI tokens into synthesized sentences as fast
        as it can, while the presenter shows each subtitle exactly when its own audio starts.
        """
        ready: asyncio.Queue[tuple[str, AudioChunk | None] | None] = asyncio.Queue()
        spoken: list[str] = []
        producer = asyncio.create_task(
            self._produce_sentences(job, snapshot, literal_text, ready), name=f"narration-producer-{job.job_id}"
        )
        try:
            if not await self._present_sentences(job, snapshot, ready, spoken):
                return
            if spoken:
                self._remember_narration(job, snapshot, " ".join(spoken))
            await producer  # Surfaces LLM errors and timeouts, after whatever was ready got spoken

        except TimeoutError:
            logger.warning("Job #{} timed out waiting for LLM/TTS; aborting cleanly.", job.job_id)
            if job.trigger == "manual_test" and not spoken:
                await self._send_notice(False, "O teste expirou esperando a IA responder. Tente de novo ou troque o modelo.")
        except asyncio.CancelledError:
            self.audio.abort()
            raise
        except Exception as exc:
            logger.error("Job #{} failed: {}", job.job_id, exc)
            await self._notify_throttled("llm", _friendly_llm_error(exc), force=job.is_preview)
        finally:
            producer.cancel()
            if spoken:
                await self.send_to_mod(
                    {"type": "SPEAKING_END", "payload": {"job_id": job.job_id, "text": " ".join(spoken)}}
                )
            if self._active_job is job:
                self._active_job = None
                self.bridge_state = "IDLE" if self.game_state == GameLifecycleState.ACTIVE else "PAUSED"
                was_extended = self.prompt_builder.last_beat.style == "extended"
                self._schedule_next_target(from_active_ms=self.last_game_active_ms, initial=False, after_extended=was_extended)
                await self.push_bridge_status()

    async def _produce_sentences(
        self,
        job: ActiveJob,
        snapshot: SnapshotPayload,
        literal_text: str,
        ready: asyncio.Queue,
    ) -> None:
        started_s = time.monotonic()
        first_sentence = True
        try:
            async with asyncio.timeout(self._job_timeout_s(job)) as deadline:
                async for sentence in self._sentences(job, snapshot, literal_text, deadline):
                    if job.cancel_event.is_set() or self.session_id != job.session_id:
                        return
                    if first_sentence:
                        first_sentence = False
                        if not literal_text:
                            llm_ms = (time.monotonic() - started_s) * 1000.0
                            self.ema_llm_ms = 0.7 * self.ema_llm_ms + 0.3 * llm_ms
                        if self._is_stale(job, snapshot):
                            logger.info("Dropping stale narration job #{} (trigger={})", job.job_id, job.trigger)
                            return
                    await ready.put((sentence, await self._synthesize(sentence)))
        finally:
            ready.put_nowait(None)

    def _job_timeout_s(self, job: ActiveJob) -> float:
        if job.is_preview:
            return 20.0
        return 10.0 if job.priority == "URGENT" else 16.0

    async def _sentences(
        self, job: ActiveJob, snapshot: SnapshotPayload, literal_text: str, deadline: asyncio.Timeout
    ) -> AsyncIterator[str]:
        chunker = SentenceChunker(min_chars=18)
        if literal_text:
            for sentence in chunker.feed(literal_text):
                yield sentence
        else:
            self.bridge_state = "THINKING_LLM"
            await self.push_bridge_status()
            self.prompt_builder.observe_snapshot(snapshot)
            system_prompt, user_prompt = self.prompt_builder.build(
                snapshot=snapshot,
                config=self.settings.runtime,
                expected_delay_s=self.expected_delay_s(),
            )
            beat = self.prompt_builder.last_beat
            if beat.style == "extended":
                deadline.reschedule(asyncio.get_running_loop().time() + 26.0)
            async for token in self.llm.stream_tokens(
                system_prompt,
                user_prompt,
                job.cancel_event,
                max_output_tokens=beat.max_output_tokens,
            ):
                for sentence in chunker.feed(token):
                    yield sentence
        tail = chunker.flush()
        if tail:
            yield tail

    async def _synthesize(self, sentence: str) -> AudioChunk | None:
        """Returns None (subtitles only) when the voice is unavailable: narration never dies with the TTS."""
        cfg = self.settings.runtime
        problem = self._tts_problem()
        if problem:
            await self._notify_throttled("tts", problem)
            return None

        self.bridge_state = "SYNTHESIZING_TTS"
        started_s = time.monotonic()
        try:
            chunk = await self.tts.synthesize(
                text=sentence,
                voice=cfg.tts_voice,
                speed=cfg.tts_speed,
                language=cfg.language,
                model=cfg.tts_model,
            )
        except Exception as exc:
            logger.warning("TTS '{}' failed: {}", cfg.tts_engine, exc)
            await self._notify_throttled("tts", _friendly_tts_error(cfg.tts_engine, exc))
            return None

        if chunk is None or chunk.duration_s <= 0:
            return None
        tts_ms = (time.monotonic() - started_s) * 1000.0
        self.ema_tts_ms = 0.7 * self.ema_tts_ms + 0.3 * tts_ms
        self.ema_tts_rtf = 0.7 * self.ema_tts_rtf + 0.3 * (tts_ms / 1000.0) / chunk.duration_s
        return chunk

    async def _present_sentences(
        self, job: ActiveJob, snapshot: SnapshotPayload, ready: asyncio.Queue, spoken: list[str]
    ) -> bool:
        """Returns False when the narration was abandoned (cancelled or no longer relevant)."""
        subtitle_chars = 0
        while (item := await ready.get()) is not None:
            sentence, audio_chunk = item
            # Hold the next subtitle until the previous sentence has (almost) finished playing
            await self.audio.wait_until_drained(job.cancel_event, remaining_s=_HANDOFF_S)
            if job.cancel_event.is_set():
                return False
            if not spoken and self._is_stale(job, snapshot):
                logger.info("Dropping stale audio for job #{} right before playback", job.job_id)
                return False

            self.bridge_state = "SPEAKING"
            append = bool(spoken) and (subtitle_chars + len(sentence) + 1) <= 145
            subtitle_chars = subtitle_chars + len(sentence) + 1 if append else len(sentence)
            message_type = "SPEAKING_CHUNK" if spoken else "SPEAKING_START"
            spoken.append(sentence)
            await self.send_to_mod(
                {"type": message_type, "payload": {"text": sentence, "append": append, "job_id": job.job_id}}
            )

            if audio_chunk is not None:
                self.audio.enqueue(audio_chunk)
            else:
                # Subtitles-only timing fallback (~15 chars/sec)
                await self._sleep_active_aware(max(1.6, min(6.0, len(sentence) / 15.0)), job)
        await self.audio.wait_until_drained(job.cancel_event)
        return not job.cancel_event.is_set()

    def _remember_narration(self, job: ActiveJob, snapshot: SnapshotPayload, full_text: str) -> None:
        logger.info("Narrated [{}|{}]: {}", job.priority, job.trigger, full_text)
        if job.trigger == "manual_say":
            return
        self.prompt_builder.remember(full_text)
        self._save_memory()
        # Trigger a follow-up burst on exciting scenes in dynamic/organic modes
        mode = self.settings.runtime.pacing_mode
        if (
            (snapshot.scene.tension >= 0.45 or job.priority == "URGENT")
            and not job.is_preview
            and mode in ("dynamic", "organic")
            and self._burst_remaining == 0
        ):
            self._burst_remaining = 2 if mode == "dynamic" else 1

    def _is_stale(self, job: ActiveJob, snapshot: SnapshotPayload) -> bool:
        if job.is_preview:
            return False
        if self.game_state != GameLifecycleState.ACTIVE:
            return True
        age_wall_ms = int(time.time() * 1000) - job.captured_wall_ms
        if age_wall_ms > job.max_ttl_ms:
            return True

        # Semantic staleness guard using live_pulse:
        pulse = self.latest_pulse
        if pulse is not None and job.priority == "URGENT":
            if job.trigger == "urgent_creeper_ignited" and pulse.threat_count == 0 and pulse.alive:
                return True
            if job.trigger == "urgent_health_critical" and pulse.health >= 14.0 and pulse.threat_count == 0:
                return True
        return False

    async def _sleep_active_aware(self, duration_s: float, job: ActiveJob) -> None:
        """Sleeps for duration_s only counting time while the game is ACTIVE (previews always count)."""
        elapsed = 0.0
        step = 0.05
        while elapsed < duration_s and not job.cancel_event.is_set():
            await asyncio.sleep(step)
            if job.is_preview or self.game_state == GameLifecycleState.ACTIVE:
                elapsed += step

    # ------------------------------------------------------------------
    # Outbound Status / Replies
    # ------------------------------------------------------------------

    async def _send_api_key_result(self, ok: bool, message: str) -> None:
        await self.send_to_mod({"type": "API_KEY_RESULT", "payload": {"ok": ok, "message": message}})

    async def _send_notice(self, ok: bool, message: str) -> None:
        await self.send_to_mod({"type": "NOTICE", "payload": {"ok": ok, "message": message}})

    async def _notify_throttled(self, kind: str, message: str, force: bool = False) -> None:
        """Reports a recurring problem once every few minutes instead of flooding the chat."""
        now_s = time.monotonic()
        key = f"{kind}:{message}" if kind != "tts" else kind
        if not force and now_s < self._notice_until_s.get(key, 0.0):
            return
        self._notice_until_s[key] = now_s + 300.0
        await self._send_notice(False, message)

    def _tts_problem(self) -> str:
        """Why the selected voice cannot speak right now, or an empty string when it can."""
        engine = self.settings.runtime.tts_engine
        if engine in LOCAL_TTS_ENGINES:
            is_installed = getattr(self.tts, "is_installed", None)
            if is_installed is not None and not is_installed():
                if self.models.is_downloading:
                    return "Baixando a voz local; por enquanto, só legendas."
                return "A voz local ainda não foi baixada. Abra /narrator config, aba Voz, e clique em baixar."
        elif engine in CLOUD_TTS_ENGINES and engine in self._tts_providers and not self._active_tts_key():
            return f"Falta a API key da voz ({engine}). Abra /narrator config, aba Voz."
        return ""

    def _active_tts_key(self) -> str | None:
        engine = self.settings.runtime.tts_engine
        if engine == "gemini":
            return self.settings.secrets.get_api_key("gemini_tts") or self.settings.secrets.get_api_key("gemini")
        if engine == "openai":
            return self.settings.secrets.get_api_key("openai_tts") or self.settings.secrets.get_api_key("openai")
        if engine == "elevenlabs":
            return self.settings.secrets.get_api_key("elevenlabs_tts") or self.settings.secrets.get_api_key("elevenlabs")
        return None

    async def push_bridge_status(self) -> None:
        secrets = self.settings.secrets
        key = secrets.get_api_key(self.settings.runtime.llm_provider)
        tts_key = self._active_tts_key()
        next_in_s = -1.0
        if self.game_state == GameLifecycleState.ACTIVE and self._active_job is None:
            next_in_s = max(0.0, (self._next_speak_target_active_ms - self.last_game_active_ms) / 1000.0)
        await self.send_to_mod(
            {
                "type": "BRIDGE_STATUS",
                "payload": {
                    "state": self.bridge_state,
                    "ema_llm_ms": round(self.ema_llm_ms, 1),
                    "ema_tts_ms": round(self.ema_tts_ms, 1),
                    "ema_tts_rtf": round(self.ema_tts_rtf, 2),
                    "next_trigger_in_s": round(next_in_s, 1),
                    "api_key_configured": bool(key),
                    "api_key_mask": mask_api_key(key),
                    "tts_engine": self.settings.runtime.tts_engine,
                    "tts_model": self.settings.runtime.tts_model,
                    "tts_key_configured": bool(tts_key),
                    "tts_key_mask": mask_api_key(tts_key),
                    "llm_model": self.settings.runtime.llm_model,
                    "bridge_version": __version__,
                    "llm_ready": not self._llm_needs_key(),
                    "tts_problem": self._tts_problem(),
                    "keys": {p: mask_api_key(k) for p in KEY_PROVIDERS if (k := secrets.get_api_key(p))},
                    "voices_installed": {
                        name: bool(getattr(self._tts_providers.get(name), "is_installed", lambda: False)())
                        for name in LOCAL_TTS_ENGINES
                    },
                    "download": self.models.status(),
                },
            }
        )


def _friendly_llm_error(exc: Exception) -> str:
    text = str(exc)
    if "API key not valid" in text or "API_KEY_INVALID" in text or "401" in text or "invalid_api_key" in text:
        return "A API key da IA foi recusada. Confira a chave em /narrator config, aba IA."
    if "429" in text or "RESOURCE_EXHAUSTED" in text:
        return "Cota da IA esgotada (429). Troque o modelo em /narrator config ou aguarde."
    if "503" in text:
        return "A IA está sobrecarregada (503). Tente outro modelo em /narrator config."
    if "404" in text:
        return "Modelo de IA não encontrado (404). Confira o nome em /narrator config, aba IA."
    if type(exc).__name__ in ("ConnectionError", "ConnectError", "ConnectTimeout"):
        return "Sem conexão com a IA. Verifique a internet ou o endereço do servidor em /narrator config."
    return f"Erro na narração: {text[:200]}"


def _friendly_tts_error(engine: str, exc: Exception) -> str:
    text = str(exc)
    if "401" in text or "invalid_api_key" in text or "authentication_error" in text:
        reason = "a API key foi recusada"
    elif "429" in text or "RESOURCE_EXHAUSTED" in text or "quota" in text:
        reason = "a cota acabou"
    else:
        reason = text[:120]
    return f"A voz ({engine}) falhou: {reason}. Continuando só com legendas."
