"""Unit tests for the rbe-doctor CLI entrypoint."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from rbe_buildkit_doctor.cli import main

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_cli_analyze_bep_json_and_threshold(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out_file = tmp_path / "bep.json"
    code = main(
        [
            "analyze-bep",
            str(REPO_ROOT / "examples" / "sample_bep.ndjson"),
            "--format",
            "json",
            "--min-cache-hit-rate",
            "45",
            "--output",
            str(out_file),
        ]
    )
    assert code == 0
    payload = json.loads(out_file.read_text(encoding="utf-8"))
    assert payload["cache_hit_rate_pct"] == 50.0

    # Threshold failure should return exit code 2
    fail_code = main(
        [
            "analyze-bep",
            str(REPO_ROOT / "examples" / "sample_bep.ndjson"),
            "--min-cache-hit-rate",
            "80",
        ]
    )
    assert fail_code == 2
    captured = capsys.readouterr()
    assert "Threshold failed" in captured.err


def test_cli_analyze_buildkit_markdown_and_threshold(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(
        [
            "analyze-buildkit",
            str(REPO_ROOT / "examples" / "sample_buildkit.log"),
            "--layers",
            str(REPO_ROOT / "examples" / "sample_oci_layers.json"),
            "--format",
            "markdown",
            "--min-cache-hit-rate",
            "40",
        ]
    )
    assert code == 0
    captured = capsys.readouterr()
    assert "Docker BuildKit Diagnostics Report" in captured.out
    assert "BK-001" in captured.out

    fail_code = main(
        [
            "analyze-buildkit",
            str(REPO_ROOT / "examples" / "sample_buildkit.log"),
            "--min-cache-hit-rate",
            "60",
        ]
    )
    assert fail_code == 2


def test_cli_missing_file_returns_error(capsys: pytest.CaptureFixture[str]) -> None:
    code = main(["analyze-bep", "/nonexistent/path/bep.ndjson"])
    assert code == 1
    captured = capsys.readouterr()
    assert "Error:" in captured.err
