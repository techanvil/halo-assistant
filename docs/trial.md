# Open WebUI trial

Goal: decide whether Open WebUI is good enough as the voice assistant (search, Spotify, coding in
a sandbox), or whether to build our own voice-first app on the same servers and MCP tools.

## Set up (2026-12-26)

- Open WebUI v0.14.3-slim and Open Terminal 0.19.4 run as rootless podman quadlets. halo-models provides Qwen4, Qwen3-ASR and Kokoro.
- **Networking:** from inside the Open WebUI container, the LLM, speech-to-text, Kokoro and Open Terminal all answer at `169.254.1.3` (pasta `--map-host-loopback`). Without that option, a rootless container can't reach the host's 127.0.0.1 at all, and the sandbox relies on that.
- **Sandbox checks:**
  - Host services: unreachable on every host address, including ones listening on 0.0.0.0 (SSH, Open WebUI, `qwen4`). Podman's default network lets those through at `169.254.1.2` and the Docker bridge addresses, so `open-terminal.container` turns off the first and binds outgoing traffic to the LAN interface (2026-12-27).
  - `pip install --user`: works.
  - Host files: none visible.
  - Capabilities: only `cap_setgid`.
- **Sandbox hardening didn't fit the image:**
  - `NoNewPrivileges` stops its `python3-ot`, which carries the file capability `cap_setgid=ep`, from starting.
  - `--userns=auto` needs a bigger subuid range than the 65,536 here.
  - So inside the container, sudo still gives uid 0, but with no capabilities.
- **TTS:** Open WebUI (slim) passes the TTS server's `Content-Type` through, so Kokoro's WAV is served as-is.
- **Voice mode's end-of-speech wait:** cut from Open WebUI's hard-coded 2 s to 800 ms by patching the frontend at container start (2026-12-27; see the README).

## To judge

- [x] Time from the end of speaking to first audio in voice mode
- [ ] Quick commands ("pause", "next track"): everything goes through the LLM
- [ ] Search answers with Exa: quality, freshness, speed
- [ ] Spotify through an MCP server (not set up yet; needs a Spotify developer app)
- [ ] Open Terminal for throwaway coding tasks
- [ ] Anything missing for a voice-first assistant (wake word, being told when a long task finishes, phone use)

## Findings

### Where it ended up (2026-12-27)

For voice, neither option: Home Assistant and an Echo do that job now (see [echo.md](echo.md)). Open
WebUI stays for typed chat and for coding in the Open Terminal sandbox.

### Voice mode latency

From the server logs of five voice turns, before any changes. Network and playback not included.

| Step | Time |
|---|---|
| Silence wait, hard-coded in the browser | 2.0 s |
| Speech-to-text (NPU) | 0.5-1.2 s |
| Chat request to first Kokoro audio | 0.6-1.4 s |
| Usual total | about 3.2-4.4 s |
| First turn with a cold prompt cache (14,324 tokens, 4.2 s to first token) | about 8 s |

Changes made, not re-measured since:

- Speech-to-text moved from the NPU to the GPU (2026-12-30): about 0.1 s for short requests.
- The silence wait is 800 ms.
- A second model entry, `Voice`: no thinking, no sandbox, and only the time, web search and memory tools (8 built-in tools instead of 22, 4.9k characters of definitions instead of 31.5k).
- Follow-up suggestions off for every model: they used the GPU for 1.4-2.4 s after each reply.

### Smaller findings

- **Web search toggle:** with "Web Search in Chat" set to Always, search is on even though a new chat's toggle shows off. To make the toggle start on, tick Web Search under the model's Default Features, and set the account setting back to Default.
- **Settings live in the database** after the first start, so later changes to `.env` or `config/open-webui.env` don't reach them. `VOICE_SILENCE_MS` is the exception.
