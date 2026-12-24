"""Run storage under history/<timestamp>.json. All writes are atomic (temp file, then rename)."""
import datetime
import json
import os
import re
import sys
import tempfile

_NAME = re.compile(r"^(\d{8}T\d{6}Z)(?:-(\d+))?\.json$")
REQUIRED_KEYS = ("metrics", "samples", "timestamp")


def now_stamp():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def check_writable(directory):
    """Create the directory if needed and prove a file can be written there. Raises OSError."""
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".write-test-", dir=directory)
    os.close(fd)
    os.remove(tmp)


def _write_temp(directory, text):
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", suffix=".part", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
    except BaseException:
        os.remove(tmp)
        raise
    return tmp


def atomic_write_text(path, text):
    """Write a file so readers see the old content or the new, never a half-written file."""
    tmp = _write_temp(os.path.dirname(os.path.abspath(path)), text)
    try:
        os.replace(tmp, path)
    except BaseException:
        os.remove(tmp)
        raise


def _dump(run):
    return json.dumps(run, indent=2, ensure_ascii=False)


def save_run(history_dir, run, stamp=None):
    os.makedirs(history_dir, exist_ok=True)
    stamp = stamp or now_stamp()
    tmp = _write_temp(history_dir, _dump(run))
    try:
        n = 0
        while True:
            name = stamp + (".json" if n == 0 else "-%d.json" % n)
            path = os.path.join(history_dir, name)
            try:
                os.link(tmp, path)  # fails if the name is taken: never overwrites a run
                return path
            except FileExistsError:
                n += 1
            except (OSError, NotImplementedError, AttributeError):
                if os.path.exists(path):
                    n += 1
                    continue
                os.replace(tmp, path)  # file system without hard links
                tmp = None
                return path
    finally:
        if tmp and os.path.exists(tmp):
            os.remove(tmp)


def save_fallback(run, directory=None):
    """Dump a run to the current directory when history cannot be written. Returns the path."""
    directory = directory or os.getcwd()
    path = os.path.join(directory, "ai-brand-tracker-run-%s.json" % now_stamp())
    n = 0
    while os.path.exists(path):
        n += 1
        path = os.path.join(directory, "ai-brand-tracker-run-%s-%d.json" % (now_stamp(), n))
    atomic_write_text(path, _dump(run))
    return path


def _key(name):
    m = _NAME.match(name)
    return (m.group(1), int(m.group(2) or 0)) if m else None


def _valid(run):
    return (isinstance(run, dict) and all(k in run for k in REQUIRED_KEYS)
            and isinstance(run["metrics"], dict) and isinstance(run["samples"], list)
            and isinstance(run["timestamp"], str))


def load_runs(history_dir):
    """All valid runs, oldest first. Unreadable or malformed files are skipped with a warning."""
    if not os.path.isdir(history_dir):
        return []
    entries = sorted((k, n) for n in os.listdir(history_dir) for k in [_key(n)] if k)
    runs = []
    for _, name in entries:
        try:
            with open(os.path.join(history_dir, name), "r", encoding="utf-8") as fh:
                run = json.load(fh)
        except (OSError, ValueError) as exc:
            print("warning: skipping %s: unreadable (%s)" % (name, exc), file=sys.stderr)
            continue
        if not _valid(run):
            print("warning: skipping %s: not a run record (needs metrics, samples, timestamp)" % name,
                  file=sys.stderr)
            continue
        run["_file"] = name
        runs.append(run)
    return runs
