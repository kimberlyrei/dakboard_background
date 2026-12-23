#!/usr/bin/env python3
"""Generate an HTML monitor background: photo slideshow (left) + Google Calendar (right).

Photos always come from the shared album in ALBUM_URL; --photos-dir adds a local folder.
The calendar always shows PRIMARY_CALENDAR and SECOND_CALENDAR (they must be public, or
you must be signed in to Google in the browser that displays the page); --calendar-src
adds more. The meal plan always comes from MEAL_PLAN_URL.

Private calendars without a browser login: copy each calendar's "Secret address in iCal
format" (Google Calendar > Settings > the calendar > Integrate calendar) into
calendars.json (see calendars.example.json, never commit it). When that file exists, the
script draws the month calendar itself from those feeds and the Google embed is not used.

Example:
  python make_background.py --interval 30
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


ALBUM_URL = "https://photos.app.goo.gl/WNwLTzocbMj18QJr9"  # always the photo source
PRIMARY_CALENDAR = "kimberly.chrapko@gmail.com"  # always the first calendar
SECOND_CALENDAR = "alienmatters@gmail.com"  # always the second calendar
MEAL_PLAN_URL = "webcal://app.plantoeat.com/planner/270326809c9bd754/all/plantoeat-ical.ics"
DEFAULT_COLORS = ["#7C3AED", "#8CE628", "#4FC3F7", "#FF8AD8", "#FFB74D"]  # purple, lime, blue, ...


def stock_quotes(symbols):
    """Fetch current prices from Yahoo Finance (no API key). Done here because the
    API blocks direct requests from a browser page."""
    import datetime as dt
    quotes = []
    for sym in symbols:
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?interval=1d&range=1d"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(req, timeout=20) as r:
                meta = json.load(r)["chart"]["result"][0]["meta"]
            price = float(meta["regularMarketPrice"])
            prev = float(meta.get("chartPreviousClose") or meta.get("previousClose") or price)
            quotes.append({"symbol": sym.upper(), "price": price, "change": price - prev,
                           "pct": (price - prev) / prev * 100 if prev else 0})
        except Exception as e:
            print(f"warning: could not fetch {sym}: {e}", file=sys.stderr)
    return {"quotes": quotes, "asof": dt.datetime.now().strftime("%-I:%M %p")}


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


HOLIDAYS_ICS = "https://calendar.google.com/calendar/ical/en.usa%23holiday%40group.v.calendar.google.com/public/basic.ics"
ICAL_COLORS = ["#7C3AED", "#8CE628", "#4FC3F7", "#FF8AD8", "#FFB74D"]


def build_events(config, tz, holidays):
    """Fetch every configured iCal calendar -> {"cals": [{name, color}], "events": [...]} for the page."""
    import datetime as dt
    import ical_events
    today = dt.date.today()
    win_start, win_end = today - dt.timedelta(days=45), today + dt.timedelta(days=75)
    cals = list(config.get("calendars", config) if isinstance(config, dict) else config)
    if holidays:
        cals.append({"name": "US Holidays", "url": HOLIDAYS_ICS, "color": "#4FC3F7"})
    out = {"cals": [], "events": []}
    for i, c in enumerate(cals):
        color = c.get("color") or ICAL_COLORS[i % len(ICAL_COLORS)]
        try:
            evs = ical_events.load_events(c["url"], tz, win_start, win_end)
        except Exception as e:
            print(f"warning: could not load calendar {c.get('name', i)}: {e}", file=sys.stderr)
            continue
        out["cals"].append({"name": c.get("name", f"Calendar {i + 1}"), "color": color})
        for ev in evs:
            ev["c"] = len(out["cals"]) - 1
        out["events"] += evs
    return out


TEMPLATE = """<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>Dashboard</title>
<style>
  :root{--accent:#a99be0;--radius:16px;--panel-border:1px solid rgba(255,255,255,.08);
        --shadow:0 8px 28px rgba(0,0,0,.55)}
  html,body{margin:0;height:100%;background:#000;overflow:hidden;font-family:system-ui,sans-serif}
  #wrap{display:flex;gap:12px;padding:12px;box-sizing:border-box;height:100vh;width:100vw;background:#000}
  #left{flex:@@left@@;min-width:0;display:flex;flex-direction:column;gap:12px}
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
  #forecast{flex:none;box-sizing:border-box;padding:1.2vh 1.2vw;display:flex;gap:.8vw;
            background:linear-gradient(135deg,#14212f,#1a2b3d 55%,#18283a);color:#d9dcec}
  #forecast[hidden]{display:none}
  #forecast .fd{flex:1;min-width:0;text-align:center;background:rgba(255,255,255,.04);border-radius:10px;padding:.8vh .3vw}
  #forecast .fn{font-size:1.7vh;letter-spacing:.1em;text-transform:uppercase;color:#8fc4b0}
  #forecast .fi{font-size:4.2vh;line-height:1.3}
  #forecast .fc{font-size:1.7vh;color:#b9c0d8}
  #forecast .ft{font-size:2.4vh;font-weight:500}
  #forecast .ft span{color:#8d93ab;font-weight:400}
  #forecast .fp{font-size:1.6vh;color:#7fb4e6}
  #joke{height:12.5vh;box-sizing:border-box;padding:1.2vh 2vw;background:linear-gradient(135deg,#1c1830,#272244 55%,#212a44);color:#d9dcec;
        display:flex;flex-direction:column;justify-content:center;position:relative}
  #joke h2{margin:0 0 .6vh;font-size:1.8vh;letter-spacing:.12em;text-transform:uppercase;color:#8fc4b0}
  #joke p{margin:0;font-size:2.2vh;line-height:1.25;font-style:italic;transition:opacity .8s}
  #joke p.out{opacity:0}
  #joke::after{content:"\\201D";position:absolute;right:1.5vw;top:-1vh;font-size:12vh;color:#a99be0;opacity:.14;
               font-family:Georgia,serif}
  #right{flex:@@right@@;min-width:0;display:flex;flex-direction:column;gap:12px}
  #calBox{flex:1;min-height:0;background:#000;border-color:rgba(130,160,220,.22)}
  #cal2{display:none;flex-direction:column;height:100%;box-sizing:border-box;padding:1.4vh 1.2vw;color:#d6dbe8;
        background:linear-gradient(160deg,#0d0f17,#11131d)}
  .chead{font-size:2.8vh;font-weight:600;color:#e4e6f2;margin:0 0 1vh .2vw;letter-spacing:.02em}
  .cdow,.cgrid{display:grid;grid-template-columns:repeat(7,minmax(0,1fr))}
  .cdow div{font-size:1.4vh;color:#8d93ab;text-transform:uppercase;letter-spacing:.12em;text-align:center;padding-bottom:.6vh}
  .cgrid{flex:1;min-height:0;grid-auto-rows:minmax(0,1fr);gap:1px;background:rgba(255,255,255,.07);
         border-radius:10px;overflow:hidden}
  .cc{background:#0c0e15;min-width:0;overflow:hidden;padding:.4vh .3vw;display:flex;flex-direction:column;gap:.3vh}
  .cc.out{background:#090a10}.cc.out .dn2{opacity:.35}
  .dn2{font-size:1.5vh;color:#aab0c6;align-self:flex-start;min-width:2.3vh;text-align:center;line-height:2.3vh;border-radius:50%}
  .cc.today{background:#171230;box-shadow:inset 0 0 0 2px #7C3AED}
  .cc.today .dn2{background:#7C3AED;color:#fff;font-weight:700}
  .cc.today .chip{font-size:1.45vh;line-height:1.8vh;-webkit-line-clamp:3;opacity:1}
  .cc.past:not(.today) .chip{opacity:.55}
  .chip{font-size:1.2vh;line-height:1.5vh;padding:.2vh .3vw;border-radius:4px;overflow:hidden;overflow-wrap:anywhere;display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;flex:none;opacity:.92}
  .more{font-size:1.3vh;color:#8d93ab;padding-left:.3vw;flex:none}
  #cal{display:block;width:calc(100% + 4px);height:calc(100% + 4px);margin:-2px;border:0;background:#fff;filter:invert(1) hue-rotate(180deg)}
  #photos{border-color:rgba(160,150,220,.22)}
  #tint{position:absolute;inset:0;pointer-events:none;background:linear-gradient(160deg,rgba(80,70,160,.10),rgba(40,100,130,.08))}
  #joke,#meals,#stocks{border-color:rgba(255,255,255,.07)}
  #bottom{display:flex;gap:12px;height:26vh}
  #bottom:not(:has(> :not([hidden]))){display:none}
  #meals{flex:2;min-width:0;box-sizing:border-box;padding:1.4vh 1.5vw;background:linear-gradient(160deg,#141d2e,#16293a 55%,#17302f);color:#d6e4e0;display:flex;flex-direction:column}
  #stocks{container-type:inline-size;flex:1.1;min-width:0;box-sizing:border-box;padding:1.4vh 1.2vw;background:linear-gradient(160deg,#1a1c30,#1b2640 60%,#183038);color:#d9dcec;
          display:flex;flex-direction:column;justify-content:center;text-align:center}
  #stocks h2{margin:0 0 1vh;font-size:min(1.8vh,6cqw);letter-spacing:.12em;text-transform:uppercase;color:#9aa8e0}
  .q .sym{font-size:min(2.2vh,8cqw);letter-spacing:.1em;opacity:.75}
  .q .px{font-size:min(5.4vh,17cqw);font-weight:300;line-height:1.1}
  .q .chg{font-size:min(2.2vh,7.5cqw)}
  .q .up{color:#8cc9a8}.q .down{color:#d49a9a}
  #stocks .asof{margin-top:.8vh;font-size:1.5vh;opacity:.4}
  #meals[hidden],#stocks[hidden]{display:none}
  #meals h2{margin:0 0 1vh;font-size:1.8vh;letter-spacing:.12em;text-transform:uppercase;color:#82b8a6}
  #mealView{flex:1;min-height:0;overflow:hidden;position:relative;
            -webkit-mask-image:linear-gradient(transparent,#000 8%,#000 92%,transparent);
            mask-image:linear-gradient(transparent,#000 8%,#000 92%,transparent)}
  #mealList{will-change:transform}
  .day{padding:.9vh 0;border-bottom:1px solid rgba(180,200,230,.1)}
  .day .dn{font-size:2vh;font-weight:600;color:#8fa9d4}
  .day.today .dn::after{content:" · Today";color:#b9b0dd;font-weight:400}
  .day .m{font-size:2.3vh;line-height:1.3}
  .day .none{font-size:2.1vh;opacity:.45;font-style:italic}
</style></head>
<body><div id="wrap">
  <div id="left">
    <div id="photos" class="panel">
      <div class="slide" id="s0"><img class="bg" referrerpolicy="no-referrer"><img class="fg" referrerpolicy="no-referrer"></div>
      <div class="slide" id="s1"><img class="bg" referrerpolicy="no-referrer"><img class="fg" referrerpolicy="no-referrer"></div>
      <div id="tint"></div>
      <div id="shade"></div>
      <div id="info">
        <div><div id="time"></div><div id="date"></div></div>
        <div id="weather" hidden><div class="t" id="wTemp"></div><div id="wDesc"></div></div>
      </div>
    </div>
    <div id="forecast" class="panel" hidden></div>
    <div id="joke" class="panel"><h2>Dad Joke of the Moment</h2><p id="jokeText"></p></div>
  </div>
  <div id="right">
    <div id="calBox" class="panel"><iframe id="cal" src="@@cal@@"></iframe><div id="cal2"></div></div>
    <div id="bottom">
      <div id="meals" class="panel" hidden><h2>Meal Plan · Next 7 Days</h2>
        <div id="mealView"><div id="mealList"></div></div></div>
      <div id="stocks" class="panel" hidden><h2>Markets</h2><div id="quotes"></div><div class="asof" id="asof"></div></div>
    </div>
  </div>
</div>
<script>
let PHOTOS = @@photos@@; const SIZE = "@@size@@", INTERVAL = @@interval@@ * 1000;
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
  fg.onerror = () => setTimeout(next, 5000); // skip photos Google refuses (e.g. rate limiting)
  const src = url(order[idx++]);
  bg.src = src; fg.src = src;
}
next(); setInterval(next, INTERVAL);

const STOCKS = @@stocks@@;
function renderStocks(){
  if(!STOCKS || !STOCKS.quotes.length) return;
  const box = document.getElementById("quotes"); box.innerHTML = "";
  STOCKS.quotes.forEach(q => {
    const d = document.createElement("div"); d.className = "q";
    const up = q.change >= 0, sign = up ? "▲ +" : "▼ ";
    d.innerHTML = '<div class="sym"></div><div class="px"></div><div class="chg ' + (up ? "up" : "down") + '"></div>';
    d.querySelector(".sym").textContent = q.symbol;
    d.querySelector(".px").textContent = "$" + q.price.toFixed(2);
    d.querySelector(".chg").textContent = sign + q.change.toFixed(2) + " (" + q.pct.toFixed(2) + "%)";
    box.appendChild(d);
  });
  document.getElementById("asof").textContent = "as of " + STOCKS.asof;
  document.getElementById("stocks").hidden = false;
}
renderStocks();
// When served by `make_background.py --serve`, refresh prices every minute.
if(location.protocol.startsWith("http")) setInterval(async () => {
  try{const r = await fetch("/stocks.json", {cache:"no-store"}); if(r.ok){const d = await r.json(); if(d && d.quotes.length){STOCKS.quotes = d.quotes; STOCKS.asof = d.asof; renderStocks()}}}catch(e){}
}, 60*1000);
let MEALS = @@meals@@;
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
// Slowly scroll the list from the bottom up to the top; pause at each end.
let mealPos = 1e9, mealDir = -1, mealPause = 0;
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
  56:"Freezing drizzle",57:"Freezing drizzle",66:"Freezing rain",67:"Freezing rain",77:"Snow grains",85:"Snow showers",86:"Snow showers",
  82:"Heavy showers",95:"Thunderstorm",96:"Thunderstorm",99:"Thunderstorm"};
const ICON = {0:"☀️",1:"🌤️",2:"⛅",3:"☁️",45:"🌫️",48:"🌫️",51:"🌦️",53:"🌦️",55:"🌧️",61:"🌧️",63:"🌧️",65:"🌧️",
  56:"🌧️",57:"🌧️",66:"🌧️",67:"🌧️",77:"🌨️",85:"🌨️",86:"🌨️",
  71:"🌨️",73:"🌨️",75:"❄️",80:"🌦️",81:"🌧️",82:"⛈️",95:"⛈️",96:"⛈️",99:"⛈️"};
function renderForecast(d){
  const box = document.getElementById("forecast"); box.innerHTML = "";
  for(let i=1;i<=3 && i<d.time.length;i++){
    const day = new Date(d.time[i] + "T12:00:00"), el = document.createElement("div"); el.className = "fd";
    const set = (cls, txt) => {const e = document.createElement("div"); e.className = cls; e.textContent = txt; el.appendChild(e); return e};
    set("fn", day.toLocaleDateString([], {weekday:"long"}));
    set("fi", ICON[d.weather_code[i]] || "");
    set("fc", WMO[d.weather_code[i]] || "");
    const t = set("ft", Math.round(d.temperature_2m_max[i]) + "° "); const lo = document.createElement("span");
    lo.textContent = Math.round(d.temperature_2m_min[i]) + "°"; t.appendChild(lo);
    set("fp", "💧 " + (d.precipitation_probability_max[i] ?? 0) + "%");
    box.appendChild(el);
  }
  box.hidden = false;
}
async function weather(){
  if(!WEATHER_LOC) return;
  try {
    const g = await (await fetch("https://geocoding-api.open-meteo.com/v1/search?count=1&name=" + encodeURIComponent(WEATHER_LOC))).json();
    const {latitude, longitude} = g.results[0];
    const w = await (await fetch("https://api.open-meteo.com/v1/forecast?latitude=" + latitude + "&longitude=" + longitude +
      "&current=temperature_2m,weather_code&daily=temperature_2m_max,temperature_2m_min,weather_code,precipitation_probability_max&forecast_days=4&timezone=auto&temperature_unit=" + UNITS)).json();
    const u = UNITS === "fahrenheit" ? "°F" : "°C";
    document.getElementById("wTemp").textContent = Math.round(w.current.temperature_2m) + u;
    document.getElementById("wDesc").textContent = (WMO[w.current.weather_code] || "") +
      " · H " + Math.round(w.daily.temperature_2m_max[0]) + "° L " + Math.round(w.daily.temperature_2m_min[0]) + "°";
    document.getElementById("weather").hidden = false;
    renderForecast(w.daily);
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
let CAL = @@events@@;
function renderCal(){
  if(!CAL) return;
  const frame = document.getElementById("cal"); if(frame) frame.remove();
  const box = document.getElementById("cal2"); box.style.display = "flex"; box.innerHTML = "";
  const now = new Date(), y = now.getFullYear(), m = now.getMonth();
  const head = document.createElement("div"); head.className = "chead";
  head.textContent = now.toLocaleDateString([], {month:"long", year:"numeric"}); box.appendChild(head);
  const dow = document.createElement("div"); dow.className = "cdow";
  ["Sun","Mon","Tue","Wed","Thu","Fri","Sat"].forEach(d => {const e = document.createElement("div"); e.textContent = d; dow.appendChild(e)});
  box.appendChild(dow);
  const grid = document.createElement("div"); grid.className = "cgrid"; box.appendChild(grid);
  const first = new Date(y, m, 1), start = new Date(y, m, 1 - first.getDay());
  const weeks = Math.ceil((first.getDay() + new Date(y, m+1, 0).getDate()) / 7);
  const cells = {};
  for(let i=0;i<weeks*7;i++){
    const d = new Date(start); d.setDate(start.getDate()+i);
    const c = document.createElement("div"); c.className = "cc" + (d.getMonth()!==m ? " out" : "") + (ymd(d)===ymd(now) ? " today" : "") + (ymd(d)<ymd(now) ? " past" : "");
    const n = document.createElement("div"); n.className = "dn2"; n.textContent = d.getDate(); c.appendChild(n);
    grid.appendChild(c); cells[ymd(d)] = c;
  }
  const textOn = h => {const v = parseInt(h.slice(1),16); return (0.299*(v>>16) + 0.587*((v>>8)&255) + 0.114*(v&255)) > 150 ? "#10131c" : "#fff"};
  const byDay = {};
  CAL.events.forEach(ev => {
    const d = new Date(ev.s + "T00:00:00"), end = new Date(ev.e + "T00:00:00");
    for(let first = true; d <= end; d.setDate(d.getDate()+1), first = false){
      const k = ymd(d); if(cells[k]) (byDay[k] = byDay[k] || []).push({ev, first});
    }
  });
  Object.keys(cells).forEach(k => {
    const items = (byDay[k] || []).sort((a,b) => a.ev.m - b.ev.m || a.ev.n.localeCompare(b.ev.n));
    const cell = cells[k], chips = items.map(({ev, first}) => {
      const col = CAL.cals[ev.c].color, e = document.createElement("div");
      e.className = "chip"; e.style.background = col; e.style.color = textOn(col);
      e.textContent = (first && ev.t ? ev.t + " " : "") + ev.n; return e;
    });
    chips.forEach(c => cell.appendChild(c));
    cell._chips = chips;
  });
  // Show as many chips as fit in each cell, with a "+N more" line for the rest.
  const fit = () => Object.values(cells).forEach(cell => {
    const chips = cell._chips; if(!chips.length) return;
    cell.querySelectorAll(".more").forEach(e => e.remove());
    chips.forEach(c => cell.appendChild(c));
    const more = document.createElement("div"); more.className = "more";
    let keep = chips.length;
    while(cell.scrollHeight > cell.clientHeight + 1 && keep > 1){
      chips[--keep].remove();
      more.textContent = "+" + (chips.length - keep) + " more"; cell.appendChild(more);
    }
  });
  window.removeEventListener("resize", renderCal.fit); renderCal.fit = fit;
  requestAnimationFrame(fit); window.addEventListener("load", fit); window.addEventListener("resize", fit);
}
renderCal();
// Served by `make_background.py --serve`: pull fresh photos, events and meals without reloading.
// Opened as a plain file: reload instead, since there is no server to ask.
if(location.protocol.startsWith("http")){
  setInterval(async () => {
    try{
      const r = await fetch("/data.json", {cache:"no-store"}); if(!r.ok) return;
      const d = await r.json();
      if(d.photos && d.photos.length) PHOTOS = d.photos;
      if(d.meals) MEALS = d.meals;
      if(d.events) CAL = d.events;
      renderCal(); renderMeals();
    }catch(e){}
  }, 5*60*1000);
  setTimeout(() => location.reload(), 24*3600*1000);
} else setTimeout(() => location.reload(), 15*60*1000);
// Roll the calendar and meal plan over at midnight.
let shownDay = ymd(new Date());
setInterval(() => {if(ymd(new Date()) !== shownDay){shownDay = ymd(new Date()); renderCal(); renderMeals()}}, 30*1000);
</script></body></html>
"""


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--photos-dir")
    ap.add_argument("--calendar-src", action="append", default=[],
                    help=f"extra calendar shown with {PRIMARY_CALENDAR} and {SECOND_CALENDAR}; repeat for several")
    ap.add_argument("--calendar-color", action="append", default=[], metavar="ID=#HEX",
                    help="event color for one calendar, e.g. alienmatters@gmail.com=#7CFC00")
    ap.add_argument("--stocks", default="MSFT", help='comma-separated tickers, e.g. "MSFT,AAPL"; "" hides the box')
    ap.add_argument("--calendars-file", default=str(Path(__file__).with_name("calendars.json")),
                    help="JSON list of calendars with secret iCal URLs (see calendars.example.json); "
                         "when present, a self-drawn calendar replaces the Google embed")
    ap.add_argument("--no-holidays", action="store_true", help="hide the US holidays calendar")
    ap.add_argument("--tz", default="America/New_York")
    ap.add_argument("--mode", default="MONTH", choices=["WEEK", "MONTH", "AGENDA"])
    ap.add_argument("--interval", type=int, default=30, help="seconds per photo")
    ap.add_argument("--split", default="50:50", help="left:right width ratio")
    ap.add_argument("--size", default="=w1920-h1080", help="Google image size suffix")
    ap.add_argument("--weather-location", default="Odenton, MD",
                    help='City for the weather readout (only the part before a comma is searched); "" hides it')
    ap.add_argument("--units", default="fahrenheit", choices=["fahrenheit", "celsius"])
    ap.add_argument("-o", "--output", default="background.html")
    ap.add_argument("--serve", type=int, nargs="?", const=8765, metavar="PORT",
                    help="serve the page at http://localhost:PORT (default 8765), refresh photos, calendar and meal plan every 15 min "
                         "and stock prices every minute, without reloading the page")
    a = ap.parse_args()
    data = collect(a)
    generate(a, data)
    if a.serve:
        serve(a, data)


def collect(a):
    """Everything that changes slowly: photos, calendar events, meal plan."""
    photos = scrape_album(ALBUM_URL)
    if a.photos_dir:
        photos += local_photos(a.photos_dir)
    if not photos:
        sys.exit(f"No photos found. Check that {ALBUM_URL} is still a shared album, or add --photos-dir.")
    events = None
    cfg = Path(a.calendars_file)
    if cfg.exists():
        events = build_events(json.loads(cfg.read_text()), a.tz, not a.no_holidays)
    return {"photos": photos, "events": events, "meals": meal_plan(MEAL_PLAN_URL)}


def generate(a, data=None):
    data = data or collect(a)
    photos = data["photos"]

    cal_srcs, cal_colors = [PRIMARY_CALENDAR, SECOND_CALENDAR] + list(a.calendar_src), dict(c.rsplit("=", 1) for c in a.calendar_color)
    if not a.no_holidays:
        cal_srcs.append(HOLIDAYS_ID)

    left, right = a.split.split(":")
    values = {
        "meals": json.dumps(data["meals"]).replace("</", "<\\/"),
        "stocks": json.dumps(stock_quotes([t.strip() for t in a.stocks.split(",") if t.strip()]) if a.stocks.strip() else None),
        "weather_loc": json.dumps(a.weather_location and a.weather_location.split(",")[0].strip()), "units": a.units,
        "left": left, "right": right, "size": a.size, "interval": a.interval,
        "events": json.dumps(data["events"]).replace("</", "<\\/"),
        "cal": html.escape(calendar_url(cal_srcs, a.tz, a.mode, cal_colors), quote=True),
        "photos": json.dumps(photos).replace("</", "<\\/"),
    }
    out = TEMPLATE
    for k, v in values.items():
        out = out.replace(f"@@{k}@@", str(v))
    Path(a.output).write_text(out, encoding="utf-8")
    print(f"Wrote {a.output} with {len(photos)} photos")


def serve(a, data):
    """Tiny web server: static files from the output folder, /stocks.json (Yahoo blocks browser
    requests) and /data.json (photos, calendar events, meal plan) so the page can refresh without reloading."""
    import functools
    import http.server
    import threading
    import time
    tickers = [t.strip() for t in a.stocks.split(",") if t.strip()]
    cache = {"t": 0, "data": None}
    state = {"data": data}

    class Handler(http.server.SimpleHTTPRequestHandler):
        def do_GET(self):
            route = self.path.split("?")[0]
            if route in ("/stocks.json", "/data.json"):
                if route == "/data.json":
                    payload = state["data"]
                else:
                    if time.time() - cache["t"] > 30:
                        cache.update(t=time.time(), data=stock_quotes(tickers) if tickers else None)
                    payload = cache["data"]
                body = json.dumps(payload).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                super().do_GET()

        def log_message(self, *args):
            pass

    def regenerate():
        while True:
            time.sleep(15 * 60)
            try:
                state["data"] = collect(a)
                generate(a, state["data"])
            except BaseException as e:
                print(f"warning: regenerate failed: {e}", file=sys.stderr)

    threading.Thread(target=regenerate, daemon=True).start()
    folder = str(Path(a.output).resolve().parent)
    handler = functools.partial(Handler, directory=folder)
    print(f"Serving http://127.0.0.1:{a.serve}/{Path(a.output).name}  (Ctrl+C to stop)")
    http.server.ThreadingHTTPServer(("127.0.0.1", a.serve), handler).serve_forever()


if __name__ == "__main__":
    main()
