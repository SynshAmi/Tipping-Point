"""Unit tests for clock-agnostic retry policies."""

import ast
from pathlib import Path

import numpy as np
import pytest

from tippingpoint.policies import (
    BackoffJitter,
    Naive,
    NoRetry,
    SdkDefault,
    make_policy,
)


def test_policies_do_not_import_simpy_or_time() -> None:
    src = Path("tippingpoint/policies.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert "simpy" not in imported
    assert "time" not in imported


def test_no_retry_and_naive() -> None:
    nr = NoRetry()
    assert nr.next_delay(1, 0.0, 5.0) is None

    nv = Naive()
    assert nv.next_delay(1, 0.0, 5.0) == 0.0
    assert nv.next_delay(20, 10.0, None) == 0.0


def test_sdk_default() -> None:
    p = SdkDefault()
    assert p.next_delay(1, 0.0, 5.0) == 5.0
    assert p.next_delay(1, 0.0, None) == 0.5
    assert p.next_delay(2, 0.0, None) == 1.0
    assert p.next_delay(3, 0.0, 5.0) is None


def test_backoff_jitter_deterministic_and_bounded() -> None:
    rng1 = np.random.default_rng(7)
    rng2 = np.random.default_rng(7)
    p1 = BackoffJitter(rng=rng1)
    p2 = BackoffJitter(rng=rng2)

    for attempt in range(1, 6):
        d1 = p1.next_delay(attempt, 0.0, None)
        d2 = p2.next_delay(attempt, 0.0, None)
        assert d1 is not None and d1 == d2
        assert 0.0 <= d1 <= min(1.0 * (2 ** (attempt - 1)), 30.0)

    assert p1.next_delay(6, 0.0, 5.0) is None
    d_floor = BackoffJitter(rng=np.random.default_rng(7)).next_delay(1, 0.0, 5.0)
    assert d_floor is not None and d_floor >= 5.0


def test_make_policy_selection() -> None:
    rng = np.random.default_rng(1)
    assert isinstance(make_policy("no_retry", rng), NoRetry)
    assert isinstance(make_policy("naive", rng), Naive)
    assert isinstance(make_policy("sdk_default", rng), SdkDefault)
    assert isinstance(make_policy("backoff_jitter", rng), BackoffJitter)
    with pytest.raises(ValueError):
        make_policy("unknown", rng)
