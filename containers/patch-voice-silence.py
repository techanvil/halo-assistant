"""Shorten how long Open WebUI's voice mode waits in silence before it treats you as finished.

Runs inside the open-webui container before the server starts (see open-webui.container). The wait
is hard-coded to 2000 ms in the built frontend; VOICE_SILENCE_MS (config/open-webui.env) replaces it.

Browsers cache the frontend's scripts for a year, so index.html is also pointed at a new URL for
them (/_app/silence-<ms>/immutable, a symlink to the same files).

If an Open WebUI upgrade changes the code this looks for, it prints a warning, changes nothing and
the wait stays at 2 s.
"""
import os
import re
import sys
from pathlib import Path

BUILD = Path(sys.argv[1] if len(sys.argv) > 1 else "/app/build")
# Minified: Date.now()-lastSound>2e3&&(confirmed=!0,recorder)
TIMER = re.compile(r"(Date\.now\(\)-[\w$]+>)2e3(&&\([\w$]+=!0,[\w$]+\)\))")


def main():
    ms = int(os.environ.get("VOICE_SILENCE_MS") or 2000)
    if not 300 <= ms <= 5000:
        raise ValueError(f"VOICE_SILENCE_MS={ms} is outside 300-5000")
    if ms == 2000:
        return
    alias = BUILD / f"_app/silence-{ms}"
    if alias.exists():  # same container started again
        print(f"patch-voice-silence: already patched to {ms} ms", flush=True)
        return
    hits = []
    for path in (BUILD / "_app/immutable").rglob("*.js"):
        text = path.read_text(encoding="utf-8")
        if n := len(TIMER.findall(text)):
            hits.append((path, text, n))
    if len(hits) != 1 or hits[0][2] != 1:
        raise ValueError(f"expected the silence timer once, found it in {[(p.name, n) for p, _, n in hits]}")
    path, text, _ = hits[0]
    index = BUILD / "index.html"
    html = index.read_text(encoding="utf-8")
    if "/_app/immutable/" not in html:
        raise ValueError("index.html doesn't load scripts from /_app/immutable/")

    alias.mkdir()
    (alias / "immutable").symlink_to("../immutable")
    path.write_text(TIMER.sub(rf"\g<1>{ms}\g<2>", text), encoding="utf-8")
    index.write_text(html.replace("/_app/immutable/", f"/_app/silence-{ms}/immutable/"), encoding="utf-8")
    print(f"patch-voice-silence: voice mode now waits {ms} ms (in {path.name})", flush=True)


try:
    main()
except Exception as e:  # never stop Open WebUI from starting
    print(f"patch-voice-silence: WARNING: not patched, the wait stays at 2 s: {e}", flush=True)
