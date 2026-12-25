# Hand-over: audit of calls, texts, contacts, alarms and the modem daemon (branch wip/audit-calls)

Independent audit, begun 25 December 2026 on main 50e7eddf. Nothing here has run on the phone.

## State
Round 1 (security) and 2 (reliability) read through; fixes under way. Done and pending are kept true here.

### Done
- `kite-modemd`: hold, a second call each way, refusing one (`AT+CHLD` 0, 1, 1x, 2 over `SS_MANAGE_CALL`), the PUK, the tries that are left (`*EPIN`),
  emergency calls as such (type 7), and without a SIM card over the event socket (`emergency N`, `hangup`).
- Found on the way and mended there: a second caller who hangs up ended the first call in ModemManager; "End" before the modem had reported the
  call did nothing, and the call went on unseen; a call that took over 2 s to begin was taken for ended; after "Decline" it could ring again.

### Still to do, found by reading
- service: a damaged or locked database while it runs stops the ringing; names of texts repeat after a restart of the phone (a text can be lost or land in
  another conversation); incomplete texts fill the modem's 255 places; binary texts show as empty; the place named for a link can be wrong (`\`, `#`).
- clock: a full disk keeps an alarm from ringing; an alarm in the hour that daylight saving skips never rings; the volume is put back while a call
  rings (alarm and call share a file); a crash of the service in a call leaves the alarm silent.
- contacts: opening a `.vcf` takes people in unasked; a card with a large picture or an odd character set.
- screens: rounds 3 to 5.
