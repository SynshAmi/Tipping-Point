"""Tests for the run and plot CLIs."""

from pathlib import Path

from tippingpoint.plot import main as plot_main
from tippingpoint.run import main as run_main


def test_run_and_plot_cli(tmp_path: Path) -> None:
    out_json = tmp_path / "sample.json"
    rc = run_main(
        [
            "--policy",
            "no_retry",
            "--burst-fraction",
            "0.2",
            "--burst-duration",
            "10",
            "--seed",
            "42",
            "--out",
            str(out_json),
        ]
    )
    assert rc == 0
    assert out_json.exists()

    rc_plot = plot_main([str(out_json)])
    assert rc_plot == 0
    assert out_json.with_suffix(".png").exists()
