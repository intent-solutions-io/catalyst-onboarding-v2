#!/bin/sh
# Combine the CI shards' coverage data and report it (bead catalyst-v2-6dt.32.5, layer L3 of the testing context). Advisory only.
#
# Runs inside the digest-pinned test image (see the runtime job in .github/workflows/ci.yml), because coverage.py reads
# the source files with the interpreter that runs it and the code uses Python 3.14 syntax that the hosted runner's own
# interpreter cannot parse. Usage, from the repository root:
#     sh scripts/coverage_report.sh <directory holding one sub-directory of .coverage.* data per shard>
# Writes coverage.xml and coverage-summary.txt in the current directory. It reads no secret and contacts only the package
# repository and index (hash-checked: coverage.py is installed from its pinned hashes in requirements/dev.txt).
# It sets no floor: `fail_under` belongs in pyproject.toml, to be added only after a baseline has been measured.
set -eu
data="${1:?usage: coverage_report.sh <shard data directory>}"
sh scripts/install_python_runtime.sh >/dev/null
python -m venv /tmp/coverage-venv
python - <<'PY' > /tmp/coverage-lock.txt
import re

text = open("requirements/dev.txt", encoding="utf-8").read()
print(re.search(r"^coverage==\S+ \\\n(?:    --hash=\S+(?: \\)?\n)+", text, re.M).group(0))
PY
/tmp/coverage-venv/bin/pip install --quiet --disable-pip-version-check --require-hashes --no-deps -r /tmp/coverage-lock.txt
# One directory per shard; `coverage combine` reads the .coverage.* files in each (hidden names are not globbed by sh).
set -- "$data"/*/
/tmp/coverage-venv/bin/python -m coverage combine "$@"
/tmp/coverage-venv/bin/python -m coverage xml -o coverage.xml
{
  echo "### Coverage (advisory; no floor until the first baseline is recorded)"
  echo
  /tmp/coverage-venv/bin/python -m coverage report --format=markdown --skip-covered
} > coverage-summary.txt
# The report is written as root inside the container; hand the files back to the runner's user when it says who it is.
if [ -n "${HOST_IDS:-}" ]; then
  chown "$HOST_IDS" coverage.xml coverage-summary.txt .coverage 2>/dev/null || true
fi
