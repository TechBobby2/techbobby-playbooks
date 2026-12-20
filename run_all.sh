#!/usr/bin/env bash
# Run the tests for all 11 playbooks from the repository root.
#
#   ./run_all.sh            create .venv if needed, install the pinned requirements, run all tests
#   ./run_all.sh --no-install   use the current python3 and its installed packages
#
# The Linux exit-code playbook needs only pytest and can be run on its own in a few seconds:
#   python3 -m pytest playbooks/linux/exit-137-vs-139-vs-143-signal-vs-shell-code-128-n/tests -q
set -euo pipefail

cd "$(dirname "$0")"

if [ "${1:-}" = "--no-install" ]; then
    PYTHON=python3
else
    if [ ! -d .venv ]; then
        python3 -m venv .venv
    fi
    # shellcheck disable=SC1091
    . .venv/bin/activate
    python -m pip install --quiet --upgrade pip
    python -m pip install --quiet pytest
    for req in playbooks/*/*/requirements.txt; do
        python -m pip install --quiet -r "$req"
    done
    PYTHON=python
fi

status=0
for d in playbooks/*/*/; do
    echo "== $d"
    if ! (cd "$d" && "$PYTHON" -m pytest tests -q); then
        status=1
    fi
done
exit "$status"
