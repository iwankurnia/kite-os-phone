"""The login keyring, on which the browser's saved passwords and a locked stick's hang: made and opened by the sign-in with the PIN
(pam_gnome_keyring), and nobody is asked again. Used by the machine that starts for the first time, and by services/keys.py."""
LOCKED = ("busctl --user --timeout=20 get-property org.freedesktop.secrets /org/freedesktop/secrets/collection/login "
          "org.freedesktop.Secret.Collection Locked")
EVIDENCE = ("ls -la /home/{0}/.local/share/keyrings; grep -rn keyring /etc/pam.d | cut -c1-120; ls /usr/lib/*/security/pam_gnome_keyring.so; "
            "journalctl -b --no-pager -o short-monotonic | grep -iE 'gkr-pam|keyring|gcr' | tail -n 12 | cut -c1-200; pgrep -af 'keyring|gcr'")


def as_person(account, command):
    return "runuser -u %s -- env XDG_RUNTIME_DIR=/run/user/$(id -u %s) %s" % (account, account, command)


def check(vm, r, account, when="after the sign-in"):
    vm.wait("[ -e /home/%s/.local/share/keyrings/login.keyring ]" % account, "the login keyring", 30)
    _code, text = vm.run(as_person(account, LOCKED), 40)
    good = r.check("the login keyring is there and open %s" % when, text.strip() == "b false", text[-200:])
    if not good:
        r.note("The login keyring %s" % when, vm.run(EVIDENCE.format(account), 60)[1])
    return good
