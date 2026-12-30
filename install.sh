#!/usr/bin/env bash
# Install or update the halo-assistant containers as systemd user services (podman quadlets),
# then start them. Safe to re-run. Chat and speech also need the model servers:
#   halo up assistant
set -euo pipefail
REPO="$(cd "$(dirname "$0")" && pwd)"
QUADLETS="$HOME/.config/containers/systemd"
PRIVATE="$HOME/.config/halo-assistant"
mkdir -p "$QUADLETS" "$PRIVATE"; chmod 700 "$PRIVATE"

# Secrets: create .env with random keys the first time; add EXA_API_KEY yourself.
if [ ! -f "$REPO/.env" ]; then
  ( umask 077
    sed -e "s/^WEBUI_SECRET_KEY=$/WEBUI_SECRET_KEY=$(openssl rand -hex 32)/" \
        -e "s/^OPEN_TERMINAL_API_KEY=$/OPEN_TERMINAL_API_KEY=$(openssl rand -hex 32)/" \
        "$REPO/.env.example" > "$REPO/.env" )
  echo "Created .env with random keys. Add EXA_API_KEY to it for web search, then re-run."
fi
chmod 600 "$REPO/.env"
# The sandbox only gets its own key.
( umask 077; grep '^OPEN_TERMINAL_API_KEY=' "$REPO/.env" > "$PRIVATE/open-terminal.env" )
# Home Assistant only gets the Exa key, for web search, Sonarr's and Radarr's, for recent downloads, and Plex's.
setting() { sed -n "s/^$1=//p" "$REPO/.env" | tail -n 1 | tr -d "\"'\r"; }
( umask 077
  {
    grep '^EXA_API_KEY=' "$REPO/.env" || :
    for app in SONARR:includeSeries=true\&includeEpisode=true RADARR:includeMovie=true; do
      url="$(setting "${app%%:*}_URL")"; key="$(setting "${app%%:*}_API_KEY")"
      if [ -n "$url" ] && [ -n "$key" ]; then
        # Event type 3 is a finished download, moved into the library.
        echo "${app%%:*}_HISTORY_URL=${url%/}/api/v3/history?page=1&pageSize=100&sortKey=date&sortDirection=descending&eventType=3&${app#*:}"
        echo "${app%%:*}_API_KEY=$key"
      fi
    done
    url="$(setting PLEX_URL)"; key="$(setting PLEX_TOKEN)"
    if [ -n "$url" ] && [ -n "$key" ]; then
      # Home Assistant fills in the path.
      echo "PLEX_API=${url%/}{{path}}"
      echo "PLEX_TOKEN=$key"
    fi
  } > "$PRIVATE/home-assistant.env" )

for f in "$REPO"/containers/*.container; do
  sed "s|@REPO@|$REPO|g" "$f" > "$QUADLETS/$(basename "$f")"
done
# Notes for the end, only when this run creates them.
HA_NOTE=""; MA_NOTE=""
podman volume exists home-assistant || HA_NOTE=" (new: create the owner account now, the first visitor gets it)"
podman volume exists music-assistant || MA_NOTE=" (new: create the admin account now, within 15 minutes)"
# Home Assistant: give its volume a first configuration, once.
HA_IMAGE="$(sed -n 's/^Image=//p' "$REPO/containers/home-assistant.container")"
podman run --rm -i --network none -v home-assistant:/config --entrypoint sh "$HA_IMAGE" -c '
  [ -e /config/configuration.yaml ] && exit 0
  cat > /config/configuration.yaml && touch /config/automations.yaml /config/scripts.yaml /config/scenes.yaml
' < "$REPO/config/home-assistant.yaml"

# Start the model servers at boot too. Enabled but not started here, so it can't disturb a different
# LLM you may be running now.
mkdir -p "$HOME/.config/systemd/user"
cp "$REPO/systemd/halo-assistant-models.service" "$HOME/.config/systemd/user/"

# The voice assistant's Python sandbox: systemd holds its port and starts the container when needed.
podman build -q -t localhost/halo-code-runner:latest "$REPO/containers/code-runner"
cp "$REPO/systemd/code-runner.socket" "$HOME/.config/systemd/user/"

# Music search, and the nightly job that describes newly added songs for it.
mkdir -p "$HOME/.local/share/halo-assistant/music-search"
podman build -q -t localhost/halo-music-search:latest "$REPO/containers/music-search"
for f in service timer; do
  sed "s|@REPO@|$REPO|g" "$REPO/systemd/music-search-update.$f" > "$HOME/.config/systemd/user/music-search-update.$f"
done

systemctl --user daemon-reload
systemctl --user enable --quiet halo-assistant-models.service
systemctl --user enable --now --quiet code-runner.socket
systemctl --user try-restart code-runner.service
systemctl --user enable --now --quiet music-search-update.timer
systemctl --user restart open-terminal.service open-webui.service home-assistant.service speech-bridge.service music-search.service
# Music Assistant stays off if you turned it off with "systemctl --user mask".
if [ "$(systemctl --user is-enabled music-assistant.service 2>/dev/null)" != masked ]; then
  systemctl --user restart music-assistant.service
fi
# The same for the Bluetooth bridge: mask it if you have no Bluetooth speaker.
if [ "$(systemctl --user is-enabled bluetooth-bridge.service 2>/dev/null)" != masked ]; then
  systemctl --user restart bluetooth-bridge.service
fi
# The halo-assistant command, and its tab completion if you keep zsh completions there.
mkdir -p "$HOME/.local/bin"
ln -sfn "$REPO/bin/halo-assistant" "$HOME/.local/bin/halo-assistant"
if [ -d "$HOME/.zsh-completion" ]; then
  ln -sfn "$REPO/completions/_halo-assistant" "$HOME/.zsh-completion/_halo-assistant"
fi
echo "Started. Open WebUI: http://localhost:3000 (from a laptop: ssh -L 3000:127.0.0.1:3000 <host>)"
echo "Home Assistant: http://<host>:8123$HA_NOTE"
echo "Music Assistant: http://<host>:8095$MA_NOTE"
echo "Status: halo-assistant status"
