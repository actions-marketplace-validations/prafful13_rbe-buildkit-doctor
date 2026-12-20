"""Bazel Build Event Protocol (BEP) & Remote Build Execution (RBE) diagnostics analyzer."""

from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from rbe_buildkit_doctor.models import ActionMetric, BepReport, Recommendation, Severity

_CACHE_RUNNER_MARKERS = ("cache", "remote-cache", "remote cache", "disk cache")
_REMOTE_RUNNER_MARKERS = ("remote", "rbe")
_LOCAL_RUNNER_MARKERS = ("local", "sandbox", "worker", "processwrapper")

_LARGE_OUTPUT_THRESHOLD_BYTES = 50 * 1024 * 1024  # 50 MiB
_SLOW_UNCACHED_ACTION_MS = 10_000.0


def _as_float(value: Any, default: float = 0.0) -> float:
    if value is None:
        return default
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _as_int(value: Any, default: int = 0) -> int:
    if value is None:
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _classify_runner(runner_name: str, cached_flag: bool = False) -> str:
    lowered = runner_name.strip().lower()
    if cached_flag or any(marker in lowered for marker in _CACHE_RUNNER_MARKERS):
        return "remote-cache"
    if any(marker in lowered for marker in _REMOTE_RUNNER_MARKERS):
        return "remote"
    if any(marker in lowered for marker in _LOCAL_RUNNER_MARKERS):
        return "local"
    return "unknown"


def _parse_bep_events(text: str) -> list[dict[str, Any]]:
    stripped = text.strip()
    if not stripped:
        raise ValueError("BEP input is empty.")

    # Support either a JSON array or newline-delimited JSON (NDJSON).
    if stripped.startswith("["):
        parsed = json.loads(stripped)
        if not isinstance(parsed, list):
            raise ValueError("Expected a JSON array of BEP events.")
        return [item for item in parsed if isinstance(item, dict)]

    events: list[dict[str, Any]] = []
    for line_no, raw_line in enumerate(stripped.splitlines(), start=1):
        line = raw_line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON on BEP line {line_no}: {exc.msg}") from exc
        if isinstance(event, dict):
            events.append(event)

    if not events:
        raise ValueError("No valid BEP JSON events found.")
    return events


def _extract_action_metric(event: dict[str, Any]) -> ActionMetric | None:
    action = event.get("action")
    if not isinstance(action, dict):
        return None

    event_id = event.get("id", {})
    action_id = event_id.get("actionCompleted", {}) if isinstance(event_id, dict) else {}

    mnemonic = str(
        action.get("type")
        or action.get("mnemonic")
        or action_id.get("mnemonic")
        or "UnknownAction"
    )
    target_label = str(
        action.get("label")
        or action_id.get("label")
        or action_id.get("primaryOutput")
        or "unknown"
    )

    timing = action.get("timing") or action.get("executionMetrics") or {}
    if not isinstance(timing, dict):
        timing = {}

    queue_ms = _as_float(
        timing.get("queueTimeMs")
        if "queueTimeMs" in timing
        else timing.get("workerQueueMs", action.get("queueTimeMs", 0.0))
    )
    execution_ms = _as_float(
        timing.get("executionTimeMs")
        if "executionTimeMs" in timing
        else action.get("executionTimeMs", 0.0)
    )
    duration_ms = _as_float(
        timing.get("durationMs")
        if "durationMs" in timing
        else timing.get("wallTimeMs", action.get("durationMs", 0.0))
    )
    if duration_ms <= 0.0 and (queue_ms > 0.0 or execution_ms > 0.0):
        duration_ms = queue_ms + execution_ms
    elif execution_ms <= 0.0 and duration_ms > queue_ms:
        execution_ms = duration_ms - queue_ms

    runner_raw = str(action.get("strategy") or action.get("runner") or "")
    cached_flag = bool(action.get("cached", False))
    runner = _classify_runner(runner_raw, cached_flag=cached_flag)
    cached = runner == "remote-cache"

    success = action.get("success", True)
    exit_code = _as_int(action.get("exitCode", 0 if success else 1))
    output_bytes = _as_int(
        timing.get("outputBytes")
        if "outputBytes" in timing
        else action.get("outputBytes", 0)
    )

    return ActionMetric(
        mnemonic=mnemonic,
        target_label=target_label,
        duration_ms=duration_ms,
        queue_ms=queue_ms,
        execution_ms=execution_ms,
        cached=cached,
        runner=runner,
        exit_code=exit_code,
        output_bytes=output_bytes,
    )


