"""Plain-NumPy fluid model for retry-amplification tipping-point prediction."""

import numpy as np


def attempt_rate(
    p: np.ndarray,
    utilization: float,
    max_retries: int,
    calls_per_task: int = 5,
    rpm_limit: int = 6000,
) -> np.ndarray:
    """Compute aggregate request attempt rate A(p) across p in (0, 1)."""
    cap = rpm_limit / 60.0
    lam = utilization * cap / calls_per_task
    a_p = sum(p**i for i in range(max_retries + 1))
    s_p = 1.0 - p ** (max_retries + 1)
    task_calls = sum(s_p**k for k in range(calls_per_task))
    return lam * a_p * task_calls


def predict_stuck(
    utilization: float,
    max_retries: int,
    calls_per_task: int = 5,
    rpm_limit: int = 6000,
) -> bool:
    """Return True if max_{p in (0,1)} A(p) >= C over a 999-point grid."""
    p = np.linspace(0.001, 0.999, 999)
    cap = rpm_limit / 60.0
    a_vals = attempt_rate(
        p,
        utilization=utilization,
        max_retries=max_retries,
        calls_per_task=calls_per_task,
        rpm_limit=rpm_limit,
    )
    return bool(np.max(a_vals) >= cap)
