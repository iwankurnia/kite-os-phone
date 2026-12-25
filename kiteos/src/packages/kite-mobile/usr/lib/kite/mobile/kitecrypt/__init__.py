"""The encryption of the owner's home, for the phone's screens. The work is done by
the package kite-crypt (crypt/, docs/ENCRYPTION.md); without it everything here says
"not encrypted".

  client.py    asks kite-crypt through its socket
  words.py     what is said to people: one place, so that it stays true
  card.py      the recovery key on a memory card or stick
  keyview.py   the recovery key on the screen
  step.py      a step of the first start         (phonesetup.steps)
  page.py      Settings > Security > Encryption  (phonesettings.pages.security)
  recover.py   "Forgot your PIN?" at the sign-in (phonelock.screen)"""
