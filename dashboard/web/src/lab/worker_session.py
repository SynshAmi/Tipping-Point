"""Browser Web Worker session using live.LiveRun (no FastAPI/pydantic).

The web app always runs this one, also in local dev. It adds set_provider and the
limiter fields in replays, which dashboard/server/app.py does not have.
"""

from dataclasses import replace
import json
from typing import Any

import numpy as np

from live import LIVE_DURATION_S, PROVIDER_PRESETS, LiveRun, live_config
from tippingpoint.config import Config
from tippingpoint.policies import make_policy

DEFAULT_SPEED = 5

_REPLAY_FIELDS = {
    "seed",
    "policy",
    "policy_switch_at",
    "max_retries",
    "baseline_utilization",
    "bucket_capacity_s",
    "limiter",
    "window_s",
    "reject_cost",
    "debt_floor_s",
    "retry_after_s",
    "retry_after_jitter_s",
    "burst_enabled",
    "burst_capacity_fraction",
    "burst_duration_s",
    "failed_costs_quota",
    "failed_costs_tokens",
    "context_inflation",
    "error_context_tokens",
    "key_cooldown",
}


def _check_policy(name: Any) -> str:
    if not isinstance(name, str):
        raise ValueError("Policy name must be a string")
    make_policy(name, np.random.default_rng())
    return name


def _validate_replay(raw_json: str) -> dict[str, Any]:
    data = json.loads(raw_json)
    if not isinstance(data, dict):
        raise ValueError("Replay must be a JSON object")
    extra = set(data) - _REPLAY_FIELDS
    if extra:
        raise ValueError(f"Extra inputs are not permitted: {', '.join(sorted(extra))}")
    seed = data.get("seed")
    if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
        raise ValueError("seed must be an integer >= 0")

    cleaned: dict[str, Any] = {"seed": seed}
    if "policy" in data and data["policy"] is not None:
        cleaned["policy"] = _check_policy(data["policy"])
    if "policy_switch_at" in data and data["policy_switch_at"] is not None:
        sw = data["policy_switch_at"]
        if not isinstance(sw, (list, tuple)) or len(sw) != 2:
            raise ValueError("policy_switch_at must be [time, policy]")
        t_sw, p_sw = sw
        if isinstance(t_sw, bool) or not isinstance(t_sw, int):
            raise ValueError("policy_switch_at time must be an int")
        cleaned["policy_switch_at"] = (t_sw, _check_policy(p_sw))

    for key in (
        "max_retries",
        "baseline_utilization",
        "bucket_capacity_s",
        "limiter",
        "window_s",
        "reject_cost",
        "debt_floor_s",
        "retry_after_s",
        "retry_after_jitter_s",
        "burst_enabled",
        "burst_capacity_fraction",
        "burst_duration_s",
        "failed_costs_quota",
        "failed_costs_tokens",
        "context_inflation",
        "error_context_tokens",
        "key_cooldown",
    ):
        if key in data and data[key] is not None:
            cleaned[key] = data[key]
    # Here null means something: the provider sends no Retry-After header.
    if "retry_after_s" in data:
        cleaned["retry_after_s"] = data["retry_after_s"]
    return cleaned


class WorkerSession:
    """Follows the dashboard.server.app._Session protocol, plus set_provider."""

    def __init__(self) -> None:
        self.speed: int = DEFAULT_SPEED
        self.mode: str = "ready"
        self.steps_left: int = 0
        self.replay: dict[str, Any] | None = None
        self.run: LiveRun = LiveRun(live_config())

    def _msg(self, kind: str, **content: Any) -> dict[str, Any]:
        return {"type": kind, "mode": self.mode, "t": self.run.t, **content}

    def _settings(self) -> dict[str, Any]:
        return {"speed": self.speed, "replay": self.replay, **self.run.describe()}

    def _replay_config(self) -> Config:
        assert self.replay is not None
        return Config(
            **self.replay,
            total_duration_s=Config().burst_start_s + LIVE_DURATION_S,
        )

    def _start(self, config: Config) -> list[dict[str, Any]]:
        self.run = LiveRun(config)
        self.mode = "ready"
        self.steps_left = 0
        return [self._msg("start", **self._settings(), tick=self.run.tick())]

    def load(self, replay_json: str | None) -> str:
        if not replay_json or not isinstance(replay_json, str):
            self.replay = None
            return json.dumps(self._start(live_config()))
        try:
            self.replay = _validate_replay(replay_json)
            return json.dumps(self._start(self._replay_config()))
        except Exception as err:
            self.replay = None
            msgs = self._start(live_config())
            msgs.append(self._msg("error", message=f"Replay not loaded. {err}"))
            return json.dumps(msgs)

    def step_one(self) -> str:
        policy = self.run.config.policy
        tick = self.run.step()
        self.steps_left = max(0, self.steps_left - 1)
        msgs = [self._msg("tick", **tick)]
        if self.run.finished:
            self.mode = "finished"
            self.steps_left = 0
        if self.run.finished or self.run.config.policy != policy:
            msgs.append(self._msg("state", **self._settings()))
        return json.dumps(msgs)

    def apply(self, raw_json: str) -> str:
        try:
            cmd = json.loads(raw_json)
            kind = cmd.get("type")
            if kind == "inject_burst":
                self.run.inject_burst(float(cmd["fraction"]), float(cmd["duration"]))
            elif kind == "set_policy":
                self.run.set_policy(str(cmd["name"]))
            elif kind == "set_toggle":
                self.run.set_toggle(str(cmd["name"]), bool(cmd["value"]))
            elif kind == "set_provider":
                preset = str(cmd["preset"])
                if preset not in PROVIDER_PRESETS:
                    raise ValueError(f"Unknown provider preset: {preset!r}")
                cfg = replace(self.run.config, **PROVIDER_PRESETS[preset])
                return json.dumps(self._start(cfg))
            elif kind == "set_speed":
                spd = int(cmd["speed"])
                if spd not in (1, 5, 20):
                    raise ValueError(f"Unsupported speed: {spd}")
                self.speed = spd
            elif kind == "play":
                if self.mode in ("ready", "paused"):
                    self.mode = "running"
                    self.steps_left = 0
            elif kind == "pause":
                if self.mode == "running":
                    self.mode = "paused"
                self.steps_left = 0
            elif kind == "step":
                if self.mode != "finished":
                    self.mode = "paused"
                    self.steps_left += int(cmd["seconds"])
            elif kind == "reset":
                seed = int(cmd["seed"])
                if seed < 0:
                    raise ValueError("seed must be >= 0")
                cfg = self._replay_config() if self.replay else self.run.config
                return json.dumps(self._start(replace(cfg, seed=seed)))
            elif kind == "sync":
                pass
            else:
                raise ValueError(f"Unknown command: {kind!r}")
            return json.dumps([self._msg("state", **self._settings())])
        except Exception as err:
            return json.dumps([self._msg("error", message=str(err))])


_SESSION: WorkerSession | None = None


def init_session(replay_json: str | None) -> str:
    global _SESSION
    _SESSION = WorkerSession()
    return _SESSION.load(replay_json)


def handle_command(raw_json: str) -> str:
    assert _SESSION is not None
    return _SESSION.apply(raw_json)


def step_one() -> str:
    assert _SESSION is not None
    return _SESSION.step_one()


def session_status() -> str:
    assert _SESSION is not None
    return json.dumps(
        {
            "mode": _SESSION.mode,
            "speed": _SESSION.speed,
            "steps_left": _SESSION.steps_left,
        }
    )
