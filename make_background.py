#!/usr/bin/env python3
"""Generate an HTML monitor background: photo slideshow (left) + Google Calendar (right).

Photo sources (use either or both):
  --album-url  A *shared* Google Photos album link (https://photos.app.goo.gl/... or
               https://photos.google.com/share/...). Image URLs are scraped from the page.
  --photos-dir A local folder of images (e.g. a synced Google Photos / Drive folder).

Calendar:
  --calendar-src  Calendar ID (usually your email) or the full embed URL from
                  Google Calendar > Settings > "Integrate calendar" > Embed code.
                  The calendar must be public, or you must be signed in to Google
                  in the browser that displays the page.

Example:
  python make_background.py --album-url https://photos.app.goo.gl/XXXX \
      --calendar-src you@gmail.com --tz America/New_York --interval 30
"""
import argparse
import html
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

IMG_EXT = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp"}


def scrape_album(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        page = r.read().decode("utf-8", "replace")
    found = re.findall(r"https://lh3\.googleusercontent\.com/pw/[\w\-]+", page)
    return list(dict.fromkeys(found))  # unique, ordered


def local_photos(folder):
    return [p.resolve().as_uri() for p in sorted(Path(folder).expanduser().iterdir())
            if p.suffix.lower() in IMG_EXT]


def calendar_url(src, tz, mode):
    if src.startswith("http"):
        return src
    q = urllib.parse.urlencode({
        "src": src, "ctz": tz, "mode": mode, "showTitle": 0, "showNav": 1,
        "showPrint": 0, "showTabs": 0, "showCalendars": 0, "showTz": 0,
        "bgcolor": "#ffffff",
    })
    return f"https://calendar.google.com/calendar/embed?{q}"


TEMPLATE = """<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Dashboard</title>
<style>
  html,body{margin:0;height:100%;background:#000;overflow:hidden}
  #wrap{display:flex;gap:24px;padding:24px;box-sizing:border-box;height:100vh;width:100vw;background:#000}
  #left{flex:@@left@@;min-width:0;display:flex;flex-direction:column;gap:24px}
  #photos{position:relative;flex:1;min-height:0;background:#000;overflow:hidden;border-radius:12px}
  #photos img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;
              opacity:0;transition:opacity 1.5s ease-in-out}
  #photos img.show{opacity:1}
  #joke{height:12.5vh;box-sizing:border-box;padding:1.2vh 2vw;border-radius:12px;background:#1b1b1b;color:#fff;
        font-family:system-ui,sans-serif;display:flex;flex-direction:column;justify-content:center;overflow:hidden}
  #joke h2{margin:0 0 .6vh;font-size:1.8vh;letter-spacing:.12em;text-transform:uppercase;color:#f5c542}
  #joke p{margin:0;font-size:2.2vh;line-height:1.25}
  #cal{flex:@@right@@;min-width:0;border:0;border-radius:12px;background:#fff}
</style></head>
<body><div id="wrap">
  <div id="left">
    <div id="photos"><img id="a"><img id="b"></div>
    <div id="joke"><h2>Dad Joke of the Moment</h2><p id="jokeText"></p></div>
  </div>
  <iframe id="cal" src="@@cal@@"></iframe>
</div>
<script>
const PHOTOS = @@photos@@, SIZE = "@@size@@", INTERVAL = @@interval@@ * 1000;
const els = [document.getElementById("a"), document.getElementById("b")];
let order = [], idx = 0, cur = 0;
function shuffle(a){for(let i=a.length-1;i>0;i--){const j=Math.random()*(i+1)|0;[a[i],a[j]]=[a[j],a[i]]}return a}
function url(p){return p.startsWith("https://lh3.") ? p + SIZE : p}
function next(){
  if(!PHOTOS.length) return;
  if(idx >= order.length){order = shuffle(PHOTOS.slice()); idx = 0}
  const incoming = els[1-cur], outgoing = els[cur];
  incoming.onload = () => {incoming.classList.add("show"); outgoing.classList.remove("show"); cur = 1-cur};
  incoming.src = url(order[idx++]);
}
next(); setInterval(next, INTERVAL);

const JOKE_MS = 4*3600*1000;
const FALLBACK = [
  "I'm reading a book about anti-gravity. It's impossible to put down.",
  "Why don't eggs tell jokes? They'd crack each other up.",
  "I only know 25 letters of the alphabet. I don't know y.",
  "What do you call a fake noodle? An impasta.",
  "Why did the scarecrow win an award? He was outstanding in his field.",
  "I used to hate facial hair, but then it grew on me.",
  "Did you hear about the restaurant on the moon? Great food, no atmosphere.",
  "Why can't you trust stairs? They're always up to something."
];
async function newJoke(){
  let text;
  try {
    const r = await fetch("https://icanhazdadjoke.com/", {headers:{Accept:"application/json"}});
    text = (await r.json()).joke;
  } catch(e) {
    text = FALLBACK[Math.random()*FALLBACK.length|0];
  }
  localStorage.setItem("joke", JSON.stringify({text, t: Date.now()}));
  return text;
}
async function showJoke(){
  const saved = JSON.parse(localStorage.getItem("joke") || "null");
  const fresh = saved && Date.now() - saved.t < JOKE_MS;
  document.getElementById("jokeText").textContent = fresh ? saved.text : await newJoke();
}
showJoke(); setInterval(async () => {
  document.getElementById("jokeText").textContent = await newJoke();
}, JOKE_MS);
// Reload hourly to pick up calendar changes and recover from errors.
setTimeout(() => location.reload(), 3600*1000);
</script></body></html>
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--album-url")
    ap.add_argument("--photos-dir")
    ap.add_argument("--calendar-src", required=True)
    ap.add_argument("--tz", default="America/New_York")
    ap.add_argument("--mode", default="MONTH", choices=["WEEK", "MONTH", "AGENDA"])
    ap.add_argument("--interval", type=int, default=30, help="seconds per photo")
    ap.add_argument("--split", default="50:50", help="left:right width ratio")
    ap.add_argument("--size", default="=w1920-h1080", help="Google image size suffix")
    ap.add_argument("-o", "--output", default="background.html")
    a = ap.parse_args()

    photos = []
    if a.album_url:
        photos += scrape_album(a.album_url)
    if a.photos_dir:
        photos += local_photos(a.photos_dir)
    if not photos:
        sys.exit("No photos found. Check --album-url (must be a shared album) or --photos-dir.")

    left, right = a.split.split(":")
    values = {
        "left": left, "right": right, "size": a.size, "interval": a.interval,
        "cal": html.escape(calendar_url(a.calendar_src, a.tz, a.mode), quote=True),
        "photos": json.dumps(photos).replace("</", "<\\/"),
    }
    out = TEMPLATE
    for k, v in values.items():
        out = out.replace(f"@@{k}@@", str(v))
    Path(a.output).write_text(out, encoding="utf-8")
    print(f"Wrote {a.output} with {len(photos)} photos")


if __name__ == "__main__":
    main()
