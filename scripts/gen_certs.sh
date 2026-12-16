#!/usr/bin/env bash
# Generate self-signed TLS material for the local simulation (see gen_certs.py).
set -euo pipefail
cd "$(dirname "$0")/.."
PY=${PYTHON:-python3}
[ -x .venv/bin/python ] && PY=.venv/bin/python
"$PY" scripts/gen_certs.py --out "${1:-infra/certs}" --hosts "${2:-aggregator,localhost,127.0.0.1}" "${@:3}"
