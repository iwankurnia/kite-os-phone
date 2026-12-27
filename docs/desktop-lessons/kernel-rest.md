# Lessons from the kernel's open points

## Each Wi-Fi network sees an address of its own
- **What:** NetworkManager uses the card's factory address in every network unless told otherwise. With `wifi.cloned-mac-address=stable-ssid` each network sees one made for it, always the same there. Cafés and shops
  that share what they see cannot follow the laptop; a router at home that knows its devices by address meets a new one once.
- **Evidence:** `packages/kite-device-phone/usr/lib/NetworkManager/conf.d/60-kite-phone.conf`; phones do so since Android 10 and iOS 14. Expected, not measured.
- **In kite-os today:** no `cloned-mac-address` anywhere in `packages/`, so the factory's address.
- **Change:** a file of three lines in kite-system; small. An office that lets only known addresses in needs the factory's for that network (`nmcli connection modify NAME wifi.cloned-mac-address permanent`), so
  Settings > Network would want a row for it: small to medium. Only for connections made from then on, or the change surprises.
- **How to check:** `ip link show wlan0` in two networks: two addresses, neither the one that `ethtool -P wlan0` says.
