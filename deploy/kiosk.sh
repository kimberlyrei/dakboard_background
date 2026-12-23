#!/usr/bin/env bash
# Opens the dashboard full screen in Chromium once the local server answers.
PORT="${1:-8765}"
URL="http://127.0.0.1:${PORT}/background.html"

# The first start can take a minute (photo scrape, calendars), so wait for it.
for _ in $(seq 1 120); do
  curl -fs -o /dev/null "$URL" && break
  sleep 2
done

BROWSER="$(command -v chromium-browser || command -v chromium)"
exec "$BROWSER" --kiosk --noerrdialogs --disable-infobars --no-first-run \
  --disable-session-crashed-bubble --check-for-update-interval=31536000 \
  --user-data-dir="${HOME}/.config/dakboard-chromium" "$URL"
