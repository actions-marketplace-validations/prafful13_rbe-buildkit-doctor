"""Typed data models for RBE/BEP and BuildKit diagnostic reports."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import StrEnum
from typing import Any


class Severity(StrEnum):
    """Severity level for diagnostic recommendations."""

    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


@dataclass(frozen=True, slots=True)
class Recommendation:
    """Actionable build optimization recommendation."""

    code: str
    severity: Severity
    title: str
    detail: str
    suggestion: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "severity": self.severity.value,
            "title": self.title,
            "detail": self.detail,
            "suggestion": self.suggestion,
        }


@dataclass(frozen=True, slots=True)
class ActionMetric:
    """Timing and execution metadata for a single Bazel build action."""

    mnemonic: str
    target_label: str
    duration_ms: float
    queue_ms: float
    execution_ms: float
    cached: bool
    runner: str
    exit_code: int = 0
    output_bytes: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class BepReport:
    """Aggregated diagnostics report for a Bazel Build Event Protocol (BEP) log."""

    source_file: str
    build_id: str | None
    command: str | None
    total_actions: int
    cached_actions: int
    remote_executed_actions: int
    local_executed_actions: int
    failed_actions: int
    cache_hit_rate_pct: float
    total_build_duration_ms: float
    total_queue_time_ms: float
    total_execution_time_ms: float
    queue_time_share_pct: float
    slowest_actions: list[ActionMetric] = field(default_factory=list)
    mnemonic_breakdown: dict[str, dict[str, int | float]] = field(default_factory=dict)
    recommendations: list[Recommendation] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_file": self.source_file,
            "build_id": self.build_id,
            "command": self.command,
            "total_actions": self.total_actions,
            "cached_actions": self.cached_actions,
            "remote_executed_actions": self.remote_executed_actions,
            "local_executed_actions": self.local_executed_actions,
            "failed_actions": self.failed_actions,
            "cache_hit_rate_pct": round(self.cache_hit_rate_pct, 2),
            "total_build_duration_ms": round(self.total_build_duration_ms, 2),
            "total_queue_time_ms": round(self.total_queue_time_ms, 2),
            "total_execution_time_ms": round(self.total_execution_time_ms, 2),
            "queue_time_share_pct": round(self.queue_time_share_pct, 2),
            "slowest_actions": [action.to_dict() for action in self.slowest_actions],
            "mnemonic_breakdown": self.mnemonic_breakdown,
            "recommendations": [rec.to_dict() for rec in self.recommendations],
        }


@dataclass(frozen=True, slots=True)
class BuildKitStep:
    """Parsed BuildKit build step."""

    step_id: int
    stage: str
    command: str
    cached: bool
    duration_s: float
    status: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class StageSummary:
    """Per-stage cache hit rate and duration summary for a BuildKit build."""

    stage: str
    total_steps: int
    cached_steps: int
    rebuilt_steps: int
    cache_hit_rate_pct: float
    duration_s: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "stage": self.stage,
            "total_steps": self.total_steps,
            "cached_steps": self.cached_steps,
            "rebuilt_steps": self.rebuilt_steps,
            "cache_hit_rate_pct": round(self.cache_hit_rate_pct, 2),
            "duration_s": round(self.duration_s, 3),
        }


@dataclass(frozen=True, slots=True)
class LayerMetric:
    """Size and metadata for an OCI container image layer."""

    digest: str
    size_bytes: int
    media_type: str = "application/vnd.oci.image.layer.v1.tar+gzip"
    created_by: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True, slots=True)
class BuildKitReport:
    """Aggregated diagnostics report for a Docker BuildKit log and optional OCI layer summary."""

    source_file: str
    layers_file: str | None
    total_steps: int
    cached_steps: int
    rebuilt_steps: int
    failed_steps: int
    cache_hit_rate_pct: float
    total_duration_s: float
    stage_summaries: list[StageSummary] = field(default_factory=list)
    slowest_steps: list[BuildKitStep] = field(default_factory=list)
    largest_layers: list[LayerMetric] = field(default_factory=list)
    total_image_size_bytes: int = 0
    recommendations: list[Recommendation] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "source_file": self.source_file,
            "layers_file": self.layers_file,
            "total_steps": self.total_steps,
            "cached_steps": self.cached_steps,
            "rebuilt_steps": self.rebuilt_steps,
            "failed_steps": self.failed_steps,
            "cache_hit_rate_pct": round(self.cache_hit_rate_pct, 2),
            "total_duration_s": round(self.total_duration_s, 3),
            "stage_summaries": [stage.to_dict() for stage in self.stage_summaries],
            "slowest_steps": [step.to_dict() for step in self.slowest_steps],
            "largest_layers": [layer.to_dict() for layer in self.largest_layers],
            "total_image_size_bytes": self.total_image_size_bytes,
            "recommendations": [rec.to_dict() for rec in self.recommendations],
        }
