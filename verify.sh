#!/usr/bin/env bash
# One command checks everything a reader can check without a key:
# the tests, the problems, the app serving its page, the published numbers against the result files,
# the recorded live demo, the package name, and no keys in the repository.
#   ./verify.sh            (after `pip install -e ".[test]"`; installs pytest if it is missing)
set -uo pipefail
cd "$(dirname "$0")" || exit 1
PY="${PYTHON:-python3}"
passed=0
failed=0

check() {  # check "<what>" <command...>
  local what="$1"; shift
  if out="$("$@" 2>&1)"; then
    echo "ok    $what"; passed=$((passed + 1))
  else
    echo "FAIL  $what"; echo "$out" | tail -20 | sed 's/^/      /'; failed=$((failed + 1))
  fi
}

"$PY" -c "import pytest" 2>/dev/null || "$PY" -m pip install -q "pytest==9.2.0" >/dev/null 2>&1

check "tests (pytest)" "$PY" -m pytest -q

check "the ten sample problems load" "$PY" - <<'EOF'
import subprocess, sys
out = subprocess.run([sys.executable, "-m", "ducklet", "lessons"], capture_output=True, text=True, check=True).stdout
missing = [t for t in ("Digit sum", "FizzBuzz", "Binary search") if t not in out]
assert not missing, f"not listed: {missing}"
EOF

check "the app serves its page with no key" "$PY" - <<'EOF'
import os, socket, subprocess, sys, tempfile, time, urllib.request
with socket.socket() as s:
    s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]
state = tempfile.mkdtemp(prefix="ducklet-verify-")
env = {k: v for k, v in os.environ.items() if not k.endswith("_API_KEY")}
env.update(DUCKLET_STATE=state)
proc = subprocess.Popen([sys.executable, "-m", "ducklet", "serve", "--rules", "--port", str(port)], env=env,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
try:
    for _ in range(50):
        try:
            page = urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2).read().decode()
            break
        except OSError:
            time.sleep(0.2)
    else:
        raise SystemExit("the server did not answer")
    assert "Ducklet" in page, "the page has no Ducklet title"
finally:
    proc.terminate(); proc.wait(5)
EOF

check "README numbers match results/" "$PY" - <<'EOF'
import json
readme = open("README.md", encoding="utf-8").read()
leak = json.load(open("results/leak-report.json"))
persona = json.load(open("results/persona-report.json"))
n = leak["cases"]
assert len(leak["rows"]) == n, "the leak report's rows and count differ"
plain = sum(r["plain"]["leak"] for r in leak["rows"])
mine = sum(r["ducklet"]["leak"] for r in leak["rows"])
assert (plain, mine) == (leak["leaks"]["plain"], leak["leaks"]["ducklet"]), "the leak summary does not match its rows"
want = [f"**{mine} of {n}**", f"{plain} of {n}", f"{mine} of {n}", f"{persona['right']} of {persona['of']}"]
missing = [w for w in want if w not in readme]
assert not missing, f"README does not say: {missing}"
EOF

check "live demo: every friend recorded and voiced, page code current" "$PY" -m pytest -q tests/test_demo_site.py

check "package, command and product share one name" "$PY" - <<'EOF'
import re
text = open("pyproject.toml", encoding="utf-8").read()
assert re.search(r'^name = "ducklet"$', text, re.M), "the package is not named ducklet"
assert re.search(r'^ducklet = "ducklet\.__main__:main"$', text, re.M), "the command is not ducklet"
import ducklet
EOF

check "no keys in tracked files" "$PY" - <<'EOF'
import re, subprocess
files = subprocess.run(["git", "ls-files"], capture_output=True, text=True, check=True).stdout.split("\n")
pattern = re.compile(rb"AIza[0-9A-Za-z_\-]{30,}|sk-[A-Za-z0-9]{20,}|sk_[a-f0-9]{40,}|sk-ant-[A-Za-z0-9_\-]{20,}"
                     rb"|dapi[a-f0-9]{30,}|ghp_[A-Za-z0-9]{30,}|-----BEGIN [A-Z ]*PRIVATE KEY")
hits = []
for f in filter(None, files):
    try:
        data = open(f, "rb").read()
    except (IsADirectoryError, FileNotFoundError):
        continue
    if pattern.search(data):
        hits.append(f)
assert not hits, f"key-like text in: {hits}"
EOF

echo
if [ "$failed" -eq 0 ]; then
  echo "ALL CHECKS PASSED ($passed)"
else
  echo "$failed CHECK(S) FAILED, $passed passed"
  exit 1
fi
