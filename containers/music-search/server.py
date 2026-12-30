"""Pick songs from the music library that fit a free-form request, such as "something chilled out".

GET / -> {"songs": how many are loaded}
POST /search {"request": "..."} -> {"songs": [{"uri", "name", "artist"}, ...]}

Qwen4 turns the request into a description like the stored ones, the closest descriptions are found by
meaning on the CPU, and Qwen4 picks from those. Nothing stays in Qwen4's context between requests.
The songs and descriptions come from scripts/update_music_search.py, and are reloaded when they change.
"""
import json, os, random, re, signal, threading, time, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# As the container's first process it would otherwise ignore a polite stop, and take 10 seconds.
signal.signal(signal.SIGTERM, lambda *_: os._exit(0))

import numpy as np
from fastembed import TextEmbedding

DATA, LLM = "/data", "http://127.0.0.1:8080/v1/chat/completions"
CANDIDATES, PER_ARTIST, RECENT_HOURS = 60, 4, 12
# Genres with fast, busy drums. Qwen4 describes the dreamier ones as "low energy".
FAST = re.compile(r"drum\s*(and|&|n|'n'?)\s*bass|d\s*(n|&|and)\s*b\b|jungle|rave|hardcore|breakbeat|techstep", re.I)

DESCRIBE = """A listener asks for music. Write what the ideal song's catalogue entry would say, as one line with these parts separated by semicolons: genre and subgenre; decade; country or city; vocals (male, female, mixed, or instrumental); energy (low, medium or high); three to five plain mood words; two or three occasions. Leave out any part the request says nothing about, except that you should infer moods and energy. Output only the line."""
PICK = """You pick songs from the candidates to fit a listener's request. Each line has a number, the song, its album year and a description, which may contain mistakes: trust your own knowledge of the song and artist over it. Judge by how the music would feel to someone in the room: drum and bass, jungle, breakbeat, rave, hardcore and techno have fast, busy drums even when a description calls them dreamy, mellow or low energy, so leave them out when the request is for something calm, chilled or relaxing, unless it asks for that genre. Reply with only the numbers of the songs that really fit, best first, separated by commas, 20 at most. A short list is better than poor fits. Prefer a variety of artists. If none fit, reply none."""

model = TextEmbedding("BAAI/bge-small-en-v1.5", cache_dir="/model", threads=8)
lock = threading.Lock()
recent = {}  # song id -> when it was last picked
lib = {"stamp": None}


