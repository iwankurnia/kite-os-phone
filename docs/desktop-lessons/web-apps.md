# For the laptops, from the phone's web apps (27 December 2026)

Checked against kite-os v2026.12.24.
- **`kitewebapps.share`** (new here, no GTK): a site's `share_target` (GET only), so that words can be shared into a web app. The look-up reads it from the manifest it has already. Worth having where KiteOS shares words.
- **`store.HOST`** (`/usr/share/kite/webapps/host.json`): what differs on a computer with another browser stands in one file; without it nothing changes. It lets both take the library as it is.
- **A page that grows:** outlook.live.com without anybody signed in took 1.7 GB within seconds in WebKitGTK. On the laptops the scope's MemoryMax stands against that; whether it ends the check in words a person understands was never tried there.
