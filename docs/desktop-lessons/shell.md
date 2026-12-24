# What the phone's shell taught that KiteOS on laptops could use

Found while the shell for the phone was made (kite-mobile, `phoneshell`). Nothing here was changed for laptops.

1. **The clock after sleep.** A timer of GLib counts awake time: after a sleep, a clock that waits for "the next minute" may be up to
   a minute late, and wrong until then after the clock was set. `phoneshell/minutes.py` uses the kernel's timer on the wall clock
   (`timerfd` with TFD_TIMER_CANCEL_ON_SET): right at once after a wake and after network time arrives, one wake a minute, none while
   nobody can see a clock. 40 lines, no new dependency (Python 3.13).
2. **Answers in notifications.** The laptop's server tells a sender "closed" when its card goes. An app that has heard that takes no
   answer any more. If the note stays alive until it is read or cleared, Reply (KDE's `inline-reply`) and buttons still work from
   the list an hour later. `x-kite-private` marks words that are not for a locked screen.
3. **Guessing a PIN or password** is slowed down only on the lock screen's own picture today; `su`, `sudo`, polkit and a new lock program
   start from zero. `kite-pin-guard` counts in PAM itself, survives a restart, and keeps a count for root's programs that the
   person's own cannot reset. On a laptop with a disk that is not encrypted this matters less, but a six-digit PIN is only safe with it.
4. **`pactl subscribe` runs all day** for the taskbar's volume symbol. Where the symbol is not in sight (tablet layout, hidden taskbar) it
   could stop, as the phone does it: started when a volume can be seen.
5. **Memory comes back** with `malloc_trim(0)` a few seconds after a large panel closed; glibc keeps it otherwise. One call, no cost while idle.
6. **Icons of one size do not look it.** `phoneshell/apps.py`, `even()`: scaled by filled area and outline together, placed by weight. The
   dock of the tablet layout and Start's pinned row could use it.
7. **A portal back end for questions** (camera, microphone, place): the shell can ask them in its own cards with about 40 lines
   (`phoneshell/ask.py`, Access) instead of GTK's window.
