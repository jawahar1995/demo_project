#!/usr/bin/env bash
# Greenlight test dispatcher.
# Usage:
#   scripts/test.sh                 — default suites (no live, no slow)
#   scripts/test.sh backend         — backend pytest only
#   scripts/test.sh frontend        — frontend jest only
#   scripts/test.sh coverage        — backend with --cov reports (term + html)
#   scripts/test.sh live            — ONLY live-marked tests (requires real keys)
#   scripts/test.sh all             — everything except stress
#   scripts/test.sh stress          — the stress suite (slow, isolated)

set -e

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cmd="${1:-default}"

run_backend() {
  echo "==> backend pytest (filters: $*)"
  cd "$ROOT/backend"
  python -m pytest tests/ --ignore=tests/stress "$@"
}

run_frontend() {
  echo "==> frontend jest"
  cd "$ROOT/frontend"
  CI=true yarn test --watchAll=false
}

case "$cmd" in
  default | "")
    run_backend
    run_frontend
    ;;
  backend)
    shift || true
    run_backend "$@"
    ;;
  integration)
    # Chunk C2 — opt-in to the slow integration lane.
    cd "$ROOT/backend"
    python -m pytest tests/ --ignore=tests/stress \
      --override-ini="addopts=" \
      -m "not unit and not live and not slow and not network and not quarantine and not requires_openrouter and not requires_s3 and not requires_resend and not requires_saml"
    ;;
  frontend)
    run_frontend
    ;;
  coverage)
    cd "$ROOT/backend"
    python -m pytest tests/ --ignore=tests/stress \
      --cov --cov-report=term-missing --cov-report=html
    echo "HTML coverage report → backend/htmlcov/index.html"
    ;;
  live)
    cd "$ROOT/backend"
    python -m pytest tests/ --ignore=tests/stress -m live \
      --override-ini="addopts="
    ;;
  all)
    cd "$ROOT/backend"
    python -m pytest tests/ --ignore=tests/stress --override-ini="addopts="
    run_frontend
    ;;
  stress)
    cd "$ROOT/backend"
    python -m pytest tests/stress -v --override-ini="addopts="
    ;;
  quarantined)
    # All quarantined tests, every bucket. Cancels the default
    # `not quarantine` addopts so they actually run.
    cd "$ROOT/backend"
    python -m pytest tests/ --ignore=tests/stress \
      -m "quarantine" \
      --override-ini="addopts=" -v
    ;;
  quarantined-bucket)
    # Run ONLY one quarantine bucket.
    #   scripts/test.sh quarantined-bucket A      → bucket_a
    #   scripts/test.sh quarantined-bucket G      → bucket_g
    #   scripts/test.sh quarantined-bucket bug8   → bug8
    #   scripts/test.sh quarantined-bucket openrouter → openrouter_live
    shift || true
    raw="${1:-}"
    case "$(echo "$raw" | tr '[:upper:]' '[:lower:]')" in
      a)            sub="bucket_a" ;;
      g)            sub="bucket_g" ;;
      bug8|"8")     sub="bug8" ;;
      openrouter|or) sub="openrouter_live" ;;
      "")
        echo "Usage: scripts/test.sh quarantined-bucket <A|G|bug8|openrouter>" >&2
        exit 2
        ;;
      *)
        echo "Unknown bucket: $raw (expected A | G | bug8 | openrouter)" >&2
        exit 2
        ;;
    esac
    cd "$ROOT/backend"
    python -m pytest tests/ --ignore=tests/stress \
      -m "quarantine and $sub" \
      --override-ini="addopts=" -v
    ;;
  *)
    echo "Unknown sub-command: $cmd" >&2
    sed -n '1,15p' "$0"
    exit 2
    ;;
esac
