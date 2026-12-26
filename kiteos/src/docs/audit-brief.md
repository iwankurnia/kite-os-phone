# KiteOS desktop audit: how every area agent works

Goal (the owner's words): UI/UX and functional audit of every part of the KiteOS desktop and its apps; make sure everything is functional and runs fluidly; stress the UI;
long text wraps instead of making its container grow; "some toggles appear as state buttons, use a toggle where it fits"; **fix everything you find, commit at every step**.
He is not there to ask: decide, and write the decision down.

**Read first (short):** your worktree's CLAUDE.md, docs/AUDIT-2026-12-25.md (the rules; judge by them), the docstring of tests/desk/desk. Search docs/HANDOFF.md and docs/DESKTOP2.md
(grep, never whole: 5,500 lines) for a part before you change how it looks: the owner has decided many things there, with dates; those decisions stand.

**Your worktree** is ~/Project/Personal/kite-os-wt/audit-AREA (branch claude/audit-AREA). Work only in it; never switch branches elsewhere, never git stash, never touch the installed system,
~/.config/kite, the live desktop, or any process you did not start. Install nothing (no apt, pip, sudo). Never open the owner's own files or accounts. Nothing is sent anywhere.

**The desk** (a private KiteOS desktop from YOUR worktree, with the graphics chip, no network, stand-in services):
    . /tmp/claude-1000/s/562743745713/scratchpad/env.sh; W=~/Project/Personal/kite-os-wt/audit-AREA     # after this, desk ... uses your worktree
    desk up AREA [--theme dark] [--text 1.25] [--size 1366x768] [--scale 1.25] [--set layout=tablet] [--standalone] [--app "kite-calc"]
    desk run AREA kite-files; desk tree AREA; desk click AREA "words"; desk key AREA ctrl+f; desk type AREA "abc"; desk shot AREA /tmp/claude-1000/s/562743745713/scratchpad/AREA.png (then Read the picture)
    desk check AREA    desk long AREA    desk frames AREA 3 (run it in the background while you scroll or animate)    desk eval AREA kite-settings 'python'    desk log AREA Traceback
Restart it after a code change (6 s). ONE desk at a time, down when you do not need it, and always at the end: the laptop has 8 GB and the owner is using it.
"desk long" gives every label a long text: judge which of them can really get one (fixed words in a small button cannot). "desk check" has false alarms (PALE on icons-with-text, disabled
things): look at the picture. kite-apphost hosts most apps in one process; --standalone gives each its own.
If the rig itself is wrong or lacks something, mend tests/desk in your worktree and say so in your report.

**What to do for each window, page, pop-up, menu and dialog of your area:**
1. Look: light and dark, text 1.25, 360 x 400 (apps) and 1366 x 768; desk check, desk long, a picture you really look at (alignment, spacing, cut words, wrong symbols, inconsistent patterns).
2. Use: press every control, by mouse and by keyboard (Tab order, Enter, Space, Escape), with awkward input (empty, very long, emoji, "/" and quotes), and services that are missing or fail. Read the
   code beside it for what the desk cannot do. Anything that raises, hangs, lies about its state, loses data or leaves a spinner is a fault.
3. Fluid: desk frames while scrolling, resizing, opening; blocking calls (subprocess.run, sync D-Bus, big file reads) on the main loop.
4. Fix it, at the cause, in the simplest way, in the style of the code around it (comments say why, British English, no needless comments). Prefer the helpers in kiteui. A bug fix gets a test beside the existing ones when it
   can be tested without a screen. Run the tests of what you touched: REPO=$W N=4 /tmp/claude-1000/s/562743745713/scratchpad/t.sh tests/shell/test_x.py ... (never the whole suite; the main session does that). tests/shell/test_settings_problems.py::test_report_name_and_folder fails here before any change.
5. Commit each finished piece in your branch (small commits, "Files: what is better for the user", ending with the line: Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>) and push the branch. Uncommitted work is lost at a usage limit.

**Do not edit** (the main session's; ask for a change in your report, or commit it apart with "shared:" in the subject if you cannot go on without it): kiteui.py, kitespoken.py, kitetouch.py, kitetheme.py, kite-ui*.css, kite-dark.css, DEBIAN/control versions,
docs/HANDOFF.md, docs/release-notes. Do not redesign: no new features, no moved pages. Ideas that need the owner's taste go in the report under "Proposals", not in the code.
Battery first: no polling, no timers while idle.

**Keep notes** in docs/audit/AREA.md in your worktree (create it; what was looked at, each fault in one line with its fix, what is left, proposals), current at every commit, so that somebody else can go on from it.
**Report** at the end in at most 60 lines: faults fixed (user's view, one line each), what you could not check and why, shared changes needed, proposals. Do not start sub-agents.
