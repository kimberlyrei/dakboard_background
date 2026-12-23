# dakboard_background

`make_background.py` builds a full-screen dashboard page for a monitor: rotating photos from a shared Google Photos album, a month calendar, clock, weather, a dad joke, a Plan to Eat meal plan and a stock box. It uses only the Python standard library.

## Quick start

```
python3 make_background.py --serve
```

This writes `background.html`, serves it at <http://127.0.0.1:8765/background.html> and keeps it fresh:

| Data | Refresh |
| --- | --- |
| Clock | every 10 s |
| Stock prices | every minute (server fetches them; Yahoo blocks browsers) |
| Photos, calendar events, meal plan | every 15 min on the server, picked up by the page every 5 min, no reload |
| Weather | every 30 min |
| Dad joke | every 4 h |

Running `python3 make_background.py` without `--serve` only writes `background.html`. Opening that file directly works, but stocks, photos, events and meals then only update when the page is regenerated (the page reloads every 15 min).

## Settings

The album, calendars and meal plan are constants at the top of `make_background.py`. Run `python3 make_background.py --help` for options such as `--stocks "MSFT,AAPL"`, `--interval`, `--split` and `--photos-dir`.

### Calendars

Google's login can't be used from a script, so calendars are read from each calendar's **secret iCal address** (Google Calendar → Settings → the calendar → *Integrate calendar* → *Secret address in iCal format*).

```
cp calendars.example.json calendars.json
```

Edit `calendars.json` with one entry per calendar (`name`, `url`, `color`). It is git-ignored because the URLs are private. US holidays are added automatically (`--no-holidays` hides them).

## Raspberry Pi

```
git clone https://github.com/kimberlyrei/dakboard_background.git
cd dakboard_background
cp calendars.example.json calendars.json   # then edit it
bash deploy/install.sh
sudo reboot
```

`deploy/install.sh` installs a systemd service (`dakboard`) that runs `--serve` at boot and restarts it if it fails, and an autostart entry that opens Chromium in kiosk mode once the server is up. Chromium needs to be installed (`sudo apt install chromium-browser`, or `chromium` on newer Raspberry Pi OS).

Also turn off screen blanking: `sudo raspi-config` → Display Options → Screen Blanking → No.

Updating:

```
cd dakboard_background && git pull && sudo systemctl restart dakboard
```

Logs: `journalctl -u dakboard -f`.
