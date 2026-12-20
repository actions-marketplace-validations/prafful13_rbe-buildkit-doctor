"""Unit tests for terminal, JSON, and Markdown reporters."""

from __future__ import annotations

import json
from pathlib import Path

from rbe_buildkit_doctor.bep import analyze_bep_file
from rbe_buildkit_doctor.buildkit import analyze_buildkit_file
from rbe_buildkit_doctor.reporter import (
    OutputFormat,
    check_thresholds,
    render_bep_report,
    render_buildkit_report,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_render_bep_all_formats() -> None:
    report = analyze_bep_file(REPO_ROOT / "examples" / "sample_bep.ndjson")

    term = render_bep_report(report, OutputFormat.TERMINAL)
    assert "=== RBE / Bazel BEP Diagnostics ===" in term
    assert "Cache Hit Rate:   50.0%" in term

    md = render_bep_report(report, OutputFormat.MARKDOWN)
    assert "## ⚠️ RBE / Bazel BEP Diagnostics Report" in md
    assert "| Remote Cache Hit Rate | **50.0%**" in md
    assert "RBE-001" in md

    parsed = json.loads(render_bep_report(report, OutputFormat.JSON))
    assert parsed["cache_hit_rate_pct"] == 50.0
    assert parsed["total_actions"] == 10


def test_render_buildkit_all_formats() -> None:
    report = analyze_buildkit_file(
        REPO_ROOT / "examples" / "sample_buildkit.log",
        layers_path=REPO_ROOT / "examples" / "sample_oci_layers.json",
    )

    term = render_buildkit_report(report, OutputFormat.TERMINAL)
    assert "=== Docker BuildKit Diagnostics ===" in term
    assert "Largest OCI Image Layers:" in term

    md = render_buildkit_report(report, OutputFormat.MARKDOWN)
    assert "## ⚠️ Docker BuildKit Diagnostics Report" in md
    assert "### Per-Stage Cache Breakdown" in md
    assert "### Largest OCI Image Layers" in md
    assert "BK-001" in md

    parsed = json.loads(render_buildkit_report(report, OutputFormat.JSON))
    assert parsed["cache_hit_rate_pct"] == 40.0
    assert len(parsed["largest_layers"]) == 3


def test_check_thresholds() -> None:
    assert check_thresholds(50.0, None) is True
    assert check_thresholds(75.0, 75.0) is True
    assert check_thresholds(80.0, 75.0) is True
    assert check_thresholds(74.9, 75.0) is False
