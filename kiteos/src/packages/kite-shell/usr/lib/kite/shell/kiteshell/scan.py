"""Refresh for the Wi-Fi and Bluetooth lists of the quick settings card: one
search for networks or devices, on request, that always ends. Part of
kite-shell; no GTK here (the card draws the button, these say when it is
busy), so the tests can drive them with fakes.

Wi-Fi: NetworkManager is asked once to scan each Wi-Fi device
(request_scan_async). The search is over when the device's LastScan moves
on (NetworkManager has the new list; its AccessPointAdded/Removed signals
fill the card's list as usual). When NetworkManager answers "already
scanning" or "not right after a scan", the scan it is doing counts: wait for
its LastScan. Any other answer (the radio is off or not ready) ends it at
once. A last-resort timer ends it after WIFI_LIMIT_S if LastScan never moves.

Bluetooth: BlueZ discovery (StartDiscovery) for BT_LIMIT_S, then
StopDiscovery; devices appear through BlueZ's InterfacesAdded and
PropertiesChanged, which the card already listens to. stop() (the page or
the card closing) ends it early, and discovery with it.

Costs: nothing while idle. While searching, one one-shot timer and the
radio's own scan; discovery never outlives the search.
"""

WIFI_LIMIT_S = 15
BT_LIMIT_S = 20

# NetworkManager's refusals that mean "a scan is running or has just run":
# its LastScan will move (or has the fresh list) without a new request.
_WAIT_WORDS = ("already", "immediately", "following previous", "in progress", "busy")


def scan_will_come(message):
    """True when NetworkManager's refusal of a scan request only means a
    scan is running already or has just run."""
    text = (message or "").lower()
    return any(word in text for word in _WAIT_WORDS)


class WifiScan:
    """One NetworkManager scan of every Wi-Fi device given to start().
    ON_BUSY(bool) is told when the search starts and ends; TIMEOUT_ADD(s,
    fn) and SOURCE_REMOVE(id) are GLib's (fakes in the tests)."""

    def __init__(self, on_busy, timeout_add, source_remove, limit=WIFI_LIMIT_S):
        self.on_busy = on_busy
        self.timeout_add = timeout_add
        self.source_remove = source_remove
        self.limit = limit
        self.busy = False
        self.waiting = set()                # devices whose LastScan has to move
        self.handlers = []                  # (device, handler id)
        self.timer = 0

    def start(self, devices):
        """Ask for a scan. False (nothing asked) when one is running already
        or there is no Wi-Fi device."""
        devices = [d for d in devices or [] if d is not None]
        if self.busy or not devices:
            return False
        self.busy = True
        self.waiting = set(devices)
        for device in devices:
            try:
                self.handlers.append((device, device.connect("notify::last-scan", self.on_last_scan)))
            except TypeError:
                pass                        # an old NetworkManager without LastScan: the timer ends it
        self.timer = self.timeout_add(self.limit, self.on_limit)
        self.on_busy(True)
        for device in devices:
            try:
                device.request_scan_async(None, self.on_requested)
            except (AttributeError, TypeError) as e:
                self.refused(device, str(e))
        return True

    def on_requested(self, device, result):
        try:
            device.request_scan_finish(result)
        except Exception as e:              # GLib.Error: NetworkManager said no
            message = getattr(e, "message", None) or str(e)
            if not scan_will_come(message):
                self.refused(device, message)

    def refused(self, device, message):
        """The radio is off, blocked or not ready: no scan will come from it."""
        print("kiteshell.scan: Wi-Fi: %s" % message)
        self.done_with(device)

    def on_last_scan(self, device, _pspec=None):
        self.done_with(device)

    def done_with(self, device):
        self.waiting.discard(device)
        if self.busy and not self.waiting:
            self.stop()

    def on_limit(self):
        self.timer = 0
        self.stop()
        return False

    def stop(self):
        """End the search (also when the page closes); safe to call twice."""
        for device, handler in self.handlers:
            try:
                device.handler_disconnect(handler)
            except (AttributeError, TypeError):
                pass
        self.handlers = []
        self.waiting = set()
        if self.timer:
            self.source_remove(self.timer)
            self.timer = 0
        if self.busy:
            self.busy = False
            self.on_busy(False)


class BluetoothScan:
    """BlueZ discovery for LIMIT seconds. DISCOVER(on) starts or stops it
    and says (for on) whether it started (False: Bluetooth is off or there
    is no adapter)."""

    def __init__(self, discover, on_busy, timeout_add, source_remove, limit=BT_LIMIT_S):
        self.discover = discover
        self.on_busy = on_busy
        self.timeout_add = timeout_add
        self.source_remove = source_remove
        self.limit = limit
        self.busy = False
        self.timer = 0

    def start(self):
        if self.busy:
            return False
        if not self.discover(True):
            return False
        self.busy = True
        self.timer = self.timeout_add(self.limit, self.on_limit)
        self.on_busy(True)
        return True

    def on_limit(self):
        self.timer = 0
        self.stop()
        return False

    def stop(self):
        """Stop discovery and the timer; safe to call twice."""
        if self.timer:
            self.source_remove(self.timer)
            self.timer = 0
        if self.busy:
            self.busy = False
            self.discover(False)
            self.on_busy(False)
