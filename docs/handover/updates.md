# Hand-over: updates on the phone

Branch `wip/updates`, begun on 25 December 2026. Nothing here has run on a phone, and nothing is published.

| Part | State |
|---|---|
| `boot-partition` (writes BOOT), `kite-kernel` (when and what), records in `/var/lib/kite/boot` | written, tests `tests/test-kernel-update.py` |
| Start-up image: puts the former kernel back after three failed starts | written, tests in `tests/vm` (`kernel_update`) |
| uniLoader: a second kernel in BOOT, started with volume down | written, tests `tests/boot/run.sh`, `tests/boot/qemu.sh` |
| Packages: `kite-kernel-<device>-<date>` (modules), `kite-boot-<device>` (the file) | written |
| `kite-update` on a phone, release workflow, signing, Settings and App Centre, documents, audit | to do |
