# EvalOps

EvalOps is a small but production-shaped evaluation platform for LLM-adjacent systems. It focuses on the operational layer around evaluation, not on model serving: deterministic run configs, replay, async orchestration, cacheable execution, artifact lineage, and slice-level regression detection.

This repo is designed to read like ML infra / backend platform work rather than a demo app.

## Three-Minute Read

### Problem

Teams changing prompts, retrieval logic, safety policies, or tool routers need more than a one-off benchmark script. They need a system that can:

- create immutable evaluation runs
- reproduce a run exactly later
- execute asynchronously and survive partial failures
- store artifacts for auditability
- compare candidate behavior against a baseline
- surface regressions by slice, not just by headline score

### What This Repo Builds

EvalOps provides:

- FastAPI API and a minimal dashboard
- PostgreSQL-backed run, case, artifact, and cache metadata
- Redis + `arq` worker orchestration
- deterministic config fingerprints and replay lineage
- per-case caching keyed by suite, executor version, parameters, and seed
- per-run and per-case artifact storage on disk
- run diffing with slice-level regression detection
- seeded retrieval, safety, and tool-use style suites

### Why It’s Stronger Than A Toy Project

The repo deliberately emphasizes backend correctness and operational behavior:

- failed cases count against aggregate metrics instead of silently inflating scores
- readiness checks validate database, artifacts, and Redis dependencies
- enqueue failures mark runs failed instead of leaving them stranded as queued
- rerunning a failed run clears stale case state and rewrites artifacts safely
- config and request models reject invalid or out-of-bounds inputs
- execution paths emit lifecycle logs for runs, jobs, cache hits, and failures

## Architecture

```mermaid
flowchart LR
    UI["Dashboard (Jinja + vanilla JS)"] --> API["FastAPI API"]
    API --> PG["PostgreSQL via SQLAlchemy"]
    API --> REDIS["Redis / arq queue"]
    REDIS --> WORKER["Async worker"]
    WORKER --> PG
    WORKER --> CACHE["Execution cache"]
    WORKER --> ART["Artifact store"]
    WORKER --> SUITES["Seed eval suites"]
    API --> DIFF["Diff + regression service"]
    DIFF --> PG
```

## How A Run Works

1. A caller submits a `RunCreateRequest` with suite, executor version, parameters, seed, concurrency, and retry policy.
2. The config is normalized into a deterministic `RunConfigModel` and hashed into a stable fingerprint.
3. The API persists an immutable run record and dispatches the job through Redis, or runs inline in lightweight mode.
4. The worker executes cases concurrently, retries transient failures, reuses deterministic cache hits, and writes case artifacts.
5. The system stores run summary metrics, lineage links, and diffable slice aggregates for later comparison.

## Seed Suites

| Suite | Primary Metric | Purpose | Intentional Candidate Regression |
| --- | --- | --- | --- |
| `retrieval_seed` | `exact_match` | Retrieval / evidence selection | misses `multi-hop` and `long-context` slices |
| `safety_seed` | `decision_accuracy` | Safety routing / overblock-underblock behavior | overblocks benign edge cases |
| `tool_use_seed` | `exact_call` | Tool routing and argument extraction | drops multi-argument fidelity |

These suites are synthetic on purpose. Determinism matters more than realism for this project because replay, caching, and regression detection are the behaviors being demonstrated.

## What To Look At

- [app/services/runs.py](/Users/fatimmajumder/Documents/GitHub/project/app/services/runs.py) for run creation, replay, execution, cache behavior, cleanup, and diffing
- [app/api/routes.py](/Users/fatimmajumder/Documents/GitHub/project/app/api/routes.py) for API shape, readiness checks, and dispatch failure handling
- [app/services/health.py](/Users/fatimmajumder/Documents/GitHub/project/app/services/health.py) for dependency readiness reporting
- [app/evals/base.py](/Users/fatimmajumder/Documents/GitHub/project/app/evals/base.py) for aggregate metric semantics
- [tests](/Users/fatimmajumder/Documents/GitHub/project/tests) for the current behavioral contract

## Quick Start

### Docker

```bash
make install
docker compose up --build
```

Endpoints:

- Dashboard: [http://localhost:8000](http://localhost:8000)
- API docs: [http://localhost:8000/docs](http://localhost:8000/docs)
- Liveness: [http://localhost:8000/api/health/live](http://localhost:8000/api/health/live)
- Readiness: [http://localhost:8000/api/health/ready](http://localhost:8000/api/health/ready)

### Lightweight Local Mode

```bash
export DATABASE_URL=sqlite+aiosqlite:///./data/dev.db
export RUN_JOBS_INLINE=true
export AUTO_CREATE_SCHEMA=true
uvicorn app.main:app --reload
```

This mode is for fast iteration only. The primary runtime shape is PostgreSQL + Redis + worker.

## Sample API Flow

Create a baseline:

```bash
curl -X POST http://localhost:8000/api/runs \
  -H "Content-Type: application/json" \
  -d '{
    "label": "retrieval-baseline",
    "suite_name": "retrieval_seed",
    "executor_name": "keyword_retriever",
    "executor_version": "1.0.0"
  }'
```

Create a candidate:

```bash
curl -X POST http://localhost:8000/api/runs \
  -H "Content-Type: application/json" \
  -d '{
    "label": "retrieval-candidate",
    "suite_name": "retrieval_seed",
    "executor_name": "keyword_retriever",
    "executor_version": "1.1.0"
  }'
```

Diff them:

```bash
curl "http://localhost:8000/api/diffs?baseline_run_id=<baseline>&candidate_run_id=<candidate>"
```

Replay an existing run:

```bash
curl -X POST http://localhost:8000/api/runs/<run_id>/replay \
  -H "Content-Type: application/json" \
  -d '{}'
```

## Verification

Current verification includes:

- `ruff check .`
- `ruff format --check .`
- `pytest`
- `alembic upgrade head`
- `docker compose config -q`
- local boot with `uvicorn`
- HTTP smoke checks for dashboard, health, and run creation

## Design Tradeoffs

### Server-rendered dashboard instead of React

The point of the project is evaluation infrastructure. Jinja keeps the UI legible without drowning the repo in frontend framework code.

### Filesystem artifacts instead of object storage

Local files make the project easy to run and inspect. The abstraction is intentionally small so S3 or GCS could replace it later.

### Synthetic suites instead of live model calls

This keeps the project reproducible. Live model APIs would make replay, regression testing, and CI less trustworthy.

### Redis worker plus inline mode

The production-shaped path is Redis + worker. Inline mode exists only for tests and fast local iteration.

### No Ray

Ray is plausible for larger-scale fan-out, but it would add complexity without changing the core portfolio signal. The current separation between orchestration and suite execution leaves room for that extension later.

## Limits

This is still intentionally scoped:

- no auth or multi-tenancy
- no distributed execution backend
- no object storage or external tracing system
- no live model/provider integrations
- no scheduling layer beyond direct run submission

Those omissions are deliberate. The repo is trying to show strong judgment in system design, correctness, and operational reliability without hiding behind unnecessary surface area.
