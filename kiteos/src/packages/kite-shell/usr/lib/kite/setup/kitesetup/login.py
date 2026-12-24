"""Opening the desktop at the end of setup: the new account is logged in
through greetd's own protocol, as the login screen (kite-greeter) does it.

Setup runs as greetd's greeter ([default_session], $GREETD_SOCK set), so it
can ask greetd to log someone in: create_session, PAM's questions answered
with the password the person typed on the Account page, then start_session
with the session the login screen would start (KiteOS's, from
/usr/share/wayland-sessions, with the same environment). PAM sees the
password, so pam_gnome_keyring makes the login keyring with it, exactly as
at a normal login. When the app then exits, greetd starts the session.

Two halves, both blocking (call them off the main loop):
  authenticate(name, password)  -> a Login that is "ready", or an error
  start(login)                  -> starts the session, or an error
Between them the app may still change things as root (the sign-in places,
then `kite-setup-apply finish`): PAM read its files when the attempt began.

The password lives only in memory: after a restart in the middle of setup
it is gone, and the login screen takes over instead (see pages.ReadyPage).
"""
import os

DEFAULT_SESSION = (["/usr/lib/kite/shell/kite-session"],
                   ["XDG_SESSION_TYPE=wayland", "XDG_SESSION_DESKTOP=kite", "XDG_CURRENT_DESKTOP=KiteOS"])


class LoginFailed(Exception):
    """greetd did not log the account in; the login screen will."""


def session():
    """(command, environment) of the session the login screen starts first."""
    from kitelock import sessions
    dirs = tuple(filter(None, [os.environ.get("KITE_SETUP_SESSIONS")])) or sessions.DIRS
    found = sessions.load(dirs)
    if not found:
        return DEFAULT_SESSION
    first = found[0]
    return first.command, sessions.environment(first)


def authenticate(name, password, client=None):
    """Log NAME in at greetd with PASSWORD; returns the ready Login.
    Notes PAM gives on the way are passed over; a question that is not the
    password (a code) cannot be answered here, so that is a failure."""
    from kitelock import greetd
    client = client or greetd.Client()
    login = greetd.Login(client)
    try:
        step = login.begin(name)
        answered = False
        while step.kind == "ask":
            if not step.secret or answered:
                login.cancel()
                raise LoginFailed("greetd asked for more than the password: %s" % step.text)
            answered = True
            step = login.answer(password)
        if step.kind != "ready":
            raise LoginFailed(step.text or "greetd did not log %s in" % name)
        return login
    except greetd.GreetdError as e:
        client.close()
        raise LoginFailed(str(e))
    except LoginFailed:
        client.close()
        raise


def cancel(login):
    """Drop an attempt that will not be started (finish failed)."""
    login.cancel()
    login.client.close()


def start(login):
    """Start the session of the account LOGIN logged in; greetd starts it
    once this program has exited."""
    from kitelock import greetd
    command, env = session()
    try:
        step = login.start(command, env)
    except greetd.GreetdError as e:
        raise LoginFailed(str(e))
    finally:
        login.client.close()
    if step.kind != "started":
        raise LoginFailed(step.text or "greetd did not start the session")
