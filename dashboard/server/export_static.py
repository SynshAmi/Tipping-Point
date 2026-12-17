"""Export Findings and CLI example data to static JSON for frontend hosting."""

import json
from pathlib import Path

from dashboard.server.findings import findings
from tippingpoint.analyze import analyze_setup, load_setup, render_markdown

STATIC_DIR = Path(__file__).parents[1] / "web" / "public" / "static"


def export_all() -> None:
    STATIC_DIR.mkdir(parents=True, exist_ok=True)
    (STATIC_DIR / "findings.json").write_text(
        json.dumps(findings()), encoding="utf-8"
    )
    setup_path = Path(__file__).parents[2] / "examples" / "default_setup.yaml"
    report = analyze_setup(load_setup(setup_path))
    (STATIC_DIR / "cli-example.json").write_text(
        json.dumps(
            {
                "setup_yaml": setup_path.read_text(encoding="utf-8"),
                "report": report,
                "markdown": render_markdown(report),
            },
            indent=2,
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    export_all()
    print(f"Exported static JSON to {STATIC_DIR}")
