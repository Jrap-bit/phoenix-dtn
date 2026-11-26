#!/usr/bin/env bash
# Live demo: real TCP store-carry-forward, then Phoenix vs. competitors on the hub bottleneck.
# Usage: scripts/demo.sh            (pauses between steps when run in a terminal)
#        DEMO_BATCH=1 scripts/demo.sh    (no pauses)
set -euo pipefail
cd "$(dirname "$0")/.."

FROZEN=configs/frozen-policies.json
SHOWN="phoenix priority_epidemic priority_spray_wait utility_drop epidemic direct"
# Tuned settings are read from the frozen config, not typed here.
POLICIES=$(uv run python -c '
import json, sys
entries = json.load(open(sys.argv[1]))["policies"]
by_label = {e.split("=", 1)[0]: e for e in entries}
print(",".join(by_label[name] for name in sys.argv[2:]))
' "$FROZEN" $SHOWN)

pause() {
  if [[ -t 0 && -z "${DEMO_BATCH:-}" ]]; then read -r -p $'\n[Enter] to continue ' _; fi
}
step() { printf '\n\033[1m== %s ==\033[0m\n%s\n' "$1" "$2"; }
# Print the source file that defines each object, resolved at run time from the imports.
sources() {
  uv run python - "$@" <<'EOF'
import importlib, inspect, sys
from pathlib import Path
root = Path.cwd()
for target in sys.argv[1:]:
    module, name = target.rsplit(".", 1)
    obj = getattr(importlib.import_module(module), name)
    print(f"  {name:<22} {Path(inspect.getsourcefile(obj)).relative_to(root)}")
EOF
}

step "1. Store-carry-forward over real TCP" \
  "A reaches C through B with no A-C connection; C's receipt returns to B. Scripted forwarding choices, real sockets and SQLite stores."
echo "Code used:"
sources phoenix.simulator.tcp_demo.run_demo phoenix.core.node.Node \
  phoenix.core.transport.TCPTransport phoenix.core.storage.MessageStore \
  phoenix.core.framing.encode_frame
pause
uv run python -m phoenix.simulator.tcp_demo || echo "(TCP demo failed; socket permission may be blocked. Continue with the simulator.)"

step "2. Contact bottleneck: 16 nodes, 1.5 s contacts at 8 kbit/s, 8 KB buffers" \
  "Same contacts and messages for every policy. One seed (101): illustrative only; the 20-seed results are in docs/results-report.md."
echo "Policies (from $FROZEN):"
tr ',' '\n' <<<"$POLICIES" | sed 's/^/  /'
echo "Code used:"
uv run python - $SHOWN <<'EOF'
import inspect, sys
from pathlib import Path
from phoenix.simulator.engine import create_routing_policy
for name in sys.argv[1:]:
    cls = type(create_routing_policy(name))
    print(f"  {name:<22} {cls.__name__} in {Path(inspect.getsourcefile(cls)).relative_to(Path.cwd())}")
EOF
sources phoenix.simulator.scenarios.build_scenario phoenix.simulator.engine.SimulationRunner \
  phoenix.simulator.transfers.TransferEngine
pause
uv run python -m phoenix.simulator.runner --scenario hub_bottleneck --seed 101 --buffer-bytes 8000 \
  --policy "$POLICIES" --output-dir results/demo/hub |
  awk '/=== Comparative/ {on = 1; next} on && /^$/ {on = 0} on'
echo
echo "urgent_on_time / normal_on_time = delivered before TTL / all offered messages of that class."
