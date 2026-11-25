#!/usr/bin/env bash
# Live demo: real TCP store-carry-forward, then Phoenix vs. competitors on the hub bottleneck.
# Usage: scripts/demo.sh            (pauses between steps when run in a terminal)
#        DEMO_BATCH=1 scripts/demo.sh    (no pauses, does not open a browser)
set -euo pipefail
cd "$(dirname "$0")/.."

OUT=results/demo
# Tuned values copied from configs/frozen-policies.json; keep them in sync if it is re-tuned.
POLICIES="phoenix=phoenix:normal_credit_weight=0.05,priority_epidemic,priority_spray_wait=priority_spray_wait:urgent_tokens=32,utility_drop=utility_drop:urgent_weight=2.0,epidemic,direct"

pause() {
  if [[ -t 0 && -z "${DEMO_BATCH:-}" ]]; then read -r -p $'\n[Enter] to continue ' _; fi
}
step() { printf '\n\033[1m== %s ==\033[0m\n%s\n' "$1" "$2"; }

step "1. Store-carry-forward over real TCP" \
  "A reaches C through B with no A-C connection; C's receipt returns to B. Scripted forwarding choices, real sockets and SQLite stores."
pause
uv run python -m phoenix.simulator.tcp_demo || echo "(TCP demo failed; socket permission may be blocked. Continue with the simulator.)"

step "2. Contact bottleneck: 16 nodes, 1.5 s contacts at 8 kbit/s, 8 KB buffers" \
  "Same contacts and messages for every policy. One seed (101): illustrative only; the 20-seed results are in docs/results-report.md."
pause
uv run python -m phoenix.simulator.runner --scenario hub_bottleneck --seed 101 --buffer-bytes 8000 \
  --policy "$POLICIES" --output-dir "$OUT/hub"

step "3. Same hub, urgent share raised to 50%" \
  "Watch normal_on_time: priority-first methods give normal traffic away as urgent load grows."
pause
uv run python -m phoenix.simulator.runner --scenario hub_bottleneck --seed 101 --buffer-bytes 8000 \
  --urgent-share 0.5 --policy "$POLICIES" --output-dir "$OUT/hub-urgent50"

step "4. Browser report" "Offline report: $OUT/hub/report.html (also $OUT/hub-urgent50/report.html)"
if [[ -z "${DEMO_BATCH:-}" ]] && command -v open >/dev/null; then open "$OUT/hub/report.html"; fi
