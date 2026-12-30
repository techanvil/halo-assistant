#!/usr/bin/env python3
"""Export the songs in Music Assistant's library and have Qwen4 describe the new ones, for music-search.

Runs nightly (systemd/music-search-update.timer). Safe to stop and restart: every batch is saved.
The first run takes about 25 minutes for 3,500 songs.
"""
import json, os, subprocess, sys, time, urllib.request

DATA = os.path.expanduser("~/.local/share/halo-assistant/music-search")
SONGS, OUT = f"{DATA}/songs.json", f"{DATA}/descriptions.jsonl"
SYSTEM = """You describe songs so they can be found later from a listener's free-form request. For each song write one line: its number, a full stop, then these parts separated by semicolons:
genre and subgenre; decade of the original recording; artist's country or city; vocals (male, female, mixed, or instrumental); energy (low, medium or high); three to five plain mood words a listener would say (such as chilled out, mellow, dreamy, dark, funky, uplifting, romantic, angry); two or three occasions it suits.
Go by the song itself, not only the artist: say instrumental only if it has no singing or rapping. The album year may be a reissue or compilation. Write "unknown" for a part you don't know instead of guessing. Output only the lines."""
# Read inside the container. immutable=1 because Music Assistant keeps the database locked.
EXPORT = """
import sqlite3, json
c = sqlite3.connect("file:/data/library.db?immutable=1", uri=True)
q = '''select t.item_id, t.name, t.version,
 (select group_concat(a.name, ', ') from track_artists x join artists a on a.item_id = x.artist_id where x.track_id = t.item_id),
 (select b.name from album_tracks y join albums b on b.item_id = y.album_id where y.track_id = t.item_id limit 1),
 (select b.year from album_tracks y join albums b on b.item_id = y.album_id where y.track_id = t.item_id limit 1)
 from tracks t where exists (select 1 from provider_mappings p where p.media_type = 'track' and p.item_id = t.item_id and p.in_library = 1)'''
print(json.dumps([dict(zip(("id", "name", "version", "artist", "album", "year"), r)) for r in c.execute(q)]))
"""


def title(s):  # the same as in containers/music-search/server.py
    return f'{s["name"]}{" (" + s["version"] + ")" if s["version"] else ""} - {s["artist"]}'


def save(path, text):
    with open(path + ".new", "w") as f:
        f.write(text)
    os.replace(path + ".new", path)


def describe(batch):
    lines = "\n".join(f'{s["id"]}. {title(s)}' + (f' [{s["album"]}, {s["year"]}]' if s["album"] else "") for s in batch)
    body = {"model": "local-llm", "temperature": 0, "max_tokens": 100 * len(batch), "reasoning_effort": "none",
            "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": lines}]}
    req = urllib.request.Request("http://127.0.0.1:8080/v1/chat/completions", json.dumps(body).encode(), {"Content-Type": "application/json"})
    reply = json.load(urllib.request.urlopen(req, timeout=120))["choices"][0]["message"]["content"]
    found = {}
    for l in reply.splitlines():
        number, _, text = l.strip().partition(". ")
        if number.isdigit() and text.count(";") >= 4:
            found[int(number)] = text.strip()
    return found


os.makedirs(DATA, exist_ok=True)
songs = json.loads(subprocess.run(["podman", "exec", "-i", "music-assistant", "python3", "-"], input=EXPORT, text=True,
                                  capture_output=True, check=True).stdout)
if not songs:
    sys.exit("Music Assistant's library has no songs yet")
songs.sort(key=lambda s: ((s["artist"] or "").lower(), s["album"] or "", s["id"]))
keys = {s["id"]: title(s) for s in songs}
done = {}
if os.path.exists(OUT):
    for l in open(OUT):
        d = json.loads(l)
        if keys.get(d["id"]) == d["key"]:  # still in the library, and still the same song
            done[d["id"]] = l
old = open(SONGS).read() if os.path.exists(SONGS) else ""
if json.dumps(songs) != old:
    save(SONGS, json.dumps(songs))
    save(OUT, "".join(done.values()))
start, before = time.time(), len(done)
for size in (12, 4):  # small batches, so that the voice assistant never waits long; then retry any missed
    todo = [s for s in songs if s["id"] not in done]
    for n in range(0, len(todo), size):
        batch = todo[n:n + size]
        found = describe(batch)
        with open(OUT, "a") as f:
            for s in batch:
                if s["id"] in found:
                    done[s["id"]] = json.dumps({"id": s["id"], "key": keys[s["id"]], "text": found[s["id"]]}) + "\n"
                    f.write(done[s["id"]])
        if n // size % 50 == 0:
            print(f"{len(done)}/{len(songs)}", flush=True)
print(f"{len(songs)} songs, {len(done) - before} newly described, {len(songs) - len(done)} missing, {time.time() - start:.0f} s")
