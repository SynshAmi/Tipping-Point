"""Dashboard API: live simulation over WebSocket, saved results, and replay."""

import asyncio
import json
import os
import time
from dataclasses import replace
from typing import Annotated, Any, Literal

import anyio
import numpy as np
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    ValidationError,
)

from dashboard.server import findings
from dashboard.server.live import LIVE_DURATION_S, LiveRun, live_config
from tippingpoint.config import Config
from tippingpoint.engine import Simulation
from tippingpoint.policies import make_policy

# Wall-clock seconds per simulated second at speed 1.
TICK_S = 1.0
DEFAULT_SPEED = 5
# How far pacing may fall behind before it stops trying to catch up.
MAX_LAG_S = 1.0
MAX_SESSIONS = int(os.environ.get("MAX_SESSIONS", "5"))
IDLE_TIMEOUT_S = float(os.environ.get("IDLE_TIMEOUT_S", "600"))

app = FastAPI(title="Tipping Point")

_origins = ["http://localhost:5173", "http://localhost:4173", "http://127.0.0.1:5173", "http://127.0.0.1:4173"]
for _extra in os.environ.get("ALLOWED_ORIGIN", "").split(","):
    if _extra.strip():
        _origins.append(_extra.strip().rstrip("/"))

app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["*"],
)

_active_sessions: set[int] = set()


@app.get("/health")
def health() -> dict[str, str]:
    """Instant health check for Render / UptimeRobot (no simulation or session)."""
    return {"status": "ok"}


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class InjectBurst(_Request):
    type: Literal["inject_burst"]
    fraction: float = Field(ge=0, lt=1)
    duration: float = Field(gt=0)


class SetPolicy(_Request):
    type: Literal["set_policy"]
    name: str


class SetToggle(_Request):
    type: Literal["set_toggle"]
    name: str
    value: bool


class SetSpeed(_Request):
    type: Literal["set_speed"]
    speed: Literal[1, 5, 20]


class Play(_Request):
    type: Literal["play"]


class Pause(_Request):
    type: Literal["pause"]


class Step(_Request):
    type: Literal["step"]
    seconds: Literal[1, 5, 30]


class Reset(_Request):
    type: Literal["reset"]
    seed: int = Field(ge=0)


class Sync(_Request):
    """Ask for the current state, after a command that got no answer."""

    type: Literal["sync"]


Command = Annotated[
    InjectBurst
    | SetPolicy
    | SetToggle
    | SetSpeed
    | Play
    | Pause
    | Step
    | Reset
    | Sync,
    Field(discriminator="type"),
]
_commands: TypeAdapter[Command] = TypeAdapter(Command)


def _known_policy(name: str) -> str:
    """Reject a bad name up front; the engine meets a scheduled one only mid-run."""
    make_policy(name, np.random.default_rng())
    return name


PolicyName = Annotated[str, AfterValidator(_known_policy)]


class ReplayRequest(_Request):
    """Config fields the experiments vary; anything left out uses Config defaults."""

    seed: int = Field(ge=0)
    policy: PolicyName | None = None
    policy_switch_at: tuple[int, PolicyName] | None = None
    max_retries: int | None = Field(None, ge=0, le=10)
    baseline_utilization: float | None = Field(None, gt=0, le=1)
    bucket_capacity_s: float | None = Field(None, gt=0, le=60)
    retry_after_jitter_s: float | None = Field(None, ge=0, le=60)
    burst_enabled: bool | None = None
    burst_capacity_fraction: float | None = Field(None, ge=0, lt=1)
    burst_duration_s: float | None = Field(None, gt=0)
    failed_costs_quota: bool | None = None
    failed_costs_tokens: bool | None = None
    context_inflation: bool | None = None
    error_context_tokens: int | None = Field(None, ge=0, le=10_000)
    key_cooldown: bool | None = None

    def config(self, **extra: Any) -> Config:
        return Config(**self.model_dump(exclude_none=True), **extra)


@app.websocket("/ws/live")
async def live(ws: WebSocket) -> None:
    """Stream a paced live run and apply the client's controls.

    `?replay=<ReplayRequest as JSON>` loads that run instead of the default one.
    """
    await ws.accept()
    if len(_active_sessions) >= MAX_SESSIONS:
        await ws.send_json(
            {
                "type": "error",
                "mode": "ready",
                "t": 0,
                "message": "The lab is busy, try again in a minute",
            }
        )
        await ws.close(code=1013)
        return

    sid = id(ws)
    _active_sessions.add(sid)
    inbox: asyncio.Queue[str] = asyncio.Queue()
    try:
        async with anyio.create_task_group() as tasks:
            tasks.start_soon(_receive, ws, inbox)
            tasks.start_soon(_simulate, ws, inbox)
    except* WebSocketDisconnect:
        pass
    finally:
        _active_sessions.discard(sid)


async def _receive(ws: WebSocket, inbox: asyncio.Queue[str]) -> None:
    while True:
        inbox.put_nowait(await ws.receive_text())


async def _simulate(ws: WebSocket, inbox: asyncio.Queue[str]) -> None:
    """Alternate between ticks and controls, so controls never land mid-tick."""
    session = _Session(ws)
    try:
        await session.load(ws.query_params.get("replay"))
    except ValueError as err:
        await session.load(None)
        await session.send("error", message=f"Replay not loaded. {_explain(err)}")
    last_activity = time.monotonic()
    while True:
        raw = await _next_message(inbox, session.wait_s())
        if raw is None:
            if time.monotonic() - last_activity >= IDLE_TIMEOUT_S:
                await ws.close(code=1000)
                return
            await session.tick()
            continue
        last_activity = time.monotonic()
        try:
            await session.apply(_commands.validate_json(raw))
        except ValueError as err:
            await session.send("error", message=_explain(err))


