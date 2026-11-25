#!/usr/bin/env bash
# Runs on the system under test: stops the recording that stats_start.sh began.
[ -f "$HOME/stats.pid" ] && kill "$(cat "$HOME/stats.pid")" 2>/dev/null
rm -f "$HOME/stats.pid"
true
