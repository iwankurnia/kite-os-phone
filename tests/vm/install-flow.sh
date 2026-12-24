#!/bin/bash
# Drive KiteOS's own installer in a running live VM, the way a person would:
# open it, Welcome, "Erase the disk and install KiteOS", no encryption,
# Install, and wait until it has finished. The first-start setup (account,
# network, ...) then runs at the installed system's first start; see
# run_setup in ci-vm-test.sh for driving it.
#   install-flow.sh VMNAME
# KITE_INSTALL_X/Y: where "Install KiteOS" is on the live taskbar; with
# KITE_INSTALL_X=none the installer is taken as already open (the stick
# was started as "Install KiteOS").
set -euo pipefail
cd "$(dirname "$0")"
VM=$1
k() { ./kitevm.py "$@"; }
# The buttons are found by OCR (kitevm.py reads the accent-filled "Next" on
# its own), not by coordinates.
next() { k clicktext "$VM" 'Next' 60 --last >/dev/null; sleep 4; }

# The live session's taskbar pins "Install KiteOS" first among the apps.
if [ "${KITE_INSTALL_X:-596}" != none ]; then
    k click "$VM" "${KITE_INSTALL_X:-596}" "${KITE_INSTALL_Y:-748}"
fi
k wait "$VM" 'Welcome to KiteOS' 600 >/dev/null
sleep 3
next                                                  # Welcome -> Where should KiteOS go?
k wait "$VM" 'Where should' 120 >/dev/null
k clicktext "$VM" 'Erase the disk' 60 >/dev/null; sleep 2
next                                                  # -> Encrypt KiteOS? (left off)
k wait "$VM" 'Encrypt KiteOS' 60 >/dev/null
next                                                  # -> Ready to install
k wait "$VM" 'Ready to install' 60 >/dev/null
k keys "$VM" ret                                      # Install has the keys
k wait "$VM" 'KiteOS is installed|could not be installed' 3600 --nudge
