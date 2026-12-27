"""What a computer at home gives: shared folders by SMB and SSH in Files, a server for Notes, a printer (guest/world.sh, house)."""
import time

from .phone import SLOW


def house(phone):
    phone.on_wifi()
    _code, text = phone.world("house", 200)
    phone.check("a computer at home with shared folders, a repository and a printer", phone.until(
        "n=0; for p in 445 22 8443 8631; do timeout 5 bash -c \"</dev/tcp/192.168.77.1/$p\" && n=$((n + 1)); done; [ $n = 4 ]", "its ports", 60),
        text[-300:] + phone.out("journalctl -b --no-pager -u 'kite-test-*' | tail -n 15"))


def shares(phone):
    phone.go_home()
    phone.files()
    to_shares(phone)


def connect(phone, address):
    phone.tap("Add a network folder" if phone.here("Add a network folder", 2) else "Add a folder", 2)
    phone.type(address)
    phone.tap("Connect", 3)


def to_shares(phone):
    """Files is where it was left: in a folder."""
    for _i in range(5):
        if phone.here("Shares"):
            break
        phone.back()
    phone.tap("Shares", 2)


def by_smb(phone):
    shares(phone)
    phone.shot("shares-none")
    connect(phone, "\\\\192.168.77.1\\harbour")
    phone.check("a shared folder of a computer asks for name and password", phone.see("Sign in to open it", limit=60), " | ".join(phone.words())[:400])
    phone.shot("smb-question")
    phone.over(phone.account, "keeper")
    phone.fill("Password", "wrong")
    phone.tap("Open", 4)
    time.sleep(4 * SLOW)
    phone.shot("smb-wrong")
    again = phone.see("was not right", "Could not connect", limit=60)
    phone.check("a wrong password: it says that it was wrong, and asks again", again, " | ".join(phone.words())[:400])
    if "Could not" in again:
        phone.tap("Connect", 3)
    phone.fill("Password", "maple-harbour")
    phone.tap("Open", 4)
    phone.check("with the right one the folder opens", phone.here("Tides.txt", 90), " | ".join(phone.words())[:400])
    phone.shot("smb-open")
    phone.tap("Tides.txt", 8)
    phone.check("a text in it opens", phone.here("Tides.txt", 40) and phone.see("Plain text", "Ln 1", limit=20), " | ".join(phone.words())[:300])
    # and something goes there
    phone.run("head -c 3000000 /dev/urandom > {0}/Documents/Chart.bin; chown {1}: {0}/Documents/Chart.bin".format(phone.home, phone.account))
    phone.go_home()
    phone.files(phone.home + "/Documents")
    phone.tap("More for Chart.bin", 1.5)
    phone.tap("Copy", 2)
    to_shares(phone)
    phone.shot("shares-list")
    phone.tap("harbour", 4)
    phone.tap("Put them here", 5)
    phone.check("a file is copied onto it, whole", phone.until("cmp %s/Documents/Chart.bin /run/kite-test/harbour/Chart.bin" % phone.home, "the copy", 60),
                " | ".join(phone.words())[:200] + phone.out("ls -la /run/kite-test/harbour"))


def server_gone(phone):
    phone.run("systemctl stop kite-test-smb kite-test-ssh")
    phone.go_home()
    phone.files()
    to_shares(phone)
    phone.tap("harbour", 5)
    time.sleep(20 * SLOW)
    phone.shot("smb-gone")
    phone.check("a computer that is off: Files stay alive and say something", phone.state().get("base") == "app" and len(phone.words()) > 1, " | ".join(phone.words())[:300])
    phone.r.note("The computer with the folder has gone", " | ".join(phone.words()))
    phone.world("house_on")
    phone.run(phone.user("gio mount -u smb://keeper@192.168.77.1/harbour; gio mount -u smb://192.168.77.1/harbour; true"), 40)


def by_ssh(phone):
    if not phone.ok("systemctl is-active kite-test-ssh"):
        phone.world("house_on")
    phone.run(phone.user("pkill -KILL -f kite-apphost; true"))
    shares(phone)
    connect(phone, "sftp://keeper@192.168.77.1/run/kite-test/harbour")
    time.sleep(3 * SLOW)
    phone.shot("sftp-question")
    words = " | ".join(phone.words())
    if "right computer" in words or "dentity" in words or "fingerprint" in words or "erify" in words:
        phone.check("a server nobody has met before: the phone asks whether it is the right one", True, words[:300])
        for button in ("It is the right one", "Log In Anyway", "Log in anyway", "Connect anyway", "Continue"):
            if phone.here(button):
                phone.tap(button, 3)
                break
    phone.check("then for the password", phone.see("locked with a password", "Sign in", "Password", limit=60), " | ".join(phone.words())[:300] + phone.out(
        "journalctl -b --no-pager -o cat -u kite-test-ssh | tail -n 8; " + phone.user("timeout 20 ssh -v -o StrictHostKeyChecking=no -o BatchMode=yes keeper@192.168.77.1 true 2>&1 | tail -n 8")))
    phone.type("maple-harbour")
    phone.tap("Open", 5)
    phone.check("a folder on a server with SSH opens", phone.here("Tides.txt", 90), " | ".join(phone.words())[:400])
    phone.shot("sftp-open")


def disconnected(phone):
    phone.go_home()
    phone.files()
    to_shares(phone)
    name = next((c for c in phone.ask("controls") if c.startswith("More for")), None)
    phone.check("the connected folder is on the list", name, phone.ask("controls"))
    phone.tap(name, 1.5)
    phone.tap("Disconnect", 4)
    phone.check("Disconnect lets go of it", phone.until("! " + phone.user("gio mount -l | grep -q sftp://"), "nothing mounted", 30), phone.out(phone.user("gio mount -l")))


