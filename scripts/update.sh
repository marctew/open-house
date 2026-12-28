#!/usr/bin/env bash
# Deploy Open House from this checkout (APP-STANDARD section 6): bring the venv up to date, check the code
# compiles and its tests pass, restart, and wait for /healthz.
#
#   scripts/update.sh            restart now; refuses if /healthz lists a running job
#   scripts/update.sh --pull     git pull first
#   scripts/update.sh --force    restart even if a job is running (it's cut short)
#   scripts/update.sh --if-idle  restart only if nothing is running; otherwise leave the new code
#                                for the next restart and still succeed (the design updater uses this)
#   scripts/update.sh --skip-checks  don't run the tests first
# Exit codes: 0 deployed (or left for later with --if-idle), 1 something is wrong, 2 a bad option.
set -euo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO"

SERVICE=openhouse
VENV="${OPENHOUSE_VENV:-/opt/openhouse/.venv}"          # beside the checkout, not in it (deploy/install.sh)
PORT="$(grep -oE '^PORT=[0-9]+' .env 2>/dev/null | cut -d= -f2 || true)"
HEALTH="http://127.0.0.1:${PORT:-8790}/healthz"
PY=/usr/bin/python3
PULL=0 FORCE=0 IDLE=0 CHECKS=1
for a in "$@"; do
    case "$a" in
        --pull) PULL=1 ;;
        --force) FORCE=1 ;;
        --if-idle) IDLE=1 ;;
        --skip-checks) CHECKS=0 ;;
        *) echo "Unknown option: $a" >&2; exit 2 ;;
    esac
done
as_root() { if [ "$(id -u)" -eq 0 ]; then "$@"; else sudo "$@"; fi; }
# /healthz's busy list ("idle" when empty), or nothing if it doesn't answer. Python, not curl. It answers 503 while
# Alexa isn't connected: the server is still up, so that counts as an answer.
health() {
    "$PY" - "$HEALTH" "$1" <<'PYEOF' 2>/dev/null || true
import json, sys, urllib.error, urllib.request
try:
    r = urllib.request.urlopen(sys.argv[1], timeout=float(sys.argv[2]))
except urllib.error.HTTPError as e:
    r = e
print(", ".join(json.load(r).get("busy", [])) or "idle")
PYEOF
}

if [ "$PULL" = 1 ]; then
    git pull --ff-only -q
    args=()
    for a in "$@"; do [ "$a" = --pull ] || args+=("$a"); done
    exec bash "$REPO/scripts/update.sh" "${args[@]}"
fi

# The venv, as the checkout's owner. The checkout is installed in it by link (pip -e), so pip is only needed when
# pyproject.toml changes.
owner="$(stat -c %U "$REPO")"
as_owner() { if [ "$(id -un)" = "$owner" ]; then "$@"; else sudo -u "$owner" "$@"; fi; }
[ -x "$VENV/bin/python" ] || as_owner "$PY" -m venv "$VENV"
stamp="$VENV/.openhouse.sha256"
want="$(sha256sum < pyproject.toml | cut -d' ' -f1)"
if [ "$(cat "$stamp" 2>/dev/null || true)" != "$want" ]; then
    as_owner "$VENV/bin/pip" install -q --disable-pip-version-check -e "$REPO[dev]" \
        || { echo "Couldn't install the requirements; not restarting." >&2; exit 1; }
    as_owner sh -c "echo $want > '$stamp'"
fi

# Compile in memory only, so nothing is written into the checkout as root.
"$VENV/bin/python" - <<'PYEOF' || { echo "The code doesn't compile; not restarting." >&2; exit 1; }
import pathlib, sys
bad = 0
for f in pathlib.Path("openhouse").rglob("*.py"):
    try:
        compile(f.read_text(encoding="utf-8"), str(f), "exec")
    except SyntaxError as e:
        print(f"{f}:{e.lineno}: {e.msg}", file=sys.stderr); bad = 1
sys.exit(bad)
PYEOF

busy="$(health 5)"
[ "$busy" = idle ] && busy=""
if [ -n "$busy" ] && [ "$FORCE" = 0 ]; then
    if [ "$IDLE" = 1 ]; then
        echo "Busy ($busy), so not restarting. The new code loads on the next restart."
        exit 0
    fi
    echo "Busy ($busy). Try again when it's finished, or use --force." >&2
    exit 1
fi

# The tests, before anything is restarted. They use a pretend Alexa and folders of their own: no Echo is touched.
if [ "$CHECKS" = 1 ]; then
    out="$(as_owner "$VENV/bin/python" -B -m pytest -q -p no:cacheprovider 2>&1)" || {
        echo "$out" | tail -n 30 >&2
        echo "The tests fail, so not restarting. The old version is still running." >&2; exit 1; }
    echo "Tests: $(echo "$out" | tail -n 1)"
fi

as_root systemctl restart "$SERVICE"
for _ in $(seq 60); do
    if [ -n "$(health 2)" ]; then
        echo "$SERVICE restarted at $(git rev-parse --short HEAD 2>/dev/null || echo '?') and healthy."
        exit 0
    fi
    sleep 1
done
echo "$SERVICE didn't answer $HEALTH within a minute:" >&2
as_root journalctl -u "$SERVICE" -n 30 --no-pager >&2
exit 1
