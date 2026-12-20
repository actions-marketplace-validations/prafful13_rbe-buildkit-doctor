# rbe-buildkit-doctor

[![CI](https://github.com/prafful13/rbe-buildkit-doctor/actions/workflows/ci.yml/badge.svg)](https://github.com/prafful13/rbe-buildkit-doctor/actions/workflows/ci.yml)
[![Python 3.13+](https://img.shields.io/badge/python-3.13%2B-blue.svg)](https://www.python.org/downloads/)
[![License: Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-green.svg)](LICENSE)

A zero-dependency, vendor-neutral **BuildKit & Remote Build Execution (RBE) Diagnostics CLI and reusable GitHub Action**.

`rbe-buildkit-doctor` turns raw Bazel Build Event Protocol (BEP) JSON/NDJSON logs, Docker BuildKit `--progress=plain` logs, and OCI image layer manifests into quantified cache-efficiency KPIs, critical-path breakdowns, actionable optimization hints, and CI gate decisions.

---

## Why `rbe-buildkit-doctor`?

Build latency regressions in CI rarely come from a single obvious failure—they creep in through silent remote cache misses, worker queue saturation, local execution fallbacks, or a single misplaced `COPY . .` in a Dockerfile. `rbe-buildkit-doctor` provides deterministic, offline-capable diagnostics you can run locally or drop into any GitHub Actions workflow to surface regressions directly in `$GITHUB_STEP_SUMMARY`.

## Architecture

```mermaid
flowchart LR
    subgraph Inputs["Build Artifacts"]
        BEP["Bazel BEP (.ndjson / .json)"]
        BK["BuildKit Log (--progress=plain)"]
        OCI["OCI Layer Manifest (.json)"]
    end

    subgraph Engine["rbe-buildkit-doctor (Pure Python 3.13+)"]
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

Requires **Python 3.13+** and [`uv`](https://docs.astral.sh/uv/).

```bash
# Install dependencies and CLI entrypoint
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
