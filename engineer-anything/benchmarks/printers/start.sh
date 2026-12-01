#!/bin/sh
# Starts OctoPrint (virtual printer) on :5000 and Moonraker on :7125 with throwaway state.
set -eu
OP=/data/octoprint
MR=/data/moonraker
mkdir -p "$OP" "$MR/config" "$MR/gcodes" "$MR/logs" "$MR/database"
cp /opt/ea-printers/octoprint-config.yaml "$OP/config.yaml"
cp /opt/ea-printers/moonraker.conf "$MR/config/moonraker.conf"
/opt/octoprint/bin/octoprint --basedir "$OP" user add "${EA_OP_USER:-ea}" --password "${EA_OP_PASSWORD:-ea-test-only}" --admin >/dev/null
/opt/octoprint/bin/octoprint --basedir "$OP" serve --host 0.0.0.0 --port 5000 >"$OP/serve.log" 2>&1 &
/opt/moonraker/bin/python /opt/moonraker-src/moonraker/moonraker.py -d "$MR" >"$MR/logs/stdout.log" 2>&1 &
wait
