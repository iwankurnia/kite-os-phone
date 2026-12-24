"""How apps live on a phone: open, paused, checking for messages, ended to
save memory; and when the phone itself sleeps. docs/BACKGROUND.md has the
whole model. The work runs inside kite-powerd (service.attach); other
programs use client.py or org.kiteos.Life1 on the session bus."""
