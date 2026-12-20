"""Unit tests for Bazel BEP / RBE diagnostics analyzer."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from rbe_buildkit_doctor.bep import analyze_bep_file, analyze_bep_text
from rbe_buildkit_doctor.models import Severity

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_analyze_sample_bep_file() -> None:
    report = analyze_bep_file(REPO_ROOT / "examples" / "sample_bep.ndjson", top_n=3)

    assert report.build_id == "7f3b9a12-4c8e-4e1a-9a3b-1234567890ab"
    assert report.command == "build"
    assert report.total_actions == 10
    assert report.cached_actions == 5
    assert report.remote_executed_actions == 3
    assert report.local_executed_actions == 2
    assert report.failed_actions == 0
    assert report.cache_hit_rate_pct == pytest.approx(50.0)
    assert report.total_build_duration_ms == pytest.approx(31450.0)
    assert len(report.slowest_actions) == 3
    assert report.slowest_actions[0].mnemonic == "CppLink"
    assert report.slowest_actions[0].target_label == "//services/checkout:checkout_server"

    rec_codes = {rec.code for rec in report.recommendations}
    assert "RBE-001" in rec_codes  # 50% cache hit rate warning
    assert "RBE-002" in rec_codes  # >25% queue time share
    assert "RBE-003" in rec_codes  # 20% local fallback
    assert "RBE-004" in rec_codes  # heavy uncached CppLink


def test_analyze_bep_json_array_and_healthy_profile() -> None:
    events = [
        {"started": {"uuid": "healthy-1", "command": "test", "startTimeMillis": 1000}},
        {
            "action": {
                "type": "PyTest",
                "label": "//app:unit_test",
                "strategy": "remote-cache",
                "cached": True,
                "timing": {"durationMs": 50, "queueTimeMs": 5, "executionTimeMs": 45},
            }
        },
        {
            "action": {
                "type": "PyTest",
                "label": "//app:integration_test",
                "strategy": "remote-cache",
                "cached": True,
                "timing": {"durationMs": 60, "queueTimeMs": 5, "executionTimeMs": 55},
            }
        },
        {"finished": {"overallSuccess": True, "finishTimeMillis": 2500}},
    ]
    report = analyze_bep_text(json.dumps(events), source_file="healthy.json")

    assert report.total_actions == 2
    assert report.cache_hit_rate_pct == pytest.approx(100.0)
    assert report.total_build_duration_ms == pytest.approx(1500.0)
    assert len(report.recommendations) == 1
    assert report.recommendations[0].code == "RBE-000"
    assert report.recommendations[0].severity == Severity.INFO


def test_analyze_bep_build_metrics_fallback_only() -> None:
    ndjson = "\n".join(
        [
            json.dumps({"started": {"uuid": "agg-1", "command": "build"}}),
            json.dumps(
                {
                    "buildMetrics": {
                        "timingMetrics": {"wallTimeInMs": 12000},
                        "actionSummary": {
                            "runnerCount": [
                                {"name": "remote cache hit", "count": 2},
                                {"name": "remote", "count": 8},
                            ],
                            "actionData": [
                                {
                                    "mnemonic": "Javac",
                                    "actionsExecuted": 10,
                                    "firstStartedMs": 1000,
                                    "lastEndedMs": 11000,
                                }
                            ],
                        },
                    }
                }
            ),
        ]
    )
    report = analyze_bep_text(ndjson)

    assert report.total_actions == 10
    assert report.cached_actions == 2
    assert report.remote_executed_actions == 8
    assert report.cache_hit_rate_pct == pytest.approx(20.0)
    assert report.total_build_duration_ms == pytest.approx(12000.0)
    assert "Javac" in report.mnemonic_breakdown
    assert any(
        rec.code == "RBE-001" and rec.severity == Severity.CRITICAL
        for rec in report.recommendations
    )


def test_analyze_bep_failed_action_detected() -> None:
    ndjson = json.dumps(
        {
            "action": {
                "type": "CppCompile",
                "label": "//broken:target",
                "strategy": "remote",
                "success": False,
                "exitCode": 1,
                "timing": {"durationMs": 500, "queueTimeMs": 50, "executionTimeMs": 450},
            }
        }
    )
    report = analyze_bep_text(ndjson)

    assert report.failed_actions == 1
    assert any(
        rec.code == "RBE-005" and rec.severity == Severity.CRITICAL
        for rec in report.recommendations
    )


def test_analyze_bep_invalid_inputs() -> None:
    with pytest.raises(ValueError, match="empty"):
        analyze_bep_text("   ")

    with pytest.raises(ValueError, match="Invalid JSON"):
        analyze_bep_text("{not valid json}\n")
