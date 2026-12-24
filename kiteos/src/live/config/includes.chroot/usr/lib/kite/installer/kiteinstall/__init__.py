"""KiteOS's own installer back end (part A of
docs/notes/own-installer-and-setup.md, section 8).

  probe.py    what the computer has: disks, partitions, other systems
  planner.py  a plan (JSON from the installer app) -> the steps and their
              actions; pure, so it is tested with recorded tool output
  actions.py  one thing to do: a command, a file to write, a check
  runner.py   runs the steps, prints STEP/PROGRESS/LOG/DONE/FAILED, logs
  cli.py      kite-install-run probe | run PLAN.json [--dry-run]
"""
