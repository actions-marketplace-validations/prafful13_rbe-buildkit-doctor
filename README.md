# rbe-buildkit-doctor

[![CI](https://github.com/prafful13/rbe-buildkit-doctor/actions/workflows/ci.yml/badge.svg)](https://github.com/prafful13/rbe-buildkit-doctor/actions/workflows/ci.yml)
[![GitHub Marketplace](https://img.shields.io/badge/Marketplace-rbe--buildkit--doctor-blue?logo=github)](https://github.com/marketplace/actions/rbe-buildkit-doctor)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-green.svg)](LICENSE)

A zero-dependency, vendor-neutral **BuildKit & Remote Build Execution (RBE) Diagnostics CLI and reusable GitHub Action**.

`rbe-buildkit-doctor` turns raw Bazel Build Event Protocol (BEP) JSON/NDJSON logs, Docker BuildKit `--progress=plain` logs, and OCI image layer manifests into quantified cache-efficiency KPIs, critical-path breakdowns, actionable optimization hints, and CI gate decisions.

---

## Why `rbe-buildkit-doctor`?

Build latency regressions in CI rarely come from a single obvious failure—they creep in through silent remote cache misses, worker queue saturation, local execution fallbacks, or a single misplaced `COPY . .` in a Dockerfile. `rbe-buildkit-doctor` provides deterministic, offline-capable diagnostics you can run locally or drop into any GitHub Actions workflow to surface regressions directly in `$GITHUB_STEP_SUMMARY`.

![RBE & BuildKit Doctor GitHub Step Summary](docs/step-summary-preview.png)

## Architecture

```mermaid
flowchart LR
    subgraph Inputs["Build Artifacts"]
        BEP["Bazel BEP (.ndjson / .json)"]
        BK["BuildKit Log (--progress=plain)"]
        OCI["OCI Layer Manifest (.json)"]
    end

    subgraph Engine["rbe-buildkit-doctor (Pure Python 3.11+)"]
        BEPParser["bep.py\nCache Hit, Queue vs Exec,\nCritical-Path & Rules"]
        BKParser["buildkit.py\nPer-Stage Cache, Anti-Patterns,\nLayer Bloat & Rules"]
        Reporter["reporter.py\nTerminal / JSON / Markdown\n+ CI Threshold Gate"]
    end

    subgraph Outputs["Outputs & CI Integration"]
        Term["Developer Terminal"]
        JSON["Machine-Readable JSON"]
        GHA["$GITHUB_STEP_SUMMARY\n& PR Comment Markdown"]
        Gate["Exit Code 2\n(--min-cache-hit-rate)"]
    end

    BEP --> BEPParser --> Reporter
    BK --> BKParser --> Reporter
    OCI --> BKParser
    Reporter --> Term
    Reporter --> JSON
    Reporter --> GHA
    Reporter --> Gate
```

---

## Quickstart

Requires **Python 3.11+** and [`uv`](https://docs.astral.sh/uv/).

### Run in 1 Command (`uvx`)

```bash
# Diagnose a Bazel BEP NDJSON/JSON log with zero local install
uvx rbe-buildkit-doctor analyze-bep path/to/bep.ndjson

# Diagnose a Docker BuildKit --progress=plain log + optional OCI layer manifest
uvx rbe-buildkit-doctor analyze-buildkit path/to/buildkit.log --layers path/to/oci_layers.json
```

### Run from a Local Clone

```bash
# Install dependencies and CLI entrypoints
uv sync --all-groups

# Analyze a Bazel BEP NDJSON log
uv run rbe-doctor analyze-bep examples/sample_bep.ndjson

# Analyze a Docker BuildKit log + OCI image layer summary
uv run rbe-doctor analyze-buildkit examples/sample_buildkit.log \
  --layers examples/sample_oci_layers.json
```

### CLI Options

| Subcommand | Flags | Description |
| --- | --- | --- |
| `analyze-bep <file>` | `--format [terminal\|json\|markdown]`, `--top N`, `--min-cache-hit-rate PCT`, `--output PATH` | Parse Bazel BEP NDJSON/JSON and compute remote cache hit rate, queue vs. execution split, slowest actions, and RBE tuning recommendations. |
| `analyze-buildkit <file>` | `--layers PATH`, `--format [terminal\|json\|markdown]`, `--top N`, `--min-cache-hit-rate PCT`, `--output PATH` | Parse BuildKit `--progress=plain` logs and optional OCI layer JSON to compute per-stage cache hit rates, slowest steps, largest layers, and Dockerfile hints. |

**Exit Codes:** `0` = healthy / threshold passed, `1` = input or parse error, `2` = cache hit rate below `--min-cache-hit-rate`.

---

## Example Output

### Bazel RBE / BEP Diagnostics

```text
=== RBE / Bazel BEP Diagnostics ===
Source:           examples/sample_bep.ndjson
Build ID:         7f3b9a12-4c8e-4e1a-9a3b-1234567890ab
Command:          bazel build
Total Actions:    10 (cached: 5, remote: 3, local: 2, failed: 0)
Cache Hit Rate:   50.0%
Build Duration:   31.45s
Queue vs Exec:    11.90s queue (27.8%) / 30.88s exec

Slowest Actions:
  - CppLink              18.40s [remote      ] //services/checkout:checkout_server
  - GoLink                9.20s [remote      ] //services/checkout:checkout_test
  - CppCompile            6.80s [remote      ] //services/checkout:checkout_core

Recommendations:
  [WARNING] RBE-001: Moderate remote cache hit rate (50.0%)
  [WARNING] RBE-002: RBE worker queue saturation (27.8% of action time)
  [WARNING] RBE-003: High local execution fallback (20.0% local actions)
  [WARNING] RBE-004: Heavy uncached critical-path action (CppLink)
```

### Docker BuildKit Diagnostics

```text
=== Docker BuildKit Diagnostics ===
Log Source:       examples/sample_buildkit.log
Layers Source:    examples/sample_oci_layers.json
Build Steps:      10 (cached: 4, rebuilt: 6, failed: 0)
Cache Hit Rate:   40.0%
Step Duration:    59.10s
Total Image Size: 185.0 MiB

Per-Stage Cache Breakdown:
  - builder         33.3% hit (2/6 cached, 56.70s)
  - runtime         50.0% hit (2/4 cached, 2.40s)

Recommendations:
  [CRITICAL] BK-001: Cache-busting COPY before dependency install in stage 'builder'
  [WARNING] BK-002: Moderate BuildKit layer cache hit rate (40.0%)
  [WARNING] BK-003: Slow uncached step in stage 'builder' (36.4s)
  [WARNING] BK-004: Bloated container image layer(s) detected
```

---

## Reusable GitHub Action

Drop `rbe-buildkit-doctor` into any CI workflow to publish diagnostics to `$GITHUB_STEP_SUMMARY` and optionally fail PRs when cache efficiency regresses:

```yaml
jobs:
  docker-build:
    runs-on: ubuntu-latest
    permissions:
      contents: read
    steps:
      - uses: actions/checkout@v4

      - name: Build image with plain BuildKit logs
        run: docker build --progress=plain -t app:ci . 2>&1 | tee buildkit.log

      - name: Diagnose BuildKit cache & layer health
        uses: prafful13/rbe-buildkit-doctor@v0.1.0
        with:
          mode: buildkit
          input-file: buildkit.log
          min-cache-hit-rate: "60"
```

For Bazel RBE workflows, capture `--build_event_json_file=bep.ndjson` and invoke the same action with `mode: bep` and `input-file: bep.ndjson`.

### Sticky PR Comment + Step Summary Workflow

Post a live, updating diagnostics report directly on every Pull Request (in addition to `$GITHUB_STEP_SUMMARY`) and fail the check if cache efficiency regresses:

```yaml
jobs:
  build-and-diagnose:
    runs-on: ubuntu-latest
    permissions:
      contents: read
      pull-requests: write
    steps:
      - uses: actions/checkout@v4

      - name: Build image with plain BuildKit logs
        run: docker build --progress=plain -t app:ci . 2>&1 | tee buildkit.log

      - name: Run RBE & BuildKit Doctor
        id: doctor
        continue-on-error: true
        uses: prafful13/rbe-buildkit-doctor@v0.1.0
        with:
          mode: buildkit
          input-file: buildkit.log
          min-cache-hit-rate: "60"
          write-step-summary: "true"

      - name: Post sticky PR comment
        if: github.event_name == 'pull_request'
        uses: marocchino/sticky-pull-request-comment@v2
        with:
          header: rbe-buildkit-doctor
          path: ${{ steps.doctor.outputs.report-markdown-path }}

      - name: Enforce cache hit rate gate
        if: steps.doctor.outcome == 'failure'
        run: exit 1
```

---

## How `rbe-buildkit-doctor` Compares

| Feature | `rbe-buildkit-doctor` | BuildBuddy / EngFlow SaaS | Dive | Docker Build Cloud |
| --- | --- | --- | --- | --- |
| **Deployment Model** | Zero-infra CLI & GitHub Action | Managed SaaS / self-hosted cluster | Local interactive TUI | Managed cloud builder SaaS |
| **External Account / SaaS Required** | **No** (100% offline & self-contained) | Yes | No | Yes (paid seats) |
| **Bazel RBE / BEP Diagnostics** | **Yes** (cache hit, queue vs. exec, critical path) | Yes (deep UI & telemetry) | No | No |
| **BuildKit Log + Layer Anti-Patterns** | **Yes** (per-stage hit rate, `COPY` ordering, layer bloat) | Limited (Bazel-focused) | Image layers only | Basic build history UI |
| **CI Cache Regression Gate** | **5 lines of YAML** (`--min-cache-hit-rate` / exit code 2) | Custom API / webhooks | Manual / CI scripting | No native PR cache gate |
| **PR Comment & `$GITHUB_STEP_SUMMARY`** | **Built-in Markdown output** | Link to external web UI | No | No |
| **Runtime Dependencies** | **Zero** (Python 3.11+ stdlib only) | Server + DB + Auth | Go binary + Docker daemon | Docker account + cloud runner |

---

## Diagnostic Rules

| Code | Domain | Trigger |
| --- | --- | --- |
| `RBE-001` | Bazel RBE | Remote cache hit rate `< 70%` (Warning) or `< 40%` (Critical) |
| `RBE-002` | Bazel RBE | Worker queue wait time `>= 25%` of total action time |
| `RBE-003` | Bazel RBE | Local execution fallback `>= 20%` of actions during remote builds |
| `RBE-004` | Bazel RBE | Uncached critical-path action `>= 10s` or output `>= 50 MiB` |
| `RBE-005` | Bazel RBE | One or more failed Bazel actions |
| `BK-001` | BuildKit | Broad `COPY . .` / `ADD . .` before package/dependency installation |
| `BK-002` | BuildKit | Layer cache hit rate `< 70%` (Warning) or `< 40%` (Critical) |
| `BK-003` | BuildKit | Rebuilt step taking `>= 30s` (suggests BuildKit cache mounts) |
| `BK-004` | BuildKit | OCI layer `>= 100 MiB` or total image `>= 500 MiB` |
| `BK-005` | BuildKit | One or more failed BuildKit steps |

---

## Development

```bash
make sync    # Install dev dependencies (pytest, ruff) via uv
make lint    # Run ruff check
make test    # Run offline pytest suite
make demo    # Run CLI against examples/
make check   # Run lint + test
```

## License

Licensed under the [Apache License, Version 2.0](LICENSE).
