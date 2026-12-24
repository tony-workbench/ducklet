#!/usr/bin/env bash
# One command runs every check that needs no key: lint, format, types, the tests, the problems, the app serving its
# page, every published number against the rows it was counted from, the recorded demo, the names, and no keys in the
# repository. Each check is a script in scripts/checks/, so tests/test_verify.py can show that it blocks.
#   ./verify.sh            (after `pip install -e ".[test]"`; installs the pinned tools if they are missing)
set -uo pipefail
cd "$(dirname "$0")" || exit 1
PY="${PYTHON:-python3}"
[ -z "${PYTHON:-}" ] && [ -x .venv/bin/python ] && PY=.venv/bin/python
export PYTHONPATH="src${PYTHONPATH:+:$PYTHONPATH}" PYTHONDONTWRITEBYTECODE=1
passed=0
failed=0
tmp="$(mktemp -d)" || exit 1
trap 'rm -rf "$tmp"' EXIT

check() {  # check "<what>" <command...>
  local what="$1"; shift
  if out="$("$@" 2>&1)"; then
    echo "ok    $what"; passed=$((passed + 1))
  else
    echo "FAIL  $what"; echo "$out" | tail -20 | sed 's/^/      /'; failed=$((failed + 1))
  fi
}

if ! "$PY" -c "import pytest, ruff, pyright" 2>/dev/null; then
  if "$PY" -m pip --version >/dev/null 2>&1; then
    "$PY" -m pip install -q --require-hashes -r requirements/dev.txt >"$tmp/install.log" 2>&1
  elif command -v uv >/dev/null 2>&1; then
    uv pip install -q --python "$PY" --require-hashes -r requirements/dev.txt >"$tmp/install.log" 2>&1
  fi || { echo "FAIL  the pinned tools could not be installed"; tail -5 "$tmp/install.log"; exit 1; }
fi

page_code() {
  if [ ! -d node_modules ]; then npm ci --ignore-scripts --no-audit --no-fund || return 1; fi
  npm run --silent check
}

"$PY" scripts/checks/verified.py seen "$tmp/seen.json"

check "lint (ruff)" "$PY" -m ruff check .
check "format (ruff)" "$PY" -m ruff format --check .
check "types (pyright)" "$PY" -m pyright --pythonpath "$("$PY" -c 'import sys; print(sys.executable)')"
check "no stray spaces or conflict marks" git diff --check HEAD
check "the scripts start" "$PY" scripts/checks/check_scripts.py
if command -v npm >/dev/null 2>&1; then
  check "page code (prettier, oxlint, syntax, unit tests)" page_code
else
  echo "skip  page code: Node is not installed, so prettier, oxlint and the page's unit tests did not run"
fi
check "tests (pytest)" "$PY" -m pytest -q
check "the ten sample problems load" "$PY" scripts/checks/check_samples.py
check "the style sheets use the tokens" "$PY" scripts/checks/check_styles.py
check "the app serves its page with no key" "$PY" scripts/checks/check_serves.py
check "every published number follows from its rows" "$PY" scripts/checks/check_numbers.py
check "live demo: every friend recorded and voiced" "$PY" -m pytest -q tests/test_demo_site.py
check "live demo: the page code is current" "$PY" scripts/export_demo_site.py --check
check "package, command and product share one name" "$PY" scripts/checks/check_name.py
check "no keys in the files git tracks or would add" "$PY" scripts/checks/check_keys.py

echo
if [ "$failed" -eq 0 ]; then
  "$PY" scripts/checks/verified.py keep "$tmp/seen.json" || exit 1
  echo "ALL CHECKS PASSED ($passed)"
else
  echo "$failed CHECK(S) FAILED, $passed passed"
  exit 1
fi
