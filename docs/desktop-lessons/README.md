# Lessons for the KiteOS desktop

The owner asked on 24 December 2026 to learn along the way what this project can bring to the KiteOS desktop
(laptops and PCs with Intel or AMD processors). Each track keeps its own file here, `<track>.md`.

A lesson earns its place when it would help a laptop: longer battery life, less memory, smoother, more reliable, or
less work to maintain. Write for each:

- **What** it is, in one or two sentences, and what the user of a laptop would notice.
- **Evidence:** where we saw it (file, measurement, source), and whether it is measured or expected.
- **In kite-os today:** checked in its source, with the file. Leave out what it already does.
- **Change:** which kite-* package, how large (small, medium, large), what could go wrong.
- **How to check it** on a laptop.

Already taken over in KiteOS 2026.12.4, do not repeat: shared timer moments, the keep-alive API, one power daemon,
fix packages per computer, standard D-Bus APIs, crash logs kept from the last boot, graphics settings per driver.

**The list for the owner, in order: [RANKED.md](RANKED.md).**

Nothing here changes kite-os. The main session puts the best ones together for the owner, who chooses; the work is
then done in kite-os under its own rules (review before commit, shipped in a kite-* package).
