"""Tests for the tippingpoint.analyze CLI and report generation."""

import subprocess
import sys
import time
from pathlib import Path

from tippingpoint.analyze import analyze_setup, load_setup


def test_analyze_cli_runs_fast_and_matches_sweep(tmp_path: Path) -> None:
    out_md = tmp_path / "report.md"
    t0 = time.monotonic()
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "tippingpoint.analyze",
            "examples/default_setup.yaml",
            "--out",
            str(out_md),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    elapsed = time.monotonic() - t0
    assert elapsed < 120.0, f"analyze took {elapsed:.1f}s (>= 120s)"
    assert out_md.exists()
    out_json = out_md.with_suffix(".json")
    assert out_json.exists()

    md = out_md.read_text(encoding="utf-8")
    assert "## 1. Tipping point" in md
    assert "## 2. Model bracket" in md
    assert "## 3. Recommendation" in md
    assert "## 4. Validation note & limitations" in md
    assert "0/25" in md

    # Verify deterministic numbers match analyze_setup directly.
    import json

    data = json.loads(out_json.read_text(encoding="utf-8"))
    direct = analyze_setup(load_setup("examples/default_setup.yaml"))
    assert data["tipping_point"] == direct["tipping_point"]
    assert data["recommendation"] == direct["recommendation"]
    assert data["model_bracket"] == direct["model_bracket"]
    assert f"Wrote {out_md}" in proc.stdout
