"""Unit tests for Docker BuildKit log and OCI layer diagnostics analyzer."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from rbe_buildkit_doctor.buildkit import analyze_buildkit_file, analyze_buildkit_text
from rbe_buildkit_doctor.models import Severity

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_analyze_sample_buildkit_with_layers() -> None:
    report = analyze_buildkit_file(
        REPO_ROOT / "examples" / "sample_buildkit.log",
        layers_path=REPO_ROOT / "examples" / "sample_oci_layers.json",
        top_n=3,
    )

    # 6 steps in builder + 4 steps in runtime = 10 user steps
    assert report.total_steps == 10
    assert report.cached_steps == 4
    assert report.rebuilt_steps == 6
    assert report.failed_steps == 0
    assert report.cache_hit_rate_pct == pytest.approx(40.0)
    assert len(report.stage_summaries) == 2

    stages = {s.stage: s for s in report.stage_summaries}
    assert stages["builder"].cached_steps == 2
    assert stages["builder"].rebuilt_steps == 4
    assert stages["runtime"].cached_steps == 2
    assert stages["runtime"].rebuilt_steps == 2

    assert report.slowest_steps[0].step_id == 7
    assert report.slowest_steps[0].duration_s == pytest.approx(36.4)
    assert len(report.largest_layers) == 3
    assert report.largest_layers[0].size_bytes == 142606336
    assert report.total_image_size_bytes == 48234496 + 142606336 + 3145728

    rec_codes = {rec.code for rec in report.recommendations}
    assert "BK-001" in rec_codes  # COPY . . before uv sync
    assert "BK-002" in rec_codes  # 40% cache hit rate warning
    assert "BK-003" in rec_codes  # 36.4s slow uncached step
    assert "BK-004" in rec_codes  # 136 MiB bloated layer


def test_analyze_healthy_buildkit_log() -> None:
    log = """
#1 [internal] load build definition from Dockerfile
#1 DONE 0.0s
#2 [builder 1/4] FROM python:3.13-slim
#2 CACHED
#3 [builder 2/4] COPY pyproject.toml uv.lock ./
#3 CACHED
#4 [builder 3/4] RUN uv sync --frozen
#4 CACHED
#5 [builder 4/4] COPY src/ ./src/
#5 DONE 0.4s
"""
    report = analyze_buildkit_text(log)

    assert report.total_steps == 4
    assert report.cached_steps == 3
    assert report.cache_hit_rate_pct == pytest.approx(75.0)
    assert len(report.recommendations) == 1
    assert report.recommendations[0].code == "BK-000"
    assert report.recommendations[0].severity == Severity.INFO


def test_analyze_standalone_oci_layer_json() -> None:
    layers_payload = json.dumps(
        [
            {
                "Id": "sha256:aaaa111122223333",
                "Size": 150 * 1024 * 1024,
                "CreatedBy": "RUN apt-get install",
            },
            {
                "Id": "sha256:bbbb111122223333",
                "Size": 2 * 1024 * 1024,
                "CreatedBy": "COPY app /app",
            },
        ]
    )
    report = analyze_buildkit_text(layers_payload, source_file="layers.json")

    assert report.total_steps == 0
    assert report.total_image_size_bytes == 152 * 1024 * 1024
    assert report.largest_layers[0].digest == "sha256:aaaa111122223333"
    assert any(rec.code == "BK-004" for rec in report.recommendations)


def test_analyze_failed_buildkit_step() -> None:
    log = """
#4 [builder 1/2] FROM alpine:3.20
#4 CACHED
#5 [builder 2/2] RUN make test
#5 ERROR: process "/bin/sh -c make test" did not complete successfully: exit code: 2
"""
    report = analyze_buildkit_text(log)
    assert report.failed_steps == 1
    assert any(rec.code == "BK-005" for rec in report.recommendations)


def test_analyze_buildkit_invalid_inputs() -> None:
    with pytest.raises(ValueError, match="empty"):
        analyze_buildkit_text("")

    with pytest.raises(ValueError, match="No BuildKit steps found"):
        analyze_buildkit_text("plain text without buildkit step markers")
