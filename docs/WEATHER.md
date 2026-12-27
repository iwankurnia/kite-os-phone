# Weather

`kite-weather`, in the package kite-mobile (`kiteweather/data.py`, `app.py`). Now, 24 hours, eight days, and when it rains, for places somebody chose. **Nothing here has run on the phone.**

## Where it comes from
**Open-Meteo.com**: no key, no account. Their terms (read on 27 December 2026) allow uses that are not commercial, "private or non-profit websites or apps that do not have subscriptions or
advertising", up to 10,000 requests a day for each address; the data are CC BY 4.0, with a link beside them: the last row of the page. KiteOS is free and has neither. **Should it ever be sold, this needs their paid plan**, or
a server of one's own (their software is open). Asked once by hand for this: 2.0 kB for a forecast.

**BMKG**, Indonesia's own, was looked at first. Its open data answer for a village's code, three days, for Indonesia only, and its terms want programs to be arranged with them. For warnings (earthquake, tsunami, storm)
they are the one source to ask, and the page says so.

## What leaves the phone
The place, rounded to a tenth of a degree (11 km) before it is even written down, and the internet address that every request has. Open-Meteo keeps both for 90 days. A place is chosen by name; the phone does not
look where it is. (It could not well: GPS.md.) While one looks for a place its letters go to Open-Meteo's search.

## When it asks
- Weather is opened or comes to the front, and the last answer is 20 minutes old; or it is pulled down.
- Home or the lock is looked at, and the last answer is three hours old, six in Battery saver (`glance.py` starts `kite-weather --fetch`, at most every quarter of an hour).
- Never by a timer, never with the screen dark. **Cost:** one small program for a second or two and 2 kB, some times a day; none in a drawer. Open: 58 MB, 20 ms in ten seconds of rest (laptop, `--apps`).

The line on Home and the lock ("28° · rain at 16:00") is written for a day ahead, hour by hour; after a day without news it goes, because yesterday's forecast is worse than none.

## Tests
`tests/mobile/test_weather.py` (rounding, gaps and nonsense in the answer, rain, the line, when it asks), `tests/mobile/screens/weather-*.screen` with made-up weather (`data/weather.py`). No test asks the real server.

## Only the phone can tell
Over mobile data, over a hotel's sign-in page; whether the line is there as the screen comes on, or a few seconds later.
