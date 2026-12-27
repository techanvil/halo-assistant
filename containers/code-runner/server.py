"""Runs short Python programs for the voice assistant, in a container with no network.

  POST /run  {"code": "..."}  ->  {"output": "...", "error": "..." or null}

systemd listens on 127.0.0.1 and passes the socket in (fd 3), so the container needs no network.
Each program runs in its own process as an unprivileged user, one at a time. Afterwards every
process of that user is killed and its files are deleted. A last line that is just an expression is
printed, as in a notebook. Memory, CPU and process limits are in code-runner.container.
"""
import json
import os
import resource
import socket
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

SECONDS = 10
MAX_OUTPUT = 4000  # characters returned to the model
MAX_CODE = 100_000
WORK = "/work"
NOBODY = 65534

WRAPPER = """
import ast, sys
with open("/proc/self/oom_score_adj", "w") as f:  # if memory runs out, this goes, not the server
    f.write("1000")
src = sys.stdin.read()
tree = ast.parse(src, "program.py")
last = tree.body.pop() if tree.body and isinstance(tree.body[-1], ast.Expr) else None
g = {"__name__": "__main__"}
exec(compile(tree, "program.py", "exec"), g)
if last is not None:
    value = eval(compile(ast.Expression(last.value), "program.py", "eval"), g)
    if value is not None:
        print(value)
"""

# Kills until nothing of this user is left: one pass can miss a process that is just being forked.
CLEANUP = f"""
import os, shutil, signal, time
def others():
    for p in filter(str.isdigit, os.listdir("/proc")):
        try:
            if os.stat("/proc/" + p).st_uid == os.getuid() and int(p) != os.getpid():
                if open("/proc/" + p + "/stat").read().rpartition(")")[2].split()[0] != "Z": return True
        except OSError: pass
for _ in range(500):
    try: os.kill(-1, signal.SIGKILL)
    except ProcessLookupError: pass
    if not others(): break
    time.sleep(0.005)
for e in os.scandir({WORK!r}):
    if e.is_dir(follow_symlinks=False): shutil.rmtree(e.path, ignore_errors=True)
    else: os.unlink(e.path)
"""

ENV = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": WORK, "TMPDIR": WORK, "LANG": "C.UTF-8",
       "TZ": os.environ.get("TZ", "UTC"), "OPENBLAS_NUM_THREADS": "2", "PYTHONDONTWRITEBYTECODE": "1"}


def limits():
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_CPU, (2 * SECONDS, 2 * SECONDS))
    resource.setrlimit(resource.RLIMIT_NOFILE, (128, 128))
    # Well below the container's 64, so there's always room to start the cleanup.
    resource.setrlimit(resource.RLIMIT_NPROC, (32, 32))


def as_nobody(args, **kw):
    return subprocess.Popen([sys.executable, "-I", *args], cwd=WORK, env=ENV, user=NOBODY, group=NOBODY,
                            extra_groups=[], start_new_session=True, **kw)


def run(code):
    proc = as_nobody(["-c", WRAPPER], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                     stderr=subprocess.PIPE, preexec_fn=limits)
    kept = {"out": b"", "err": b""}

    def read(name, pipe):  # keep reading past the limit, so the program doesn't block
        while chunk := pipe.read1(65536):
            # the start of the output, but the end of a traceback
            kept[name] = (kept[name] + chunk)[:4 * MAX_OUTPUT] if name == "out" else (kept[name] + chunk)[-MAX_OUTPUT:]

    readers = [threading.Thread(target=read, args=a, daemon=True) for a in (("out", proc.stdout), ("err", proc.stderr))]
    for t in readers:
        t.start()
    error = None
    try:
        try:
            proc.stdin.write(code.encode())
            proc.stdin.close()
        except BrokenPipeError:
            pass
        proc.wait(SECONDS)
    except subprocess.TimeoutExpired:
        error = f"Stopped: it ran for longer than {SECONDS} seconds."
    finally:
        as_nobody(["-c", CLEANUP]).wait()
        proc.wait()
        try:  # orphans end up as children of this server (PID 1): clear the dead ones away
            while os.waitpid(-1, os.WNOHANG)[0]:
                pass
        except ChildProcessError:
            pass
    for t in readers:
        t.join(2)
    out = kept["out"].decode(errors="replace")
    if len(out) > MAX_OUTPUT:
        out = out[:MAX_OUTPUT] + "\n[output cut short]"
    if error is None and proc.returncode:
        error = kept["err"].decode(errors="replace").strip()[-1500:]
        if proc.returncode == -9:
            error = "Stopped: it used too much memory or processor time."
    return {"output": out.strip(), "error": error}


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, obj):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        # Requiring JSON stops web pages from posting here from a browser on this machine.
        if self.path != "/run" or self.headers.get_content_type() != "application/json":
            return self.reply(404, {"error": "not found"})
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= MAX_CODE:
                raise ValueError("too long or empty")
            code = json.loads(self.rfile.read(size))["code"]
            if not isinstance(code, str):
                raise ValueError("code must be text")
        except (ValueError, KeyError, TypeError) as e:
            return self.reply(400, {"error": f"bad request: {e}"})
        self.reply(200, run(code))

    def address_string(self):
        return "local"


class Server(HTTPServer):
    def __init__(self, sock):
        super().__init__(sock.getsockname(), Handler, bind_and_activate=False)
        self.socket.close()
        self.socket = sock


if __name__ == "__main__":
    if os.environ.get("LISTEN_FDS") != "1":
        sys.exit("start this through code-runner.socket")
    Handler.timeout = 15
    print("code-runner ready", flush=True)
    Server(socket.socket(fileno=3)).serve_forever()
