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
import itertools
import json
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

HOLIDAYS_ID = "en.usa#holiday@group.v.calendar.google.com"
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


def meal_plan(url, days_ahead=30):
    """Fetch a Plan to Eat style iCal feed -> {YYYY-MM-DD: [meal, ...]} for upcoming days."""
    import datetime as dt
    url = re.sub(r"^webcal://", "https://", url)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        text = r.read().decode("utf-8", "replace")
    text = re.sub(r"\r?\n[ \t]", "", text)  # unfold wrapped lines
    today = dt.date.today()
    plan = {}
    for ev in text.split("BEGIN:VEVENT")[1:]:
        start = re.search(r"^DTSTART[^:\n]*:(\d{8})", ev, re.M)
        summ = re.search(r"^SUMMARY[^:\n]*:(.*)$", ev, re.M)
        if not (start and summ):
            continue
        d = dt.datetime.strptime(start.group(1), "%Y%m%d").date()
        if today <= d <= today + dt.timedelta(days=days_ahead):
            name = summ.group(1).strip().replace("\\,", ",").replace("\\;", ";")
            plan.setdefault(d.isoformat(), []).append(name)
    return plan


# The calendar iframe is dark-themed with a CSS invert+hue-rotate filter, which also
# changes event colors. These helpers pick the color to send to Google so that the
# color *displayed* after the filter is the one you asked for.
_HUE180 = [[-0.574, 1.43, 0.144], [0.426, 0.43, 0.144], [0.426, 1.43, -0.856]]


def _filtered(c):
    c = [1 - x / 255 for x in c]
    return [max(0, min(1, sum(_HUE180[i][j] * c[j] for j in range(3)))) * 255 for i in range(3)]


def precompensate(hexcolor):
    t = [int(hexcolor.lstrip("#")[k:k + 2], 16) for k in (0, 2, 4)]
    best = min(itertools.product(range(0, 256, 3), repeat=3),
               key=lambda c: sum((a - b) ** 2 for a, b in zip(_filtered(c), t)))
    return "#%02x%02x%02x" % best


DEFAULT_COLORS = ["#B388FF", "#8CE628", "#4FC3F7", "#FF8AD8", "#FFB74D"]  # purple, lime, blue, ...


def calendar_url(srcs, tz, mode, colors=None):
    """Build one embed URL showing every calendar; srcs may be IDs/emails or full embed URLs.
    colors maps calendar ID -> displayed hex color; unlisted calendars get a default palette color."""
    colors = colors or {}
    ids = []
    for s in srcs:
        if s.startswith("http"):
            ids += urllib.parse.parse_qs(urllib.parse.urlparse(s).query).get("src", [])
        else:
            ids.append(s)
    ids = list(dict.fromkeys(ids))
    # Google matches the color params to the src params by position, so list all srcs, then all colors.
    params = [("src", i) for i in ids]
    params += [("color", precompensate(colors.get(i) or DEFAULT_COLORS[n % len(DEFAULT_COLORS)]))
               for n, i in enumerate(ids)]
    params += [("ctz", tz), ("mode", mode), ("showTitle", 0), ("showNav", 1), ("showPrint", 0),
               ("showTabs", 0), ("showCalendars", 0), ("showTz", 0), ("bgcolor", "#ffffff")]
    return f"https://calendar.google.com/calendar/embed?{urllib.parse.urlencode(params)}"


