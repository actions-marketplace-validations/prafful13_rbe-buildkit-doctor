"""rbe-buildkit-doctor: Diagnostics CLI for Bazel RBE BEP logs and Docker BuildKit builds."""

from rbe_buildkit_doctor.bep import analyze_bep_file, analyze_bep_text
from rbe_buildkit_doctor.buildkit import analyze_buildkit_file, analyze_buildkit_text
from rbe_buildkit_doctor.models import (
    ActionMetric,
    BepReport,
    BuildKitReport,
    BuildKitStep,
    LayerMetric,
    Recommendation,
    Severity,
    StageSummary,
)
from rbe_buildkit_doctor.reporter import (
    OutputFormat,
    check_thresholds,
    render_bep_report,
    render_buildkit_report,
)

__all__ = [
    "ActionMetric",
    "BepReport",
    "BuildKitReport",
    "BuildKitStep",
    "LayerMetric",
    "OutputFormat",
    "Recommendation",
    "Severity",
    "StageSummary",
    "analyze_bep_file",
    "analyze_bep_text",
    "analyze_buildkit_file",
    "analyze_buildkit_text",
    "check_thresholds",
    "render_bep_report",
    "render_buildkit_report",
]

__version__ = "0.1.0"