def _generate_bep_recommendations(
    *,
    total_actions: int,
    cached_actions: int,
    remote_executed_actions: int,
    local_executed_actions: int,
    failed_actions: int,
    cache_hit_rate_pct: float,
    queue_time_share_pct: float,
    slowest_actions: list[ActionMetric],
) -> list[Recommendation]:
    recommendations: list[Recommendation] = []

    if failed_actions > 0:
        recommendations.append(
            Recommendation(
                code="RBE-005",
                severity=Severity.CRITICAL,
                title=f"{failed_actions} build action(s) failed",
                detail="One or more Bazel actions exited with a non-zero status code.",
                suggestion=(
                    "Inspect the failing target logs first; failed actions cannot populate "
                    "the remote cache and short-circuit downstream targets."
                ),
            )
        )

    if total_actions > 0:
        if cache_hit_rate_pct < 40.0:
            recommendations.append(
                Recommendation(
                    code="RBE-001",
                    severity=Severity.CRITICAL,
                    title=f"Critical remote cache miss rate ({cache_hit_rate_pct:.1f}% hit rate)",
                    detail=(
                        f"Only {cached_actions}/{total_actions} actions hit the remote cache, "
                        "driving excessive re-execution."
                    ),
                    suggestion=(
                        "Audit nondeterministic inputs (timestamps, absolute host paths, "
                        "unpinned toolchains) and ensure --remote_accept_cached=true with "
                        "consistent --action_env / --repo_env flags across CI runners."
                    ),
                )
            )
        elif cache_hit_rate_pct < 70.0:
            recommendations.append(
                Recommendation(
                    code="RBE-001",
                    severity=Severity.WARNING,
                    title=f"Moderate remote cache hit rate ({cache_hit_rate_pct:.1f}%)",
                    detail=(
                        f"{cached_actions}/{total_actions} actions hit the remote cache, "
                        "leaving significant latency on the table."
                    ),
                    suggestion=(
                        "Pin toolchain/container digests, check for volatile stamped inputs, "
                        "and inspect the lowest-hit mnemonics in the breakdown."
                    ),
                )
            )

    if queue_time_share_pct >= 25.0:
        recommendations.append(
            Recommendation(
                code="RBE-002",
                severity=Severity.WARNING if queue_time_share_pct < 45.0 else Severity.CRITICAL,
                title=f"RBE worker queue saturation ({queue_time_share_pct:.1f}% of action time)",
                detail=(
                    "Actions are spending a high share of wall time waiting in the remote "
                    "scheduler queue rather than executing."
                ),
                suggestion=(
                    "Increase RBE worker pool autoscaling headroom, separate heavy link/test "
                    "exec_properties into dedicated pools, or tune --jobs for CI concurrency."
                ),
            )
        )

    if total_actions > 0 and (remote_executed_actions > 0 or cached_actions > 0):
        local_share_pct = (local_executed_actions / total_actions) * 100.0
        if local_share_pct >= 20.0:
            recommendations.append(
                Recommendation(
                    code="RBE-003",
                    severity=Severity.WARNING,
                    title=f"High local execution fallback ({local_share_pct:.1f}% local actions)",
                    detail=(
                        f"{local_executed_actions}/{total_actions} actions ran locally instead "
                        "of on RBE workers, creating CI host bottlenecks and missed cache sharing."
                    ),
                    suggestion=(
                        "Remove unnecessary tags=['local', 'no-remote'] and verify target "
                        "exec_compatible_with / toolchain platform constraints."
                    ),
                )
            )

    slow_or_large = [
        action
        for action in slowest_actions
        if not action.cached
        and (
            action.duration_ms >= _SLOW_UNCACHED_ACTION_MS
            or action.output_bytes >= _LARGE_OUTPUT_THRESHOLD_BYTES
        )
    ]
    if slow_or_large:
        top_culprit = slow_or_large[0]
        recommendations.append(
            Recommendation(
                code="RBE-004",
                severity=Severity.WARNING,
                title=f"Heavy uncached critical-path action ({top_culprit.mnemonic})",
                detail=(
                    f"{top_culprit.target_label} took {top_culprit.duration_ms:.0f} ms "
                    f"(output: {top_culprit.output_bytes / (1024 * 1024):.1f} MiB) without "
                    "a cache hit."
                ),
                suggestion=(
                    "Split coarse-grained targets to improve parallelism and incremental "
                    "caching, and enable Build without the Bytes (--remote_download_toplevel)."
                ),
            )
        )

    if not recommendations:
        recommendations.append(
            Recommendation(
                code="RBE-000",
                severity=Severity.INFO,
                title="Healthy RBE build profile",
                detail=(
                    f"Remote cache hit rate is {cache_hit_rate_pct:.1f}% with low queue "
                    "contention and no failed actions."
                ),
                suggestion="No immediate RBE tuning required; continue tracking trend regressions.",
            )
        )

    return recommendations