def ask(system, user, max_tokens):
    body = {"model": "local-llm", "temperature": 0, "max_tokens": max_tokens, "reasoning_effort": "none",
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    req = urllib.request.Request(LLM, json.dumps(body).encode(), {"Content-Type": "application/json"})
    return json.load(urllib.request.urlopen(req, timeout=20))["choices"][0]["message"]["content"].strip()


def title(s):
    return f'{s["name"]}{" (" + s["version"] + ")" if s["version"] else ""} - {s["artist"]}'


def load():
    """(Re)load the library if it changed. Only new or changed texts are embedded."""
    paths = [f"{DATA}/songs.json", f"{DATA}/descriptions.jsonl"]
    stamp = [os.stat(p).st_mtime for p in paths]
    if stamp == lib["stamp"]:
        return
    songs = {s["id"]: s for s in json.load(open(paths[0]))}
    texts = {}
    for l in open(paths[1]):
        d = json.loads(l)
        if d["id"] in songs and d["key"] == title(songs[d["id"]]):
            texts[d["id"]] = d["text"]
    old = lib.get("vectors", {})
    want = {t for i in texts for t in (texts[i], title(songs[i]) + ". " + texts[i])}
    new = [t for t in want if t not in old]
    vectors = {t: old[t] for t in want if t in old}
    vectors.update(zip(new, model.embed(new, batch_size=64)))
    ids = list(texts)
    lib.update(songs=songs, texts=texts, vectors=vectors, ids=ids,
               by_text=np.array([vectors[texts[i]] for i in ids]),
               by_title=np.array([vectors[title(songs[i]) + ". " + texts[i]] for i in ids]), stamp=stamp)
    print(f"loaded {len(ids)} songs, {len(new)} new texts", flush=True)


def artist(i):
    return (lib["songs"][i]["artist"] or "").split(",")[0]


def search(request):
    load()
    t0 = time.time()
    ideal = ask(DESCRIBE, request, 80)
    t1 = time.time()
    vq = next(iter(model.query_embed([request])))
    vi = next(iter(model.embed([ideal])))
    direct = lib["by_title"] @ vq
    score = 0.35 * direct + 0.65 * (lib["by_text"] @ vi)
    # Songs picked lately rank a little lower, so asking again gives something different.
    for i, when in list(recent.items()):
        if time.time() - when > RECENT_HOURS * 3600:
            del recent[i]
    score -= np.array([0.02 if i in recent else 0 for i in lib["ids"]])
    ranked = [lib["ids"][j] for j in np.argsort(-score)]
    # Something calm shouldn't bring up drum and bass, unless it was asked for.
    calm = re.search(r";\s*low\b", ideal, re.I) and not FAST.search(request + " " + ideal)
    if calm:
        ranked = [i for i in ranked if not FAST.search(lib["texts"][i].split(";")[0])]
    # A few songs per artist, unless one artist is clearly the answer ("British ska").
    top = [artist(i) for i in ranked[:20]]
    limit = 20 if max(top.count(a) for a in top) >= 12 else PER_ARTIST
    count, chosen = {}, []
    for i in ranked:
        a = artist(i)
        if count.get(a, 0) < limit:
            count[a] = count.get(a, 0) + 1
            chosen.append(i)
        if len(chosen) == CANDIDATES:
            break
    # And the closest to the request's own words, for a named song or artist.
    allowed = set(ranked)
    chosen += [i for i in (lib["ids"][j] for j in np.argsort(-direct)[:10]) if i in allowed and i not in chosen]
    songs = lib["songs"]
    lines = "\n".join(f'{i}. {title(songs[i])} [{songs[i]["year"]}] => {lib["texts"][i]}' for i in chosen)
    reply = ask(PICK, f"Candidates:\n{lines}\n\nRequest: {request}", 160)
    picks = [i for i in dict.fromkeys(int(x) for x in re.findall(r"\d+", reply)) if i in chosen][:20]
    # The same recording often appears on several albums.
    seen, unique = set(), []
    for i in picks:
        k = (re.sub(r"\W", "", songs[i]["name"].lower()), artist(i))
        if k not in seen:
            seen.add(k)
            unique.append(i)
    # Mix the order, but start with the best matches: the first songs are the ones that get heard.
    best, rest = unique[:6], unique[6:]
    if len(unique) > 3:
        random.shuffle(best)
        random.shuffle(rest)
    unique = best + rest
    recent.update({i: time.time() for i in unique})
    print(f"{t1 - t0:.1f}+{time.time() - t1:.1f} s, limit {limit}, {'calm, ' if calm else ''}{len(unique)} songs", flush=True)
    return {"songs": [{"uri": f"library://track/{i}", "name": songs[i]["name"], "artist": songs[i]["artist"]} for i in unique]}


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        try:
            request = str(json.loads(self.rfile.read(min(int(self.headers["Content-Length"]), 10000)))["request"])[:300]
            with lock:
                code, out = 200, search(request)
        except Exception as e:
            print("error:", repr(e), flush=True)
            code, out = 500, {"error": type(e).__name__}
        self.reply(code, out)

    def do_GET(self):
        self.reply(200, {"songs": len(lib.get("ids", []))})

    def reply(self, code, out):
        body = json.dumps(out).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


try:
    load()
except FileNotFoundError:
    print("no songs yet: run scripts/update_music_search.py", flush=True)
ThreadingHTTPServer(("127.0.0.1", 8011), Handler).serve_forever()
