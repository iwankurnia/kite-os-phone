"""What the KiteOS lock screen (kite-lock) and login screen (kite-greeter)
share: one look, one set of widgets.

Without GTK (tested without a screen):
  clock      the clock's text and when to wake next
  people     who can log in, and their pictures
  sessions   the sessions the login screen offers
  greetd     greetd's IPC: framing and the login conversation
  loginconf  the login screen's background and accent
  wallpaper  the desktop's wallpaper, sharp and frosted (acrylic, cached)
  auth       the password check (PAM)
  system     logind, UPower and NetworkManager over D-Bus (Gio only)

With GTK:
  ui         the backdrop, the clock, the sign-in, the corners
"""
