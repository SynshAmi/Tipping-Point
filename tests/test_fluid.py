"""Unit tests for the fluid model."""

from tippingpoint.fluid import predict_stuck


def test_fluid_known_values() -> None:
    assert predict_stuck(utilization=0.4, max_retries=2) is False
    assert predict_stuck(utilization=0.8, max_retries=2) is True
