# Voice assistant on the Echo

An Echo Dot 2 running [echo-dot-assist](https://github.com/Gamer92000/echo-dot-assist), with Home
Assistant as the hub and every model on this machine. Set up 2026-12-27.

```
Echo (wake word, microphones, speaker)
  -> Home Assistant -> speech-bridge -> Qwen3-ASR (GPU)     your words as text
                    -> Qwen4 (GPU)                          the reply; may call web_search, run_python,
                                                           play_music or control_music
                    -> speech-bridge -> LFM3-Audio (GPU)    spoken a sentence at a time
                    -> Music Assistant -> Echo, hi-fi...    music
```

Open WebUI isn't involved: its models, tools and voice settings don't apply to the Echo.

## Setup in the browser

`install.sh` starts the containers. The rest is stored in Home Assistant, so do it once by hand:

1. Open `http://<host>:8123` straight away and create the owner account: the first visitor gets it.
2. **Echo:** Settings → Devices & services → add the discovered ESPHome device. Its setup wizard ends in "Installation of apps is not supported"; that's normal in a container, so reload the page.
3. **Qwen4:** Add integration → llama.cpp, `http://127.0.0.1:8080/v1`, no key. It works with Gufo.
4. **Speech:** Add integration → Wyoming Protocol, `127.0.0.1`, port `10300`. It appears as `openai` (speech-to-text) and `openai-streaming` (the voices). If you rename the entity IDs, do it before creating the assistant.
5. **Assistant:** Settings → Voice assistants → Add assistant: Qwen4, the two Wyoming entries, voice `current`, "Prefer handling commands locally" on. Then **set it as preferred**: the Echo uses whichever is preferred.
6. **Tools:** Settings → Voice assistants → Expose → add "Web search", "Run Python", "Play music", "Control music" and, if you use Sonarr and Radarr, "TV shows" and "Films", and for Plex on an Apple TV, "Play TV" and "Control TV", and "Change voice", "Make voice" and "Clone voice". Scripts aren't exposed by default, and Qwen4 can't see them until they are.
7. **Wake word:** on the Echo's device page. Only "Alexa" is built in; the others come from the Echo's own settings page (`http://<echo>:28931`, Models → Download from Amazon). Sign it out of Amazon afterwards and save the models to a file.

### Instructions for Qwen4

Settings → Devices & services → llama.cpp → the model's settings. Changes there need no restart.

```
You are a voice assistant based on Qwen4, running on a computer at home. You are not Alexa, even if that's the wake word.
Your replies are spoken aloud through the small speaker of an Echo Dot 2 modified with echo-dot-assist. If I ask how to use the Echo, search the web for that name.
Use plain British English and give the answer first.
Keep replies to one or two short sentences by default. When I ask for more detail, a story, an explanation or a longer answer, take as long as it needs.
Always write in flowing sentences, never lists, markdown, emoji or web addresses.
Search the web for anything recent, or that you're unsure of, before answering.
Answer only what I asked, then stop. Never end with an offer, a suggestion or a question such as "Would you like...", "Let me know if..." or "If you want, I can...". Only ask a question if you can't answer without knowing more.
```

The last line stops the "if you'd like, I can also..." endings: over 12 prompts, about half the replies
ended that way without it, and one with it. Quoting the phrases to avoid seems to matter.

## How fast it is

| Step | Time |
|---|---|
| Silence before Home Assistant decides you've finished | 0.7 s (Default), 1.25 s (Relaxed), 0.25 s (Aggressive) |
| Speech-to-text | about 0.1 s for short requests, under 0.2 s if the LLM is busy with something else |
| Qwen4's first token, prompt cached | about 0.1 s |
| First sound of the reply | about 0.15 s with LFM3, 0.3-0.4 s with Kokoro |
| Whole reply from Qwen4: simple fact / web search / calculation | 0.4-0.6 s / 2-2.5 s / 1-2.3 s |

- **Cut off mid-sentence?** It's nearly always the 0.7 s of silence. Set "Finished speaking detection" to Relaxed on the Echo's device page. There's also a 15 s limit on a request, with no setting found.
- **Exa:** `lite`, `fast`, `instant` and `auto` all took 0.3-0.9 s and returned same-day pages. `lite` and `instant` cost $4 per 1,000 searches, the others $7.
- **`run_python` is for speed, not accuracy:** Qwen4 got all the test sums right without it, only slower (1.9-8.5 s against 0.9-2.3 s on seven harder ones).

## Changing the voice

With the assistant's voice set to `current`, the Echo follows halo-models:

```
halo voice               # list them; * marks the current one
halo voice lfm3-male     # takes effect from the next reply
halo voice create captain "An old Cornish sea captain with a rolling West Country accent."
```

- `lfm3-female` is the default. If LFM3 isn't running, Kokoro's `bm_daniel` speaks instead.
- **By asking:** `voices.yaml` in `config/home-assistant-packages/` gives Qwen4 three tools; expose "Change voice", "Make voice" and "Clone voice" (but not "Record voice", which Clone voice uses). The reply already comes in the new voice.
  - "Use the storyteller voice", "be the Scottish lady", "what voices have you got?", "go back to normal" (LFM3's female voice). Takes 1-4 s.
  - "Talk like a grumpy Glaswegian taxi driver" makes a new voice, in 12-16 s with nothing said meanwhile. Qwen4 writes the description and a few sentences in dialect for the recording. Delete ones you don't want with `halo voice remove`.
  - "Clone my voice, call it Sam" records you. The Echo asks you to talk for about ten seconds, asks for more if it got under 6 s of speech, then answers in your voice. "Clone my voice again and replace Sam" redoes it. Only voices cloned this way can be replaced by asking.
- **How cloning gets the sound:** Home Assistant doesn't pass audio to scripts, so speech goes to Qwen3-ASR through the voices service, which keeps it only while a recording is wanted. This adds no measurable delay. The recording and its transcript go in `~/.local/share/halo-models/voices`. The Echo's microphones add a steady hiss, only about 25 dB below the voice, which a clone copies, so DeepFilterNet cleans the recording first if it's installed (see halo-models' README). While recording, "Finished speaking detection" is set to Relaxed, so a pause of over 1.25 s ends a clip; the most in one go is 15 s.
- **Old voice coming back:** Home Assistant caches fixed phrases by the voice's name, always `current`. The tools clear that cache; after `halo voice` in a terminal, run the "Clear TTS cache" action yourself if it matters.
- **New voices** in `TTS_VOICES` (`config/speech-bridge.env`) only show up in Home Assistant after reloading the Wyoming integration. `current` doesn't need that.

## Music

Music Assistant plays everything; `play_music.yaml` and `music_dip.yaml` in `config/home-assistant-packages/`
connect it to the voice assistant.

### Setup

1. Open `http://<host>:8095/setup` straight after installing and create the admin account. The page closes after 15 minutes; `systemctl --user restart music-assistant` opens it again.
2. **Music sources:** add RadioBrowser (`play_music` needs it for radio), then Spotify or others.
3. **Home Assistant:** add the Music Assistant integration, which it should discover by itself.
4. **Echo:** it should appear under Players and pair through Home Assistant. If it doesn't, add `<echo>:28928` (with the port) under Player providers → Sendspin → "Manual IP addresses for discovery", and give the Echo a fixed address in the router.
5. **Yamaha MusicCast amplifiers:** add the MusicCast player provider, or the volume readings are wrong (see below). Then, in the player's Output protocols, set MusicCast's Playback method to **Continuous stream** and save: song by song, the amplifier lost the next song and stopped.
6. Expose "Play music" and "Control music" to Assist, and **hide the media players**.

### How it behaves

- **Where it plays:** the Echo, unless a player is named. Names come from Music Assistant. The Echo is found by "echo" in its entity ID, so keep that if you rename it.
- **One place at a time:** starting music first pauses whatever else Music Assistant is playing, but not other sources, such as a film on a TV box. The order matters: Spotify refuses to play in two places.
- **Radio:** the main BBC stations are fixed in the script, so "Radio 4" can't become Radio 4 Extra. Others come from the Radio Browser directory, UK and most played first.
- **Songs, albums, artists, playlists:** the library first, then every music source. That's quicker and avoids Spotify's rate limit.
- **The dip:** the Echo turns down its own music when it hears its wake word, but can't do so for other speakers. Home Assistant lowers those by 20 points until the reply ends. A volume asked for meanwhile becomes the level to go back to.

### Free-form requests

"Play something chilled out", "British ska from around 1980", "something like Portishead": `play_music`'s `request`
goes to the `music-search` container, which picks up to 20 songs from the library.

1. **Beforehand:** `scripts/update_music_search.py` has Qwen4 write one line about each song (genre, decade, origin, vocals, energy, moods, occasions), kept in `~/.local/share/halo-assistant/music-search`. Run it once after installing, when the library has synced: about 22 minutes for 3,500 songs. A timer describes new songs at 4:30 every night.
2. **When asked:** Qwen4 writes what the ideal song's line would say, the 60 closest are found by meaning (bge-small, on the CPU), and Qwen4 picks from those. About 3 s.

What we learned:

- **The whole library in the prompt also works,** and is about as good, but it's 110,000 tokens: 39 s for the first request, then about 1 s while Gufo keeps it cached. Not worth it for occasional use.
- **Searching with the request alone isn't enough:** it matches words in titles. Turning it into an ideal description first fixed that, and a limit of 4 songs per artist stops one from taking over. The limit is lifted when one artist is clearly the answer.
- **Qwen4 judges energy by mood:** it calls dreamy drum and bass "low energy", so calm requests leave out fast genres in code unless they're asked for.
- **Descriptions come from Qwen4's knowledge, not the sound,** so some are wrong, mostly for obscure tracks and remixes. To correct one, edit its line in `descriptions.jsonl`; the service notices.
- **Variety:** songs picked in the last 12 hours rank slightly lower, until the service restarts. The six best matches come first, shuffled.

### Why it's built this way

- **Scripts, not Home Assistant's own media commands:** with no player named, its volume command changes every matching player in the room. With the players exposed, Qwen4 also tried to "turn on" the Echo's built-in player to play the radio, and could see the dipped volume.
- **Hidden players need explaining:** Qwen4 can't see them, so it said there was no "globe" without trying. The tools' main descriptions say that speakers can have any name; saying so in the `where` field alone didn't work.
- **Searching Radio Browser directly:** Music Assistant's radio search isn't sorted by popularity. Genre tags are loose too, so a station with the genre in its name wins.
- **Volume on an AirPlay amplifier:** Music Assistant doesn't set a starting volume, so the amplifier plays at whatever level it was left at, while the level shown was wrong and on another scale. MusicCast support fixed the readings. There's still no limit on the starting volume.
- **Load:** Spotify to the amplifier as a continuous stream takes about 10% of one CPU core and 1 GB of memory.

## Bluetooth to a stock Echo (being tried)

An Echo still running Amazon's software can play Music Assistant's audio as a Bluetooth speaker of this
machine, with no Alexa skill open to the internet. The `bluetooth-bridge` container
([Sendspin Bluetooth Bridge](https://github.com/trudenboy/sendspin-bt-bridge)) makes it a Music Assistant
player. The Bluetooth link played three minutes of radio cleanly through two closed doors, and stayed up for
an hour with nothing playing.

If the Echo says it's connected but `wpctl status` lists no output for it, another WirePlumber has claimed
Bluetooth audio. The login screen runs its own, and by default only the session showing on the monitor
gets Bluetooth. The first two settings below fix that. The third stops an Echo that reconnects by itself, such as
after a power cut, from joining as an audio source, which leaves no output and plays silently. All three
are outside this repo, so a new install needs them again:

1. Stop the login screen starting WirePlumber (it loses its sound; yours isn't affected):

   ```sh
   sudo mkdir -p /etc/systemd/user/wireplumber.service.d
   printf '[Unit]\nConditionUser=!gdm-greeter\n' | sudo tee /etc/systemd/user/wireplumber.service.d/no-login-screen.conf
   ```

   It applies the next time the login screen starts. Until then, stop the copy that's running:
   `sudo pkill -u gdm-greeter wireplumber`.
2. Let your own WirePlumber use Bluetooth when you aren't at the monitor. Put this in
   `~/.config/wireplumber/wireplumber.conf.d/50-bluetooth-any-seat.conf`, then
   `systemctl --user restart wireplumber`:

   ```
   wireplumber.profiles = {
     main = {
       monitor.bluez.seat-monitoring = disabled
     }
   }
   ```
3. Don't receive music over Bluetooth (so a phone can't play through this machine; headsets and their
   microphones aren't blocked). Put this in `51-bluetooth-no-incoming-music.conf` in the same folder, then
   restart WirePlumber again:

   ```
   monitor.bluez.properties = {
     bluez5.roles = [ a2dp_source bap_sink bap_source hsp_hs hsp_ag hfp_hf hfp_ag ]
   }
   ```

Then:

1. **Pair:** say "Alexa, pair", then use `bluetoothctl` to scan, `pair`, `trust` and `connect`.
2. **Bridge:** its page, `http://<host>:8087`, is open to the whole network with no password at first. On a new
   install, set `WEB_HOST=127.0.0.1` in `containers/bluetooth-bridge.container` and use
   `ssh -L 8087:127.0.0.1:8087 <host>` until this is done: set a password **and turn on sign-in** (a separate
   setting: with only a password, the page stays open to anyone), then restart it. To check,
   `curl -i http://<host>:8087/api/v1/config` should answer 401. Turn off the AI assistant and MCP server too,
   which are on by default. Then add the Echo, with a name that doesn't contain "echo"
   (the scripts find the voice Echo by that). It appears in Music Assistant as "Name @ host"; rename it there.
3. **Volume:** the bridge starts a new speaker at 100%, and the Echo's own volume applies on top. Before playing
   anything, turn the Echo down to about 2 with its buttons. Then leave the player near 100% and set the level
   on the Echo.

- **If the Echo drops the link when idle:** set its idle mode to Keep alive. [Other people's Echos](https://github.com/trudenboy/sendspin-bt-bridge/issues/476) dropped after 2-4 minutes; the one tried here didn't.
- **Alexa much louder than the music?** The player's volume is too low: it only affects the music, while the Echo's affects both. 30% is about 31 dB below full. Use the Echo's buttons rather than "Alexa, volume 3" if the voice Echo is in earshot and uses the same wake word, as it may change the player's volume instead.
- **Default sound output:** the bridge makes a silent output this machine's default, so other programs' sound doesn't come out of the Echo.
- **To turn it off:** `systemctl --user mask --now bluetooth-bridge`.

## Adding a tool

A tool is a Home Assistant script. Put a file in `config/home-assistant-packages/` (see
`web_search.yaml`), restart Home Assistant, then expose the script.

- The script's `description` and field descriptions are all Qwen4 sees. Say when to use it and when not to.
- Return a small result with `stop:` and `response_variable`, and return an `error` the model can say out loud when it fails.
- Keep results short: everything returned has to be read before the reply starts.
- Give secrets to Home Assistant through its own env file and `!env_var`, not the whole `.env`.
- Try it in a second Home Assistant first: same image, its own config folder, another port, `conversation:` and `llama_cpp` only. Its `/api/conversation/process` lets you ask questions as text and time them.

## Things that caught us out

- **Home Assistant's listen address:** a new `http:` setting is on trial for 5 minutes, then dropped unless confirmed in the UI. `server_host: 127.0.0.1` in YAML therefore opens to the LAN by itself.
- **systemd socket activation works with `Network=none`:** systemd holds a port on 127.0.0.1 and passes it to the container, which can answer requests without having any network. No relay needed.
- **Killing a fork bomb:** one `kill(-1)` misses processes that are just being created, so repeat until none are left. Cap the program's processes well below the container's `PidsLimit`, or there's no room to start the cleanup.
- **GPU at boot:** without the `render` group, access depends on being logged in at the desktop. Automatic login covers it here (see the README).
- **Bluetooth error in Home Assistant:** it finds the host's adapter but has no D-Bus in the container. Disable that entry; the Echo works as a Bluetooth proxy by itself.

- **Template conditions must give true or false:** `{{ a and b }}` gives b's value, and a name doesn't count as true. Compare instead: `b != ''`.
- **Templates over a whole domain** (`states.assist_satellite`) are checked at most once a second. The first change after a quiet spell is immediate.
- **Home Assistant's Radarr calendar is a day early:** each film starts the day before its release, and its end is the real date. It doesn't say whether that's for cinemas or home, and can miss a film's second date. `films.yaml` allows for the first.
- **Plex for Apple TV can't be remote-controlled:** the 2026 app doesn't offer "Advertise as player", so Home Assistant's Plex player can't start anything on it. A link opens the page (`plex://libraries/<server ID>/unmatched/%2Flibrary%2Fmetadata%2F<number>`; the `plex://play` kind doesn't work properly), then `select` on the remote starts it. Opening a link while Plex is playing can leave a black box over the picture, so `play_tv.yaml` leaves the player first.
- **Plex's search misses badly** ("alien" finds *Alone*), so the script fetches all the titles and matches them itself.
- **Two films with the same title** (a remake) come back from Home Assistant's Radarr action as one, so the assistant only sees one of them.
- **`\b` in a template's regex** needs writing as `\\b`.

## Not tested yet

- The login screen's WirePlumber staying off after a reboot, and a stock Echo reconnecting over Bluetooth.
- Music Assistant starting after a reboot, and a Home Assistant restart in the middle of a dip.
- Qwen4 with two requests at once. It handles one at a time, so a long job elsewhere (OpenCode, Open WebUI) may delay the Echo.
