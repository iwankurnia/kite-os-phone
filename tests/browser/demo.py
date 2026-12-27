"""Pages for the pictures: made up, with drawings of their own, no word or picture from a real site."""

SKY = ("<svg viewBox='0 0 360 200' width=100% style='display:block'><defs><linearGradient id=g x2=0 y2=1><stop stop-color=#4b97e6 />"
       "<stop offset=1 stop-color=#bfe1fb /></linearGradient></defs><rect width=360 height=200 fill=url(#g) />"
       "<g fill=#fff opacity=.8><ellipse cx=70 cy=44 rx=46 ry=11 /><ellipse cx=290 cy=30 rx=38 ry=9 /></g>"
       "<path d='M0 170Q180 150 360 172V200H0z' fill=#e9c98a /><path d='M160 60l24-30 20 34-26 18z' fill=#F47E60 />"
       "<path d='M270 90l14-17 12 20-15 11z' fill=#FBC448 /><path d='M66 100l12-14 10 16-12 9z' fill=#5340D2 />"
       "<path d='M178 82C170 120 190 140 175 172M281 104 262 170M77 111 96 174' fill=none stroke=#fff /></svg>")
CSS = ("<style>:root{color-scheme:light dark}body{margin:0;font:16px/1.5 Inter,sans-serif}main{padding:18px 20px}h1{font-size:26px;line-height:1.15;margin:6px 0}"
       "h2{font-size:17px;margin:22px 0 6px}.k{font-size:12px;font-weight:600;letter-spacing:.6px;color:#c2410c}"
       ".b{display:inline-flex;align-items:center;height:48px;padding:0 20px;border-radius:24px;background:#c2410c;color:#fff;font-weight:600;"
       "text-decoration:none;border:0;font:inherit;margin:6px 6px 6px 0}.r{display:flex;gap:16px;padding:10px 0;border-bottom:1px solid #8883}"
       "input,select,textarea{font:inherit;width:100%;box-sizing:border-box;height:48px;padding:0 12px;margin:4px 0 12px;border:1px solid #888;border-radius:10px}</style>")
HEAD = "<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content='width=device-width'><link rel=icon href='/icon.svg'><title>@</title>" + CSS
WORDS = ("The wind came round to the south before breakfast, and by nine the first kites stood over the harbour wall. "
         "Nobody had called anybody. People saw one from the kitchen window, took down their own from the top of the wardrobe and went.")
ICONS = {"kitefestival.test": ("#c2410c", "M24 6l12 16-12 20L12 22z"), "harbour.test": ("#13759f", "M8 30h32l-6 10H14zM23 8v20H10z"),
         "weather.test": ("#2c5cd0", "M24 12a12 12 0 1 0 .1 0z"), "recipes.test": ("#128577", "M10 22h28a14 14 0 0 1-28 0z"),
         "maps.test": ("#8c49ce", "M24 6a13 13 0 0 1 13 13c0 10-13 23-13 23S11 29 11 19A13 13 0 0 1 24 6z")}


def icon(host):
    colour, path = ICONS.get(host, ("#5c6880", "M12 12h24v24H12z"))
    return "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 48 48' width='64' height='64'><path d='%s' fill='%s'/></svg>" % (path, colour)


def page(host, path):
    if host == "kitefestival.test":
        rows = "".join("<div class=r><span style='width:52px;opacity:.7'>%s</span><span>%s</span></div>" % r for r in (
            ("09:00", "Gates open, kite workshop"), ("11:00", "Fighter kites, first round"), ("13:00", "Stunt kite show"),
            ("16:00", "The big parade"), ("18:30", "Night flying with lights")))
        return (HEAD.replace("@", "Kite Festival 2027") + "<meta name=theme-color content='#c2410c' media='(prefers-color-scheme: none)'>" + SKY +
                "<main><div class=k>SATURDAY 6 FEBRUARY · THE BEACH</div><h1>Kite Festival 2027</h1><p>A day of kites over the sea: workshops for "
                "children, night flying with lights and the big parade at four.</p><a class=b href='https://harbour.test/'>Get tickets</a>"
                "<h2>Programme</h2>" + rows + "<h2>How to get there</h2>" + "<p>%s</p>" % WORDS * 6 +
                "<script src='https://securepubads.g.doubleclick.net/tag/js/gpt.js'></script><script src='https://www.google-analytics.com/analytics.js'></script>"
                "<img src='https://pagead2.googlesyndication.com/pagead/x.gif'><script src='https://connect.facebook.net/en_US/fbevents.js'></script></main>")
    if host == "hotel.test":
        return (HEAD.replace("@", "Harbour Hotel Wi-Fi") + "<main><div class=k>HARBOUR HOTEL</div><h1>Welcome aboard</h1><p>Sign in with your room and "
                "your name to use the Wi-Fi.</p><form action='/in'><input name=room placeholder=Room inputmode=numeric><input name=name "
                "placeholder='Last name'><button class=b>Connect</button></form></main>")
    if host == "harbour.test":
        return (HEAD.replace("@", "How a town learnt to fly") + "<meta name=author content='A. Harbourmaster'><nav><a href=/>Home</a> <a href=/>Sport</a></nav>" + SKY +
                "<article><main><h1>How a town learnt to fly</h1><h2>The first morning</h2>" + "<p>%s</p>" % WORDS * 3 + "<h2>What the wind does</h2><blockquote>"
                "You do not hold a kite. You keep it company.</blockquote><ul><li>South wind: the wall is the place.</li><li>West wind: wait an hour.</li></ul>"
                + "<p>%s</p>" % WORDS * 4 + "</main></article>")
    if host == "forms.test" and path.startswith("/photo"):
        return (HEAD.replace("@", "Send in your kite") + SKY + "<main><h1>Send in your kite</h1><p>One photo of it in the air, and one of who made it.</p>"
                "<label class=b style='height:48px'>Add a photo<input type=file accept='image/*' multiple%s style='position:absolute;width:1px;height:1px;opacity:0;padding:0;border:0'></label></main>"
                % (" capture" if "capture" in path else ""))
    if host == "forms.test":
        return (HEAD.replace("@", "Questions") + "<main><h1>Questions</h1><button class=b onclick=\"alert('The parade starts at four.')\">Say it</button>"
                "<button class=b onclick=\"prompt('Name your kite','Swift')\">Name</button><button class=b onclick='navigator.geolocation.getCurrentPosition(()=>{},()=>{})'>"
                "Place</button><button class=b onclick='Notification.requestPermission()'>Tell me</button><label>Which kite<select><option>Delta<option selected>Diamond"
                "<option>Box<option disabled>Rokkaku, sold out</select></label><label>Mail<input type=email></label><p style='height:120px'></p><label>A message<textarea></textarea></label></main>")
    title = {"weather.test": "Weather for the coast", "recipes.test": "Soup after the beach", "maps.test": "The harbour, map"}.get(host, host)
    return HEAD.replace("@", title) + SKY + "<main><h1>%s</h1>%s</main>" % (title, "<p>%s</p>" % WORDS * 5)