def analyze_bep_text(
    text: str,
    *,
    source_file: str = "<stdin>",
    top_n: int = 5,
) -> BepReport:
    """Parse and analyze a Bazel BEP NDJSON/JSON payload."""
    events = _parse_bep_events(text)

    build_id: str | None = None
    command: str | None = None
    start_ms: float | None = None
    finish_ms: float | None = None
    wall_time_ms: float | None = None

    actions: list[ActionMetric] = []
    runner_counts: dict[str, int] = defaultdict(int)
    metrics_mnemonic_data: list[dict[str, Any]] = []

    for event in events:
        if "started" in event and isinstance(event["started"], dict):
            started = event["started"]
            build_id = started.get("uuid") or build_id
            command = started.get("command") or command
            if "startTimeMillis" in started:
                start_ms = _as_float(started["startTimeMillis"])

        if "finished" in event and isinstance(event["finished"], dict):
            finished = event["finished"]
            if "finishTimeMillis" in finished:
                finish_ms = _as_float(finished["finishTimeMillis"])

        action_metric = _extract_action_metric(event)
        if action_metric is not None:
            actions.append(action_metric)

        if "buildMetrics" in event and isinstance(event["buildMetrics"], dict):
            build_metrics = event["buildMetrics"]
            timing_metrics = build_metrics.get("timingMetrics")
            if isinstance(timing_metrics, dict) and "wallTimeInMs" in timing_metrics:
                wall_time_ms = _as_float(timing_metrics["wallTimeInMs"])

            action_summary = build_metrics.get("actionSummary")
            if isinstance(action_summary, dict):
                for runner_entry in action_summary.get("runnerCount", []):
                    if not isinstance(runner_entry, dict):
                        continue
                    bucket = _classify_runner(str(runner_entry.get("name", "")))
                    runner_counts[bucket] += _as_int(runner_entry.get("count", 0))
                for mnemonic_entry in action_summary.get("actionData", []):
                    if isinstance(mnemonic_entry, dict):
                        metrics_mnemonic_data.append(mnemonic_entry)

    if actions:
        total_actions = len(actions)
        cached_actions = sum(1 for a in actions if a.cached)
        remote_executed_actions = sum(1 for a in actions if a.runner == "remote")
        local_executed_actions = sum(1 for a in actions if a.runner == "local")
        failed_actions = sum(1 for a in actions if a.exit_code != 0)
    else:
        cached_actions = runner_counts.get("remote-cache", 0)
        remote_executed_actions = runner_counts.get("remote", 0)
        local_executed_actions = runner_counts.get("local", 0)
        total_actions = sum(runner_counts.values())
        failed_actions = 0

    cache_hit_rate_pct = (cached_actions / total_actions * 100.0) if total_actions > 0 else 0.0

    total_queue_time_ms = sum(a.queue_ms for a in actions)
    total_execution_time_ms = sum(a.execution_ms for a in actions)
    total_action_time_ms = total_queue_time_ms + total_execution_time_ms
    queue_time_share_pct = (
        (total_queue_time_ms / total_action_time_ms * 100.0) if total_action_time_ms > 0.0 else 0.0
    )

    if wall_time_ms is not None and wall_time_ms > 0.0:
        total_build_duration_ms = wall_time_ms
    elif start_ms is not None and finish_ms is not None and finish_ms >= start_ms:
        total_build_duration_ms = finish_ms - start_ms
    else:
        total_build_duration_ms = sum(a.duration_ms for a in actions)

    slowest_actions = sorted(actions, key=lambda a: a.duration_ms, reverse=True)[: max(top_n, 1)]

    mnemonic_breakdown: dict[str, dict[str, int | float]] = {}
    if actions:
        grouped: dict[str, list[ActionMetric]] = defaultdict(list)
        for action in actions:
            grouped[action.mnemonic].append(action)
        for mnemonic, items in sorted(
            grouped.items(),
            key=lambda kv: sum(i.duration_ms for i in kv[1]),
            reverse=True,
        ):
            m_total = len(items)
            m_cached = sum(1 for i in items if i.cached)
            mnemonic_breakdown[mnemonic] = {
                "total": m_total,
                "cached": m_cached,
                "cache_hit_rate_pct": round((m_cached / m_total * 100.0) if m_total else 0.0, 2),
                "total_duration_ms": round(sum(i.duration_ms for i in items), 2),
            }
    elif metrics_mnemonic_data:
        for entry in metrics_mnemonic_data:
            mnemonic = str(entry.get("mnemonic", "UnknownAction"))
            count = _as_int(entry.get("actionsExecuted", 0))
            first_ms = _as_float(entry.get("firstStartedMs", 0.0))
            last_ms = _as_float(entry.get("lastEndedMs", 0.0))
            mnemonic_breakdown[mnemonic] = {
                "total": count,
                "cached": 0,
                "cache_hit_rate_pct": 0.0,
                "total_duration_ms": round(max(last_ms - first_ms, 0.0), 2),
            }

    recommendations = _generate_bep_recommendations(
        total_actions=total_actions,
        cached_actions=cached_actions,
        remote_executed_actions=remote_executed_actions,
        local_executed_actions=local_executed_actions,
        failed_actions=failed_actions,
        cache_hit_rate_pct=cache_hit_rate_pct,
        queue_time_share_pct=queue_time_share_pct,
        slowest_actions=slowest_actions,
    )

    return BepReport(
        source_file=source_file,
        build_id=build_id,
        command=command,
        total_actions=total_actions,
        cached_actions=cached_actions,
        remote_executed_actions=remote_executed_actions,
        local_executed_actions=local_executed_actions,
        failed_actions=failed_actions,
        cache_hit_rate_pct=cache_hit_rate_pct,
        total_build_duration_ms=total_build_duration_ms,
        total_queue_time_ms=total_queue_time_ms,
        total_execution_time_ms=total_execution_time_ms,
        queue_time_share_pct=queue_time_share_pct,
        slowest_actions=slowest_actions,
        mnemonic_breakdown=mnemonic_breakdown,
        recommendations=recommendations,
    )


def analyze_bep_file(path: str | Path, *, top_n: int = 5) -> BepReport:
    """Read and analyze a Bazel BEP NDJSON/JSON file from disk."""
    file_path = Path(path)
    text = file_path.read_text(encoding="utf-8")
    return analyze_bep_text(text, source_file=str(file_path), top_n=top_n)
