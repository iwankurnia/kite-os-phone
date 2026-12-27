#!/bin/bash
# Inside tests/local/run.sh: every suite but tests/test-shell.sh, one line each.
# (a script of its own: in a subshell before "&&", "set -e" would not stop at a fault)
{ echo "set -euo pipefail"; sed -n '/^echo "== shellcheck"/,/^tests\/test-system.sh/p' tests/run-all.sh | sed '$d'; } > /tmp/lint.sh
if bash /tmp/lint.sh > /tmp/lint.log 2>&1; then echo "OK   lint and package build"; else echo "FAIL lint and package build"; tail -30 /tmp/lint.log; fi
for t in system update hardware bios graphics howdy storage password-guard flavour firewall notes machines git-credentials installer installer-app setup; do
  tests/test-$t.sh > /tmp/$t.log 2>&1 && echo "OK   $t: $(grep -E 'passed' /tmp/$t.log | tail -1)" || { echo "FAIL $t: $(grep -E 'passed|failed' /tmp/$t.log | tail -1)"; grep -E "FAIL|^E  |^FAILED|Error" /tmp/$t.log | head -20; }
done
