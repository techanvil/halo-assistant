# halo-assistant

A voice assistant on the Strix Halo box, built on the model servers from
[`halo-models`](https://github.com/techanvil/halo-models). There are two ways in:

- **An Echo Dot**, through Home Assistant: spoken questions, web search, calculations, music, and looking up and playing films and TV. Setup, timings and tips are in [docs/echo.md](docs/echo.md).
- **[Open WebUI](https://openwebui.com)** in the browser: typed chat, voice mode, web search and a sandboxed terminal for throwaway coding. What we learned from trying it is in [docs/trial.md](docs/trial.md).

## Pieces

| Container | Port | What |
|---|---|---|
| `open-webui` | 3000 (all interfaces) | Open WebUI v0.14.3 (slim image). Uses Qwen4 (:8080), speech-to-text (:8081) and Kokoro (:8085) from halo-models |
| `open-terminal` | 8000 (127.0.0.1) | Open Terminal 0.19.4: the sandbox the model runs commands in |
| `home-assistant` | 8123 (all interfaces) | Home Assistant 2026.12.3, the hub for an Echo Dot 2 running [echo-dot-assist](https://github.com/Gamer92000/echo-dot-assist). It uses Qwen4 through its llama.cpp integration (`http://127.0.0.1:8080/v1`) and speech through the bridge |
| `speech-bridge` | 10300 (127.0.0.1) | [wyoming_openai](https://github.com/roryeckel/wyoming_openai) 0.11.0: gives Home Assistant the halo-models speech-to-text and Kokoro over the Wyoming protocol. Settings in `config/speech-bridge.env` |
| `music-assistant` | 8095, 8097, 8927 (all interfaces) | [Music Assistant](https://music-assistant.io) 2.11.3: radio, Spotify and other music, played on the Echo and other speakers |
| `music-search` | 8011 (127.0.0.1) | Finds songs in the library that fit a free-form request ("something chilled out"). About 300 MB of memory |
| `bluetooth-bridge` | 8087, 8928 (all interfaces) | [Sendspin Bluetooth Bridge](https://github.com/trudenboy/sendspin-bt-bridge) 3.5.1: makes a Bluetooth speaker, such as a stock Echo, a Music Assistant player. Optional: [setup](docs/echo.md#bluetooth-to-a-stock-echo-being-tried) |
| `code-runner` | 8010 (127.0.0.1) | Runs short Python programs for the Echo. No network, no files, 10 seconds, 512 MB, 2 cores |

All are podman quadlets (systemd user services), with images pinned by digest. `code-runner` and `music-search` are built here by `install.sh`.

- **Open WebUI networking:** it reaches the host's 127.0.0.1 through pasta's host-loopback mapping, which appears as `169.254.1.3` inside the container.
- **What the sandbox can reach:** the internet, so pip and npm installs work, but **not** services on the host, even those on 0.0.0.0. Its traffic is tied to the `enp191s0` interface; change that in `containers/open-terminal.container` if the machine moves to wifi. It can still reach other machines on your LAN.
- **What the sandbox has:** nothing from the host is mounted, only its own volume. Its only key is its own API key. It runs with every capability dropped except CAP_SETGID, which its Python needs to start.

## Setup

```
halo up assistant        # Qwen4, speech-to-text and Kokoro (from halo-models)
./install.sh             # creates .env with random keys, installs and starts the containers
halo-assistant status    # checks that everything answers
ssh -L 3000:127.0.0.1:3000 <this host>   # on your laptop, then open http://localhost:3000
```

Open WebUI also listens on the LAN (`http://<this host>:3000`), but only for text: browsers allow the
microphone only on HTTPS or `localhost`, so use the tunnel for voice. New accounts wait as
"pending" until the admin approves them (check Admin Settings → General → Default User Role).

Then, once, in the browser (the first account created becomes the admin):

1. **Web search:** paste your Exa key under Admin Settings → Web Search. Open WebUI saves its settings in its database on the first start, so a key added to `.env` after that only reaches the Echo's web search, not Open WebUI.
2. **Sandbox:** in Settings → Integrations → Machines, add `http://169.254.1.3:8000`, auth Bearer, with the key from `OPEN_TERMINAL_API_KEY` in `.env`.
3. **Model:** in Workspace → Models → `qwen4-35b-a3b` → Advanced Params:
   - Function Calling: Native.
   - Reasoning effort: `low`. For quicker voice replies, add a second entry with `none` and fewer tools (see docs/trial.md).
   - Turn on Builtin Tools and the machine under Features.
4. **Voice:** the microphone needs a secure page; `http://localhost` through the tunnel counts. Voice mode uses Qwen3-ASR to transcribe and Kokoro `bm_george` to speak.

## Easier addresses

A reverse proxy such as [Caddy](https://caddyserver.com) can give the web pages here HTTPS addresses on your
own domain. It isn't part of this repo. For example, with the proxy on the same host:

| Address | Proxied to | What |
|---|---|---|
| `https://chat.<domain>` | `127.0.0.1:3000` | Open WebUI |
| `https://ha.<domain>` | `127.0.0.1:8123` | Home Assistant |
| `https://music.<domain>` | `127.0.0.1:8095` | Music Assistant |
| `https://sendspin-bridge.<domain>` | `127.0.0.1:8087` | Sendspin Bluetooth Bridge |

- **Voice mode:** browsers allow the microphone on HTTPS, so it works at `https://chat.<domain>` without the SSH tunnel.
- **Home Assistant:** it answers 400 until it trusts the proxy. At `http://<this host>:8123`, go to Settings → System → Network, turn on "Trust X-Forwarded-For" and add `127.0.0.1` to "Trusted proxies". It restarts; confirm the new settings within 5 minutes or it goes back to the old ones.
- **Passwords:** the proxy adds none, so each service still needs its own sign-in. The direct ports listed under [Pieces](#pieces) stay open too.

## Voice mode's silence wait

Open WebUI waits for 2 s of silence before it decides you've finished speaking, and has no setting
for it: the value is hard-coded in its built frontend. `containers/patch-voice-silence.py` changes it
each time the container starts, to `VOICE_SILENCE_MS` in `config/open-webui.env` (currently 800).

- **Changing it:** edit the value (300-5000; 2000 turns the patch off), run `systemctl --user restart open-webui`, then reload the page. Raise it if voice mode cuts you off mid-sentence.
- **After upgrading Open WebUI:** check that the patch still applies with `podman logs open-webui | grep patch-voice-silence`. If the frontend code has changed, it logs a warning, Open WebUI starts unpatched and the wait goes back to 2 s.

## GPU and NPU

Heavy GPU work and NPU work at the same time can hang Strix Halo machines (see halo-models
`docs/notes.md`). This setup doesn't use the NPU: speech-to-text and the LLM run on the
GPU, and Kokoro on the CPU. The cloned voices in halo-models also run on the GPU, so they're safe to use,
but the LLM writes at about half speed while they're being generated.

## Web search on the Echo

`config/home-assistant-packages/web_search.yaml` adds a script that searches with Exa (`EXA_API_KEY` in
`.env`). Qwen4 can only use it once it's exposed: Settings → Voice assistants → Expose → add "Web search".
The assistant's instructions should also tell it to search for anything recent. Searches cost about $4 per
1,000. Web pages are untrusted text, so don't expose locks, alarms or similar to Assist without thinking about it.

## Calculations on the Echo

`config/home-assistant-packages/run_python.yaml` lets Qwen4 write a short Python program and run it in the
`code-runner` container (`containers/code-runner/server.py`). Expose "Run Python" to Assist, as for web search.

The container has no network: systemd listens on 127.0.0.1:8010 (`systemd/code-runner.socket`) and passes it the
connection. Programs run as an unprivileged user, one at a time, and everything they start or write is removed
afterwards. When idle it uses about 16 MB.

On 7 harder sums (2026-12-27), Qwen4 was right with and without it, but took 0.9-2.3 s with it and 1.9-8.5 s without.

## Music on the Echo

`config/home-assistant-packages/play_music.yaml` gives Qwen4 two tools that work through Music Assistant.
Expose both to Assist, "Play music" and "Control music":

- **Play music:** radio stations and genres, songs, albums, artists, playlists and liked songs, on the Echo or on another player by name ("on the hi-fi").
- **Free-form requests (part of Play music):** "something chilled out", "British ska from around 1980". The `music-search` container finds songs in the library that fit, from descriptions Qwen4 writes beforehand. A nightly job does that at 4:30; to have them sooner on a new install, run `scripts/update_music_search.py` once the library has synced (about 22 minutes for 3,500 songs). More in [docs/echo.md](docs/echo.md#free-form-requests).
- **Control music:** stop, carry on, skip, volume, "what's playing?" and moving the music to another player.

`music_dip.yaml` turns down music playing elsewhere while the Echo is listening or answering. Setup and
tips are in [docs/echo.md](docs/echo.md#music).

To save its memory (about 400 MB idle, up to 1 GB playing), turn Music Assistant off with
`systemctl --user stop music-assistant`, or `mask --now` instead of `stop` to keep it off after a reboot.
`install.sh` leaves it off if it's masked. Everything except music still works.

## TV shows on the Echo

`config/home-assistant-packages/tv_shows.yaml` lets Qwen4 look things up in Sonarr: what's on, what's
downloading, what has downloaded recently, what's missing, whether you have a show or season, and disk space. It can't add or download
anything. Add Home Assistant's Sonarr integration, then expose "TV shows" to Assist. Sonarr's own entities
needn't be exposed.

## Films on the Echo

`config/home-assistant-packages/films.yaml` does the same for Radarr: whether you have a film, what's
downloading, what's missing, what's coming out in the next 30 days, and disk space. Add the Radarr
integration, then expose "Films" to Assist.

For "what has downloaded recently?", both tools need the address and API key of Sonarr or Radarr in `.env` (see
`.env.example`): Home Assistant's integrations have no download history. Run `./install.sh` after adding them.

## Plex on the TV from the Echo

`config/home-assistant-packages/play_tv.yaml` lets Qwen4 play films and shows from Plex on an Apple TV ("play Slow
Horses", "the latest...", "season two episode three of..."), and pause it, carry on, open an app, close whatever app is open or turn it off.

1. Add Home Assistant's Apple TV integration.
2. Put `PLEX_URL` and `PLEX_TOKEN` in `.env` (see `.env.example`) and run `./install.sh`.
3. Expose "Play TV" and "Control TV" to Assist, but not "Start on Apple TV", which they use.

The first time, the Apple TV asks "Open in Plex?".

## Looking after it

```
halo-assistant status                  # every service, whether it answers, the nightly song job, and the models
halo-assistant logs music-search -f    # one service's log
halo-assistant restart music-search
```

`install.sh` links the command into `~/.local/bin`. `status` exits with 1 if something is wrong. The models have
their own command, `halo`, from halo-models.

Tab completion for zsh: `install.sh` links `completions/_halo-assistant` into `~/.zsh-completion` if you have that
folder. Add it to `fpath` in `.zshrc` before `compinit` or oh-my-zsh, then run `rm -f ~/.zcompdump*; exec zsh` once.

## Starting at boot

`install.sh` sets the containers and the model servers (`halo up assistant`) to start at boot. User
services only run without a login session if lingering is on (once):

```
sudo loginctl enable-linger $USER
```

The models also need the GPU. Linux gives you access to it while you're logged in at the machine's own
desktop, which automatic login takes care of here. Without automatic login, or to keep access after
logging out of the desktop, join the `render` group (`sudo usermod -aG render $USER`, then reboot).

If something doesn't come up, `halo-assistant status` shows what. For the models, see
`systemctl --user status halo-assistant-models`.

## Stopping

```
systemctl --user stop open-webui open-terminal home-assistant speech-bridge music-assistant music-search bluetooth-bridge code-runner.socket code-runner music-search-update.timer
halo down
```

They start again at the next boot, or with `./install.sh`.