def _explain(err: ValueError) -> str:
    if isinstance(err, ValidationError):
        return "; ".join(e["msg"] for e in err.errors())
    return str(err)


class _Session:
    """One client's run and its playback mode (D34, D36).

    ready -> running <-> paused, and finished at the end of the run. A step pauses;
    a reset always goes back to ready. Ticks are only paced while running.
    """

    run: LiveRun
    # The run from the Findings page that is loaded, if any.
    replay: ReplayRequest | None
    mode: Literal["ready", "running", "paused", "finished"]

    def __init__(self, ws: WebSocket) -> None:
        self._ws = ws
        self._clock = asyncio.get_running_loop().time
        self._speed = DEFAULT_SPEED
        self._next_tick = self._clock()
        # Seconds still to simulate for step commands.
        self._steps_left = 0

    def wait_s(self) -> float | None:
        """Seconds until the next tick is due, or None when the run is standing still."""
        if self._steps_left:
            return 0.0
        if self.mode != "running":
            return None
        return max(0.0, self._next_tick - self._clock())

    async def send(self, kind: str, **content: Any) -> None:
        """Send a message; each one says which mode the run is in, and its time."""
        await self._ws.send_json(
            {"type": kind, "mode": self.mode, "t": self.run.t, **content}
        )

    def _settings(self) -> dict[str, Any]:
        replay = self.replay and self.replay.model_dump(exclude_none=True)
        return {"speed": self._speed, "replay": replay, **self.run.describe()}

    async def _send_state(self) -> None:
        await self.send("state", **self._settings())

    async def load(self, replay_json: str | None) -> None:
        """Get the default run ready, or the given replay."""
        if replay_json is None:
            self.replay = None
            await self._start(live_config())
        else:
            self.replay = ReplayRequest.model_validate_json(replay_json)
            await self._start(self._replay_config())

    def _replay_config(self) -> Config:
        """The same run as in the batch engine, only longer."""
        return self.replay.config(
            total_duration_s=Config().burst_start_s + LIVE_DURATION_S
        )

    async def _reset(self, seed: int) -> None:
        """Start over with the current settings; a replay goes back to how it was."""
        config = self._replay_config() if self.replay else self.run.config
        await self._start(replace(config, seed=seed))

    async def _start(self, config: Config) -> None:
        self.run = await asyncio.to_thread(LiveRun, config)
        self.mode = "ready"
        self._steps_left = 0
        settings = self._settings()
        await self.send("start", **settings, tick=self.run.tick())

    async def tick(self) -> None:
        policy = self.run.config.policy
        # Retry storms can take a while to simulate; keep the event loop free.
        tick = await asyncio.to_thread(self.run.step)
        self._next_tick = max(
            self._next_tick + TICK_S / self._speed, self._clock() - MAX_LAG_S
        )
        self._steps_left = max(0, self._steps_left - 1)
        await self.send("tick", **tick)
        if self.run.finished:
            self.mode = "finished"
            self._steps_left = 0
        if self.run.finished or self.run.config.policy != policy:
            await self._send_state()

    async def apply(self, command: Command) -> None:
        """Carry out a command and answer it, also when there was nothing to do."""
        match command:
            case InjectBurst():
                self.run.inject_burst(command.fraction, command.duration)
            case SetPolicy():
                self.run.set_policy(command.name)
            case SetToggle():
                self.run.set_toggle(command.name, command.value)
            case SetSpeed():
                self._speed = command.speed
                self._next_tick = self._clock()
            case Play() if self.mode in ("ready", "paused"):
                self.mode = "running"
                self._steps_left = 0
                self._next_tick = self._clock()
            case Pause():
                if self.mode == "running":
                    self.mode = "paused"
                self._steps_left = 0
            case Step() if self.mode != "finished":
                self.mode = "paused"
                # Simulated by the main loop, so the next command can interrupt it.
                self._steps_left += command.seconds
            case Reset():
                await self._reset(command.seed)
                return
        await self._send_state()


async def _next_message(
    inbox: asyncio.Queue[str], wait_s: float | None
) -> str | None:
    """Return the next message, or None after wait_s seconds (None = no limit)."""
    if not inbox.empty():
        return inbox.get_nowait()
    try:
        return await asyncio.wait_for(inbox.get(), wait_s)
    except TimeoutError:
        return None


@app.get("/api/results/{result_id}")
def get_result(result_id: str) -> Any:
    """Return results/<id>.json as is, or results/<id>.csv as a list of rows."""
    files = {
        p.stem: p for p in findings.RESULTS_DIR.iterdir() if p.suffix in (".json", ".csv")
    }
    path = files.get(result_id)
    if path is None:
        raise HTTPException(404, f"No result named {result_id!r}")
    if path.suffix == ".json":
        return json.loads(path.read_text(encoding="utf-8"))
    return findings.read_csv(path)


@app.get("/api/findings")
def get_findings() -> dict[str, Any]:
    """Return what the Findings page shows, counted from the saved results."""
    return findings.findings()


@app.post("/api/replay")
def replay(request: ReplayRequest) -> dict[str, Any]:
    """Re-run one experiment config and seed; deterministic, see D24."""
    try:
        sim = Simulation(request.config())
    except ValueError as err:
        raise HTTPException(422, str(err)) from err
    sim.run_until(sim.config.total_duration_s)
    return sim.result()
