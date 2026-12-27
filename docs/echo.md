# Voice assistant on the Echo

An Echo Dot 2 running [echo-dot-assist](https://github.com/Gamer92000/echo-dot-assist), with Home
Assistant as the hub and every model on this machine. Set up 2026-12-27.

```
Echo (wake word, microphones, speaker)
  -> Home Assistant -> speech-bridge -> Qwen3-ASR (NPU)     your words as text
                    -> Qwen4 (GPU)                          the reply; may call web_search or run_python
                    -> speech-bridge -> Kokoro (CPU)        spoken a sentence at a time
```

Open WebUI isn't involved: its models, tools and voice settings don't apply to the Echo.

## Setup in the browser

`install.sh` starts the containers. The rest is stored in Home Assistant, so do it once by hand:

1. Open `http://<host>:8123` straight away and create the owner account: the first visitor gets it.
2. **Echo:** Settings → Devices & services → add the discovered ESPHome device. Its setup wizard ends in "Installation of apps is not supported"; that's normal in a container, so reload the page.
3. **Qwen4:** Add integration → llama.cpp, `http://127.0.0.1:8080/v1`, no key. It works with Gufo.
4. **Speech:** Add integration → Wyoming Protocol, `127.0.0.1`, port `10300`. It appears as `openai` (speech-to-text) and `openai-streaming` (Kokoro). If you rename the entity IDs, do it before creating the assistant.
5. **Assistant:** Settings → Voice assistants → Add assistant: Qwen4, the two Wyoming entries, voice `bm_daniel`, "Prefer handling commands locally" on. Then **set it as preferred**: the Echo uses whichever is preferred.
6. **Tools:** Settings → Voice assistants → Expose → add "Web search" and "Run Python". Scripts aren't exposed by default, and Qwen4 can't see them until they are.
7. **Wake word:** on the Echo's device page. Only "Alexa" is built in; the others come from the Echo's own settings page (`http://<echo>:28931`, Models → Download from Amazon). Sign it out of Amazon afterwards and save the models to a file.

### Instructions for Qwen4

Settings → Devices & services → llama.cpp → the model's settings. Changes there need no restart.

```
You are a voice assistant. Your replies are spoken aloud through a small speaker.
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
| Speech-to-text | 0.4-0.8 s for short requests |
| Qwen4's first token, prompt cached | about 0.1 s |
| Kokoro's first audio | 0.2-0.3 s |
| Whole reply from Qwen4: simple fact / web search / calculation | 0.4-0.6 s / 2-2.5 s / 1-2.3 s |

- **Cut off mid-sentence?** It's nearly always the 0.7 s of silence. Set "Finished speaking detection" to Relaxed on the Echo's device page. There's also a 15 s limit on a request, with no setting found.
- **Exa:** `lite`, `fast`, `instant` and `auto` all took 0.3-0.9 s and returned same-day pages. `lite` and `instant` cost $4 per 1,000 searches, the others $7.
- **`run_python` is for speed, not accuracy:** Qwen4 got all the test sums right without it, only slower (1.9-8.5 s against 0.9-2.3 s on seven harder ones).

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
- **GPU and NPU at boot:** without the `render` group, access depends on being logged in at the desktop. Automatic login covers it here (see the README).
- **Bluetooth error in Home Assistant:** it finds the host's adapter but has no D-Bus in the container. Disable that entry; the Echo works as a Bluetooth proxy by itself.

## Not tested yet

- Starting up after a reboot
- Qwen4 with two requests at once. It handles one at a time, so a long job elsewhere (OpenCode, Open WebUI) may delay the Echo.