TEMPLATE = """<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Dashboard</title>
<style>
  :root{--accent:#b7a6ff;--radius:14px;--panel-border:2px solid rgba(255,255,255,.12);
        --shadow:0 6px 24px rgba(0,0,0,.6)}
  html,body{margin:0;height:100%;background:#000;overflow:hidden;font-family:system-ui,sans-serif}
  #wrap{display:flex;gap:24px;padding:24px;box-sizing:border-box;height:100vh;width:100vw;background:#000}
  #left{flex:@@left@@;min-width:0;display:flex;flex-direction:column;gap:24px}
  .panel{border-radius:var(--radius);border:var(--panel-border);box-shadow:var(--shadow);overflow:hidden}
  #photos{position:relative;flex:1;min-height:0;background:#000}
  .slide{position:absolute;inset:0;opacity:0;transition:opacity 1.5s ease-in-out}
  .slide.show{opacity:1}
  .slide img{position:absolute;inset:0;width:100%;height:100%}
  .slide .bg{object-fit:cover;filter:blur(28px) brightness(.8);transform:scale(1.15)}
  .slide .fg{object-fit:contain}
  .slide.show .fg{animation:kb @@interval@@s ease-out forwards}
  @keyframes kb{from{transform:scale(1)}to{transform:scale(1.07)}}
  #shade{position:absolute;left:0;right:0;bottom:0;height:38%;pointer-events:none;
         background:linear-gradient(to top,rgba(0,0,0,.75),transparent)}
  #info{position:absolute;left:2vw;right:2vw;bottom:1.8vh;display:flex;justify-content:space-between;
        align-items:flex-end;color:#fff;text-shadow:0 2px 8px rgba(0,0,0,.8)}
  #time{font-size:8vh;font-weight:300;line-height:1;white-space:nowrap}
  #date{font-size:2.4vh;margin-top:.6vh;opacity:.9}
  #weather{text-align:right;font-size:2.4vh}
  #weather .t{font-size:5vh;font-weight:300;line-height:1}
  #joke{height:12.5vh;box-sizing:border-box;padding:1.2vh 2vw;background:linear-gradient(135deg,#2a1a5e,#4b2e8f 55%,#31407f);color:#eef0ff;
        display:flex;flex-direction:column;justify-content:center;position:relative}
  #joke h2{margin:0 0 .6vh;font-size:1.8vh;letter-spacing:.12em;text-transform:uppercase;color:#9ef0d0}
  #joke p{margin:0;font-size:2.2vh;line-height:1.25;font-style:italic;transition:opacity .8s}
  #joke p.out{opacity:0}
  #joke::after{content:"\\201D";position:absolute;right:1.5vw;top:-1vh;font-size:12vh;color:#c9bbff;opacity:.25;
               font-family:Georgia,serif}
  #right{flex:@@right@@;min-width:0;display:flex;flex-direction:column;gap:24px}
  #calBox{flex:1;min-height:0;background:#fff;border-color:rgba(120,170,255,.6);box-shadow:var(--shadow),0 0 18px rgba(120,170,255,.25)}
  #cal{display:block;width:100%;height:100%;border:0;background:#fff;filter:invert(1) hue-rotate(180deg)}
  #photos{border-color:rgba(170,140,255,.6);box-shadow:var(--shadow),0 0 18px rgba(170,140,255,.25)}
  #tint{position:absolute;inset:0;pointer-events:none;background:linear-gradient(160deg,rgba(80,60,180,.16),rgba(40,120,160,.12))}
  #joke{border-color:rgba(158,240,208,.35)}
  #meals{border-color:rgba(143,227,195,.35)}
  #meals{height:26vh;box-sizing:border-box;padding:1.4vh 1.5vw;background:linear-gradient(160deg,#0f2b5b,#0f4a6b 55%,#13594f);color:#eafaf6;display:flex;flex-direction:column}
  #meals[hidden]{display:none}
  #meals h2{margin:0 0 1vh;font-size:1.8vh;letter-spacing:.12em;text-transform:uppercase;color:#8fe3c3}
  #mealView{flex:1;min-height:0;overflow:hidden;position:relative;
            -webkit-mask-image:linear-gradient(transparent,#000 8%,#000 92%,transparent);
            mask-image:linear-gradient(transparent,#000 8%,#000 92%,transparent)}
  #mealList{will-change:transform}
  .day{padding:.9vh 0;border-bottom:1px solid rgba(180,220,255,.18)}
  .day .dn{font-size:2vh;font-weight:600;color:#9cc3ff}
  .day.today .dn::after{content:" · Today";color:#d4c8ff;font-weight:400}
  .day .m{font-size:2.3vh;line-height:1.3}
  .day .none{font-size:2.1vh;opacity:.45;font-style:italic}
</style></head>
<body><div id="wrap">
  <div id="left">
    <div id="photos" class="panel">
      <div class="slide" id="s0"><img class="bg"><img class="fg"></div>
      <div class="slide" id="s1"><img class="bg"><img class="fg"></div>
      <div id="tint"></div>
      <div id="shade"></div>
      <div id="info">
        <div><div id="time"></div><div id="date"></div></div>
        <div id="weather" hidden><div class="t" id="wTemp"></div><div id="wDesc"></div></div>
      </div>
    </div>
    <div id="joke" class="panel"><h2>Dad Joke of the Moment</h2><p id="jokeText"></p></div>
  </div>
  <div id="right">
    <div id="calBox" class="panel"><iframe id="cal" src="@@cal@@"></iframe></div>
    <div id="meals" class="panel" hidden><h2>Meal Plan · Next 7 Days</h2>
      <div id="mealView"><div id="mealList"></div></div></div>
  </div>
</div>
<script>
const PHOTOS = @@photos@@, SIZE = "@@size@@", INTERVAL = @@interval@@ * 1000;
const WEATHER_LOC = @@weather_loc@@, UNITS = "@@units@@";
const slides = [document.getElementById("s0"), document.getElementById("s1")];
let order = [], idx = 0, cur = 0;
function shuffle(a){for(let i=a.length-1;i>0;i--){const j=Math.random()*(i+1)|0;[a[i],a[j]]=[a[j],a[i]]}return a}
function url(p){return p.startsWith("https://lh3.") ? p + SIZE : p}
function next(){
  if(!PHOTOS.length) return;
  if(idx >= order.length){order = shuffle(PHOTOS.slice()); idx = 0}
  const incoming = slides[1-cur], outgoing = slides[cur];
  const fg = incoming.querySelector(".fg"), bg = incoming.querySelector(".bg");
  fg.onload = () => {
    incoming.classList.remove("show"); void incoming.offsetWidth; // restart zoom animation
    incoming.classList.add("show"); outgoing.classList.remove("show"); cur = 1-cur;
  };
  const src = url(order[idx++]);
  bg.src = src; fg.src = src;
}
next(); setInterval(next, INTERVAL);

const MEALS = @@meals@@;
function ymd(d){return d.getFullYear() + "-" + String(d.getMonth()+1).padStart(2,"0") + "-" + String(d.getDate()).padStart(2,"0")}
function renderMeals(){
  if(!MEALS) return;
  const list = document.getElementById("mealList"); list.innerHTML = "";
  for(let i=0;i<7;i++){
    const d = new Date(); d.setDate(d.getDate()+i);
    const day = document.createElement("div"); day.className = "day" + (i===0 ? " today" : "");
    const n = document.createElement("div"); n.className = "dn";
    n.textContent = d.toLocaleDateString([], {weekday:"long", month:"short", day:"numeric"});
    day.appendChild(n);
    const items = MEALS[ymd(d)] || [];
    if(!items.length){const e = document.createElement("div"); e.className = "none"; e.textContent = "Nothing planned"; day.appendChild(e)}
    items.forEach(t => {const m = document.createElement("div"); m.className = "m"; m.textContent = t; day.appendChild(m)});
    list.appendChild(day);
  }
  document.getElementById("meals").hidden = false;
}
// Slowly scroll the list; pause at the top and bottom.
let mealPos = 0, mealDir = 1, mealPause = 0;
function scrollMeals(){
  const view = document.getElementById("mealView"), list = document.getElementById("mealList");
  const max = Math.max(0, list.scrollHeight - view.clientHeight);
  if(mealPause > 0){mealPause--; return}
  mealPos += mealDir * 0.4;
  if(mealPos >= max){mealPos = max; mealDir = -1; mealPause = 150}
  else if(mealPos <= 0){mealPos = 0; mealDir = 1; mealPause = 150}
  list.style.transform = "translateY(" + (-mealPos) + "px)";
}
renderMeals(); setInterval(scrollMeals, 33);
setInterval(renderMeals, 3600*1000);

function tick(){
  const d = new Date();
  document.getElementById("time").textContent = d.toLocaleTimeString([], {hour:"numeric", minute:"2-digit"});
  document.getElementById("date").textContent = d.toLocaleDateString([], {weekday:"long", month:"long", day:"numeric"});
}
tick(); setInterval(tick, 10000);

const WMO = {0:"Clear",1:"Mostly clear",2:"Partly cloudy",3:"Overcast",45:"Fog",48:"Fog",51:"Drizzle",53:"Drizzle",
  55:"Drizzle",61:"Rain",63:"Rain",65:"Heavy rain",71:"Snow",73:"Snow",75:"Heavy snow",80:"Showers",81:"Showers",
  82:"Heavy showers",95:"Thunderstorm",96:"Thunderstorm",99:"Thunderstorm"};
async function weather(){
  if(!WEATHER_LOC) return;
  try {
    const g = await (await fetch("https://geocoding-api.open-meteo.com/v1/search?count=1&name=" + encodeURIComponent(WEATHER_LOC))).json();
    const {latitude, longitude} = g.results[0];
    const w = await (await fetch("https://api.open-meteo.com/v1/forecast?latitude=" + latitude + "&longitude=" + longitude +
      "&current=temperature_2m,weather_code&daily=temperature_2m_max,temperature_2m_min&timezone=auto&temperature_unit=" + UNITS)).json();
    const u = UNITS === "fahrenheit" ? "°F" : "°C";
    document.getElementById("wTemp").textContent = Math.round(w.current.temperature_2m) + u;
    document.getElementById("wDesc").textContent = (WMO[w.current.weather_code] || "") +
      " · H " + Math.round(w.daily.temperature_2m_max[0]) + "° L " + Math.round(w.daily.temperature_2m_min[0]) + "°";
    document.getElementById("weather").hidden = false;
  } catch(e) {}
}
weather(); setInterval(weather, 30*60*1000);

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
const jokeEl = document.getElementById("jokeText");
async function setJoke(text){
  jokeEl.classList.add("out");
  await new Promise(r => setTimeout(r, 800));
  jokeEl.textContent = text;
  jokeEl.classList.remove("out");
}
async function showJoke(){
  const saved = JSON.parse(localStorage.getItem("joke") || "null");
  const fresh = saved && Date.now() - saved.t < JOKE_MS;
  jokeEl.textContent = fresh ? saved.text : await newJoke();
}
showJoke(); setInterval(async () => setJoke(await newJoke()), JOKE_MS);
// Reload hourly to pick up calendar changes and recover from errors.
setTimeout(() => location.reload(), 3600*1000);
</script></body></html>
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--album-url")
    ap.add_argument("--photos-dir")
    ap.add_argument("--calendar-src", required=True, action="append",
                    help="repeat to show several calendars together")
    ap.add_argument("--calendar-color", action="append", default=[], metavar="ID=#HEX",
                    help="event color for one calendar, e.g. alienmatters@gmail.com=#7CFC00")
    ap.add_argument("--no-holidays", action="store_true", help="hide the US holidays calendar")
    ap.add_argument("--tz", default="America/New_York")
    ap.add_argument("--mode", default="MONTH", choices=["WEEK", "MONTH", "AGENDA"])
    ap.add_argument("--interval", type=int, default=30, help="seconds per photo")
    ap.add_argument("--split", default="50:50", help="left:right width ratio")
    ap.add_argument("--size", default="=w1920-h1080", help="Google image size suffix")
    ap.add_argument("--weather-location", default="Odenton, MD",
                    help='City for the weather readout (only the part before a comma is searched); "" hides it')
    ap.add_argument("--units", default="fahrenheit", choices=["fahrenheit", "celsius"])
    ap.add_argument("--meal-plan-url", help="iCal/webcal feed of your meal plan (Plan to Eat etc.)")
    ap.add_argument("-o", "--output", default="background.html")
    a = ap.parse_args()

    photos = []
    if a.album_url:
        photos += scrape_album(a.album_url)
    if a.photos_dir:
        photos += local_photos(a.photos_dir)
    if not photos:
        sys.exit("No photos found. Check --album-url (must be a shared album) or --photos-dir.")

    cal_srcs, cal_colors = list(a.calendar_src), dict(c.rsplit("=", 1) for c in a.calendar_color)
    if not a.no_holidays:
        cal_srcs.append(HOLIDAYS_ID)

    left, right = a.split.split(":")
    values = {
        "meals": json.dumps(meal_plan(a.meal_plan_url) if a.meal_plan_url else None).replace("</", "<\\/"),
        "weather_loc": json.dumps(a.weather_location and a.weather_location.split(",")[0].strip()), "units": a.units,
        "left": left, "right": right, "size": a.size, "interval": a.interval,
        "cal": html.escape(calendar_url(cal_srcs, a.tz, a.mode, cal_colors), quote=True),
        "photos": json.dumps(photos).replace("</", "<\\/"),
    }
    out = TEMPLATE
    for k, v in values.items():
        out = out.replace(f"@@{k}@@", str(v))
    Path(a.output).write_text(out, encoding="utf-8")
    print(f"Wrote {a.output} with {len(photos)} photos")


if __name__ == "__main__":
    main()
