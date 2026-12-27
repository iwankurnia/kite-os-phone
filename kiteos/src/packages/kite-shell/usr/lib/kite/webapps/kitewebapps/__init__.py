"""Web Apps (docs/WEBAPPS.md): a web page as an app of its own, awake in the
background when it should be.

Nothing here needs GTK. What knows nothing of the browser either, and can be
used with another one (KiteOS on the phone):
    store       the apps' records, where things lie, their launchers
    rules       when a check may run and when it is over; what is told
    fetch       a small careful HTTP client
    lookup      a page's name, start address and icons
    pictures    icons: decoded in a process of their own, cropped, letters
    words       what is said to a person, in one place
What is Brave's (or another Chromium's):
    brave       which one there is, its command lines, its settings
    pipe        talking to one without a window
    page.js     notifications taken before they reach Brave's own sender
    background  a check, and staying connected
    send        notifications to the desktop
"""
