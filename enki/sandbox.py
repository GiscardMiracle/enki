"""Compile and run a student's C files in a throw-away Docker container (the exam room's Run button).

Same sandbox as Agora's: no network, capped memory, CPU and processes, every capability dropped, an unprivileged
user, and a small /tmp as the only writable place. Nothing from the host is mounted: the files go in as a tar
archive on the container's stdin, and the program itself reads /dev/null. The run is bounded twice: by `timeout`
inside the container, and by a kill of the container from here if it does not end in time.

One container per click. Runs are limited server-wide (ENKI_RUN_PARALLEL at a time, the others wait a little)
and to one at a time per exam session.
"""
import io
import re
import secrets
import subprocess
import tarfile
import threading

from . import config

COMPILE = "gcc -Wall -Wextra"
RUN_SECONDS = 5          # the student's program
VALGRIND_SECONDS = 15    # the same program under valgrind
MAX_OUTPUT = 64 * 1024   # bytes kept from the compiler and from the program
WAIT_SECONDS = 20        # how long a run waits for a free slot

_slots = threading.BoundedSemaphore(max(1, config.RUN_PARALLEL))
_busy: set[int] = set()
_busy_lock = threading.Lock()
ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")


class Busy(Exception):
    """No slot became free in time, or this session already has a run going."""


class Unavailable(Exception):
    """Docker or the image is missing on the server."""


# Inside the container (bash, from the image). $1: marker, $2: 1 for valgrind.
SCRIPT = r"""
m=$1
mkdir -p /tmp/w && cd /tmp/w && tar xf - || { echo "$m setup 1"; exit 0; }
exec </dev/null
mapfile -t src < <(find . -name '*.c' | sort)
if [ ${#src[@]} -eq 0 ]; then echo "$m nosource"; exit 0; fi
echo "$m cmd ${src[*]#./}"
COMPILE -o /tmp/a.out "${src[@]#./}" 2>&1 | head -c MAX
rc=${PIPESTATUS[0]}
echo
echo "$m compile $rc"
[ "$rc" -ne 0 ] && exit 0
if [ "$2" = 1 ]; then
    timeout -s KILL VSECS valgrind -q --leak-check=full --show-leak-kinds=definite /tmp/a.out 2>&1 | head -c MAX
else
    timeout -s KILL SECS /tmp/a.out 2>&1 | head -c MAX
fi
rc=${PIPESTATUS[0]}
echo
echo "$m run $rc"
""".replace("COMPILE", COMPILE).replace("MAX", str(MAX_OUTPUT)) \
   .replace("VSECS", str(VALGRIND_SECONDS)).replace("SECS", str(RUN_SECONDS))


def _archive(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for path, content in files.items():
            data = content.encode()
            info = tarfile.TarInfo(path)
            info.size = len(data)
            info.mode = 0o644
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def _command(name: str, marker: str, valgrind: bool) -> list[str]:
    return [
        "docker", "run", "--rm", "-i", "--name", name,
        "--network", "none",
        "--memory", "256m", "--memory-swap", "256m",
        "--cpus", "1", "--pids-limit", "64",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--user", "65534:65534",
        "--read-only", "--tmpfs", "/tmp:rw,exec,nosuid,size=64m",
        "-e", "HOME=/tmp", "-w", "/tmp",
        config.RUN_IMAGE, "bash", "-c", SCRIPT, "enki-run", marker, "1" if valgrind else "0",
    ]


def _parse(out: str, marker: str) -> dict:
    """Splits the container output at the marker lines into the compiler's part and the program's part."""
    res = {"command": "", "compiled": False, "compile_output": "", "ran": False, "output": "", "exit_code": None,
           "timed_out": False, "truncated": False, "error": ""}
    part = "compile_output"
    chunks: dict[str, list[str]] = {"compile_output": [], "output": []}
    for line in out.splitlines(keepends=True):
        if not line.startswith(marker + " "):
            chunks[part].append(line)
            continue
        word, _, rest = line[len(marker) + 1:].strip().partition(" ")
        if word == "cmd":
            res["command"] = f"{COMPILE} {rest}"
        elif word == "nosource":
            res["error"] = "No .c file to compile."
        elif word == "setup":
            res["error"] = "The files could not be prepared."
        elif word == "compile":
            res["compiled"] = rest == "0"
            part = "output"
        elif word == "run":
            res["ran"] = True
            code = int(rest) if rest.lstrip("-").isdigit() else None
            res["timed_out"] = code == 137
            res["truncated"] = code == 141
            res["exit_code"] = code
    for key, lines in chunks.items():
        text = ANSI_RE.sub("", "".join(lines))
        res[key] = text[:-1] if text.endswith("\n") else text
    return res


def run(session_id: int, files: dict[str, str], valgrind: bool = False) -> dict:
    """Compiles every .c file with gcc -Wall -Wextra and, if that works, runs the program (optionally under valgrind)."""
    if not config.RUN_IMAGE:
        raise Unavailable("No compiler is configured on the server (ENKI_RUN_IMAGE).")
    with _busy_lock:
        if session_id in _busy:
            raise Busy("A run is already going.")
        _busy.add(session_id)
    try:
        if not _slots.acquire(timeout=WAIT_SECONDS):
            raise Busy("The compiler is busy: try again in a few seconds.")
        try:
            marker = "@@ENKI-" + secrets.token_hex(8)
            name = f"enki-run-{session_id}-{secrets.token_hex(4)}"
            limit = 30 + (VALGRIND_SECONDS if valgrind else RUN_SECONDS)
            try:
                p = subprocess.run(_command(name, marker, valgrind), input=_archive(files), capture_output=True,
                                   timeout=limit)
            except FileNotFoundError:
                raise Unavailable("Docker is not installed on the server.")
            except subprocess.TimeoutExpired:
                subprocess.run(["docker", "kill", name], capture_output=True, check=False)
                return {**_parse("", marker), "error": "The run took too long and was stopped."}
            out = p.stdout.decode(errors="replace")
            if p.returncode == 125 or (marker not in out and p.returncode != 0):
                raise Unavailable(p.stderr.decode(errors="replace").strip()[:300] or "Docker could not start the run.")
            return _parse(out, marker)
        finally:
            _slots.release()
    finally:
        with _busy_lock:
            _busy.discard(session_id)
