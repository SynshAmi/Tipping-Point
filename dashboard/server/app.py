"""Dashboard API: live simulation over WebSocket, saved results, and replay."""

import asyncio
import csv
import json
from dataclasses import replace
from pathlib import Path
from typing import Annotated, Any, Literal

import anyio
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from dashboard.server.live import LiveRun, live_config
from tippingpoint.config import Config
from tippingpoint.engine import Simulation

RESULTS_DIR = Path(__file__).parents[2] / "results"
# Wall-clock seconds per simulated second at speed 1.
TICK_S = 1.0
DEFAULT_SPEED = 5
# How far pacing may fall behind before it stops trying to catch up.
MAX_LAG_S = 1.0

app = FastAPI(title="Tipping Point")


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


class SetPaused(_Request):
    type: Literal["set_paused"]
    paused: bool


class Step(_Request):
    type: Literal["step"]
    seconds: Literal[1, 5]


class Reset(_Request):
    type: Literal["reset"]
    seed: int = Field(ge=0)


Command = Annotated[
    InjectBurst | SetPolicy | SetToggle | SetSpeed | SetPaused | Step | Reset,
    Field(discriminator="type"),
]
_commands: TypeAdapter[Command] = TypeAdapter(Command)


class ReplayRequest(_Request):
    """Config fields the experiments vary; anything left out uses Config defaults."""

    seed: int = Field(ge=0)
    policy: str | None = None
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


@app.websocket("/ws/live")
async def live(ws: WebSocket) -> None:
    """Stream a paced live run and apply the client's controls."""
    await ws.accept()
    inbox: asyncio.Queue[str] = asyncio.Queue()
    try:
        async with anyio.create_task_group() as tasks:
            tasks.start_soon(_receive, ws, inbox)
            tasks.start_soon(_simulate, ws, inbox)
    except* WebSocketDisconnect:
        pass


async def _receive(ws: WebSocket, inbox: asyncio.Queue[str]) -> None:
    while True:
        inbox.put_nowait(await ws.receive_text())


async def _simulate(ws: WebSocket, inbox: asyncio.Queue[str]) -> None:
    """Alternate between ticks and controls, so controls never land mid-tick."""
    clock = asyncio.get_running_loop().time
    speed = DEFAULT_SPEED
    paused = False
    run = await _start(ws, live_config(), speed)
    next_tick = clock()
    while True:
        wait_s = None if run.finished or paused else max(0.0, next_tick - clock())
        raw = await _next_message(inbox, wait_s)
        if raw is None:
            await _tick(ws, run)
            next_tick = max(next_tick + TICK_S / speed, clock() - MAX_LAG_S)
            continue
        try:
            command = _commands.validate_json(raw)
            match command:
                case InjectBurst():
                    run.inject_burst(command.fraction, command.duration)
                case SetPolicy():
                    run.set_policy(command.name)
                case SetToggle():
                    run.set_toggle(command.name, command.value)
                case SetSpeed():
                    speed = command.speed
                    next_tick = clock()
                case SetPaused():
                    paused = command.paused
                    next_tick = clock()
                case Step():
                    for _ in range(command.seconds):
                        if not run.finished:
                            await _tick(ws, run)
                    next_tick = clock()
                case Reset():
                    paused = False
                    run = await _start(
                        ws, replace(run.config, seed=command.seed), speed
                    )
                    next_tick = clock()
        except ValidationError as err:
            message = "; ".join(e["msg"] for e in err.errors())
            await ws.send_json({"type": "error", "message": message})
        except ValueError as err:
            await ws.send_json({"type": "error", "message": str(err)})


async def _start(ws: WebSocket, config: Config, speed: int) -> LiveRun:
    """Start a run and send warmup and baseline at once, without pacing."""
    run = LiveRun(config)
    await ws.send_json({"type": "start", "speed": speed, **run.describe()})
    while run.warming_up:
        await _tick(ws, run)
    return run


async def _tick(ws: WebSocket, run: LiveRun) -> None:
    # Retry storms can take a while to simulate; keep the event loop free.
    tick = await asyncio.to_thread(run.step)
    await ws.send_json({"type": "tick", **tick})
    if run.finished:
        await ws.send_json({"type": "end"})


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
        p.stem: p for p in RESULTS_DIR.iterdir() if p.suffix in (".json", ".csv")
    }
    path = files.get(result_id)
    if path is None:
        raise HTTPException(404, f"No result named {result_id!r}")
    if path.suffix == ".json":
        return json.loads(path.read_text(encoding="utf-8"))
    with path.open(newline="", encoding="utf-8") as f:
        return [
            {key: _parse_cell(cell) for key, cell in row.items()}
            for row in csv.DictReader(f)
        ]


def _parse_cell(cell: str) -> str | float | bool | None:
    if cell == "":
        return None
    if cell in ("True", "False"):
        return cell == "True"
    try:
        return float(cell)
    except ValueError:
        return cell


@app.post("/api/replay")
def replay(request: ReplayRequest) -> dict[str, Any]:
    """Re-run one experiment config and seed; deterministic, see D24."""
    try:
        sim = Simulation(Config(**request.model_dump(exclude_none=True)))
    except ValueError as err:
        raise HTTPException(422, str(err)) from err
    sim.run_until(sim.config.total_duration_s)
    return sim.result()