def printers(phone):
    """The printer is on the Wi-Fi, the firewall is the real one: a network is public until somebody says otherwise."""
    phone.settings("printers")
    time.sleep(8 * SLOW)
    phone.shot("printers-public")
    words = " | ".join(phone.words())
    phone.check("on a public network the page says why there is no printer", "ublic" in words and "Hall" not in words, words[:400])
    phone.run("/usr/lib/kite/firewall/kite-firewall-helper network $(nmcli -g connection.uuid con show Harbour) private", 30)
    phone.settings("network")
    phone.settings("printers")
    found = phone.see("Hall printer", limit=60)
    phone.shot("printers")
    phone.check("on a private one the printer is there by itself", found, " | ".join(phone.words())[:300] + phone.out(phone.user("lpstat -e") + "; avahi-browse -tr _ipp._tcp | tail -n 8", 60))
    phone.tap("Hall printer", 1)
    phone.shot("printer-tapped")
    chosen = phone.see("printed to first", limit=30)
    if not chosen:
        phone.r.note("The printer was not chosen", "%s; %s\n%s\n%s" % (phone.touched, phone.ask("find", "Hall printer"), phone.ask("said"), phone.out(phone.user("kite-wf views") + "; "
            "find / -xdev -name lpoptions 2>/dev/null; pgrep -af 'lpoptions|lpstat'; tail -n 5 /var/log/cups/error_log; "
            "journalctl -b --no-pager -o cat _UID=$(id -u %s) | grep -viE activ | tail -n 25" % phone.account)))
    phone.check("a tap makes it the one that is printed to first", chosen, "%s " % phone.ask("said") + " | ".join(phone.words())[:200] + phone.out(
        "cat %s/.cups/lpoptions; date; %s 2>&1; echo $?; date; %s 2>&1" % (phone.home, phone.user("lpoptions -d Hall_printer"), phone.user("lpstat -l -e")), 60))
    phone.run("printf 'A letter\\n' > {0}/Documents/Letter.txt; chown {1}: {0}/Documents/Letter.txt".format(phone.home, phone.account))
    phone.go_home()
    phone.files(phone.home + "/Documents")
    phone.tap("More for Letter.txt", 1.5)
    phone.tap("Share", 3)
    phone.tap("Print", 4)
    phone.check("Share, Print: the sheet has the printer", phone.see("Hall printer", limit=40), " | ".join(phone.words())[:300])
    phone.shot("print-sheet")
    phone.tap("Hall printer", 5)
    phone.check("and the letter comes out", phone.until("ls -A /run/kite-test/paper | grep -q .", "the paper", 120),
                phone.out("lpstat -W all -o; lpstat -t; tail -n 5 /var/log/cups/error_log; journalctl -b --no-pager -u kite-test-printer | tail -n 5", 30))




def notes_sync(phone):
    """Notes with a server that wants a token: what is written here is there, and what is written there comes here."""
    phone.run(phone.user("setsid -f kite-notes > %s/notes.log 2>&1" % phone.home), 30)
    time.sleep(12 * SLOW)
    phone.shot("notes")
    for _again in range(3):
        phone.tap("More", 2)
        phone.shot("notes-more")
        phone.tap("Settings", 3)
        phone.shot("notes-settings")
        if phone.here("Set up sync", 10):
            break
        phone.r.note("Notes' settings did not come", phone.out("tail -n 30 %s/notes.log" % phone.home))
    phone.tap("Set up sync", 2)
    phone.fill("Address of the repository", "https://router.house:8443/notes.git")
    phone.fill("User name", "keeper")
    phone.fill("Access token", "a-wrong-one")
    phone.tap("Connect", 5)
    said = phone.see("token", "refused", "not let", limit=60)
    phone.shot("notes-wrong-token")
    phone.check("a wrong token is said to be refused", any(w in said.lower() for w in ("refused", "not take", "wrong", "did not", "not let")), " | ".join(phone.words())[:500])
    phone.over("a-wrong-one", "token-of-the-tide")
    phone.tap("Connect", 5)
    said = phone.see("Notes syncs with", limit=90)
    phone.check("with the right one Notes syncs", said, " | ".join(phone.words())[:500] + phone.out("journalctl -b --no-pager -u kite-test-git | tail -n 5"))
    phone.shot("notes-synced")
    phone.tap("New notebook", 3)
    phone.shot("notes-new")
    for button in ("Create", "Make", "Done"):
        if phone.here(button, 1):
            phone.tap(button, 4)
            break
    phone.vm.drag(100, 300, 260, 420)           # a stroke
    time.sleep(3 * SLOW)
    phone.back(3)
    ok = phone.until("[ -n \"$(git -C /run/kite-test/git/notes.git log --oneline --all 2>/dev/null)\" ]", "something on the server", 180)
    phone.check("what is drawn is on the server half a minute later", ok, phone.out("git -C /run/kite-test/git/notes.git log --all --stat | head -n 20; journalctl -b --no-pager -u kite-test-git | tail -n 5"))
    kept = phone.out("grep -rl token-of-the-tide /home/%s --include=* 2>/dev/null | xargs -r stat -c '%%a %%U %%n'" % phone.account)
    phone.check("the token is kept for nobody else to read", kept and all(line.startswith("600 ") for line in kept.splitlines()), kept)


TESTS = (house, by_smb, server_gone, by_ssh, disconnected, printers, notes_sync)
