"""Watches: a fork of a session that works on in the background, and comes back (docs/background-sessions.md).

A watch waits for something so that the conversation it came from does not have to: `/watch tell me when the build
ends` forks the session, sends the fork that message, and runs its turn in a process of its own. It can be brought to
the foreground like any session, and absorbed: its turns go onto the session it was forked from, and it leaves the
lists.

The process holds a lock on the fork's .state/watch.lock for as long as it lives, so whether a watch runs is asked of
the kernel, not of a pid that may be someone else's by now or a flag a crash would leave behind.
"""
from __future__ import annotations

import contextlib
import json
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Iterator

try:
    import fcntl
except ImportError:
    fcntl = None  # type: ignore[assignment]

from freehand import export, session
from freehand.runtime.agent import Agent, SessionBusy, estimate_tokens

WATCHES = "watches"                     # in a session's folder: the ids of the watches forked from it, one a line
# Both sides went on after the fork, so the person says what becomes of it (docs/background-sessions.md).
RULES = {"ours": "this session's turns after the fork, then the watch's",
         "theirs": "the watch's turns, then this session's",
         "discard-a": "the watch's turns only; this session's after the fork are dropped",
         "discard-b": "this session's turns only; the watch's are dropped"}


class WatchError(RuntimeError):
    """What was asked for cannot be done; the message is for the person."""


class NeedsRule(WatchError):
    """Absorbing needs one of *rules*, which only the person can choose."""

    def __init__(self, message: str, rules: list[str]) -> None:
        super().__init__(message)
        self.rules = rules


# ---- records ------------------------------------------------------------------------------------------------------ #
def _read(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def record(d: Path) -> dict[str, Any]:
    """What session.json says of a watch; {} for any other session."""
    data = _read(d / "session.json", {})
    found = data.get("watch") if isinstance(data, dict) else None
    return found if isinstance(found, dict) else {}


def _update(d: Path, **fields: Any) -> None:
    data = _read(d / "session.json", {})
    data["watch"] = {**(data.get("watch") or {}), **fields}
    session._atomic_write_json(d / "session.json", data)


def parent(d: Path) -> Path | None:
    """The session *d* was forked from, while it is still there."""
    data = _read(d / "session.json", {})
    source = (data.get("forked_from") or {}).get("id") if isinstance(data, dict) else None
    found = session.sessions_dir() / str(source) if source else None
    return found if found is not None and (found / "session.json").is_file() else None


def of(d: Path) -> list[Path]:
    """The watches forked from session *d* that are still in the lists, oldest first."""
    try:
        ids = (d / WATCHES).read_text(encoding="utf-8").split()
    except OSError:
        return []
    return [p for p in (session.sessions_dir() / i for i in ids) if (p / "session.json").is_file()]


def every(cwd: Path | None = None) -> list[Path]:
    """Every watch, or those that work in *cwd*, newest first."""
    root = session.sessions_dir()
    found = [d for d in root.iterdir() if record(d)] if root.is_dir() else []
    if cwd is not None:
        found = [d for d in found if _read(d / "session.json", {}).get("cwd") == str(cwd)]
    return sorted(found, key=lambda d: d.name, reverse=True)


def running(d: Path) -> bool:
    if fcntl is None:
        return False
    try:
        fd = os.open(d / ".state" / "watch.lock", os.O_RDONLY)
    except OSError:
        return False
    try:
        fcntl.flock(fd, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except OSError:
        return True
    else:
        return False
    finally:
        os.close(fd)                    # lets go of the lock too


def state(d: Path) -> str:
    """running, done, failed or stopped; dead when its process went without a word (a reboot, a kill -9)."""
    if running(d):
        return "running"
    return str(record(d).get("status") or "dead")


# ---- start and stop ----------------------------------------------------------------------------------------------- #
def start(source: Path, task: str) -> Path:
    """Fork *source* as it stands on disk and run *task* as the fork's next message, in the background. The source may
    be in the middle of a turn: its transcript is saved after every step, so the fork has all but the step under way."""
    if fcntl is None:
        raise WatchError("a watch needs file locks, which this system does not have")
    task = task.strip()
    if not task:
        raise WatchError("say what to watch, e.g. /watch tell me when the build ends")
    items = session._transcript_items(source)
    if not items:
        raise WatchError("nothing to fork yet: send a message first")
    d = session.fork(source, items=items)
    session.set_title(d, session.clip_title("watch: " + task.splitlines()[0]))
    now = time.time()
    _update(d, task=task, started=now)
    messages = _read(d / "messages.json", [])
    session._atomic_write_json(d / "messages.json", messages + [
        {"items": len(items), "commit": None, "text": task[:4000], "time": now}])
    # The lock is taken here and handed to the process: it is held from before anyone can look until that process is
    # gone. The commands the model runs do not inherit it (subprocess closes what it is not told to pass).
    with open(d / ".state" / "watch.lock", "a+") as lock, open(d / "log" / "watch.log", "ab") as log:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        # Not `-m freehand`: in the packaged install only the launcher puts the package on the path. With -c Python
        # looks for modules in the working directory first, which is the project's: its json.py would be run.
        package = str(Path(__file__).resolve().parents[1])
        code = (f"import sys; sys.path[:] = [{package!r}] + [p for p in sys.path if p]; "
                "from freehand import watch; sys.exit(watch.work(sys.argv[1]))")
        process = subprocess.Popen([sys.executable, "-c", code, str(d)], cwd=session.info(d).get("cwd") or None,
                                   stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True,
                                   pass_fds=[lock.fileno()])
    with contextlib.suppress(OSError):
        with open(source / WATCHES, "a", encoding="utf-8") as f:
            f.write(d.name + "\n")
    _reap(process)
    return d


def _reap(process: subprocess.Popen[bytes]) -> None:
    """Collect the process when it ends, so a window that stays open does not gather zombies."""
    import threading
    threading.Thread(target=process.wait, name="freehand-watch-reap", daemon=True).start()


def work(path: str) -> int:
    """The background process of one watch: its turn, and how it ended."""
    from rich.console import Console

    from freehand import ui
    d = Path(path)
    # a shell that starts a command with & has it ignore SIGINT; stop() relies on both
    for number in (signal.SIGINT, signal.SIGTERM):
        signal.signal(number, signal.default_int_handler)
    pid_file = d / ".state" / "watch.pid"
    pid_file.write_text(str(os.getpid()), encoding="utf-8")
    status, summary = "failed", ""
    try:
        rc, summary = ui.run_headless(d, console=Console(stderr=True, highlight=False), message=record(d)["task"])
        status = {0: "done", 130: "stopped"}.get(rc, "failed")
        cut_short = _read(d / ".state" / "meta.json", {}).get("finish_summary")
        if status == "done" and cut_short:      # a limit ended the turn, not the model's reply
            status, summary = "failed", str(cut_short)
    except KeyboardInterrupt:           # stopped before its turn began
        status = "stopped"
    except BaseException as exc:
        summary = f"{exc.__class__.__name__}: {exc}"
        raise
    finally:
        _update(d, status=status, summary=summary[:4000], ended=time.time())
        pid_file.unlink(missing_ok=True)
    return 0 if status == "done" else 1


def stop(d: Path, wait_s: float = 15.0) -> bool:
    """Interrupt a watch as Esc interrupts a turn: its command is killed and its transcript stays valid. False when it
    was not running."""
    end = time.time() + wait_s
    asked = False
    while running(d):
        if not asked:                   # the pid is only believed while the lock says that process lives
            with contextlib.suppress(OSError, ValueError):
                os.kill(int((d / ".state" / "watch.pid").read_text(encoding="utf-8")), signal.SIGINT)
                asked = True
        if time.time() > end:
            raise WatchError(f"{d.name} did not stop within {wait_s:.0f}s; see {d / 'log' / 'watch.log'}")
        time.sleep(0.05)
    return asked


# ---- absorb ------------------------------------------------------------------------------------------------------- #
def _same(a: dict[str, Any], b: dict[str, Any]) -> bool:
    """The same item. A harness note may since have been added to the system message that ended the shared part
    (AnthropicProvider.add_note), which does not make it another conversation."""
    if a == b:
        return True
    x, y = a.get("content"), b.get("content")
    return (a.get("role") == b.get("role") == "system" and isinstance(x, str) and isinstance(y, str)
            and (x.startswith(y) or y.startswith(x)))


def fork_point(ours: list[dict[str, Any]], theirs: list[dict[str, Any]]) -> int:
    """How many items two sessions share from the start."""
    n = 0
    for a, b in zip(ours, theirs):
        if not _same(a, b):
            break
        n += 1
    return n


def _journal(d: Path) -> list[str]:
    try:
        return (d / "log" / "journal.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError:
        return []


def _records(lines: list[str]) -> Iterator[dict[str, Any]]:
    for line in lines:
        with contextlib.suppress(ValueError):
            found = json.loads(line)
            if isinstance(found, dict):
                yield found


def _messages_shown(lines: list[str]) -> int:
    """How many of the person's messages a journal shows: what a rewind record counts in."""
    n = 0
    for e in _records(lines):
        if e.get("kind") == "user" and not e.get("queued") and not e.get("context_only"):
            n += 1
        elif e.get("kind") == "rewind":
            n = min(n, int(e.get("users") or 0))
    return n


def absorb(source: Path, into: Path | None = None, rule: str | None = None) -> Path:
    """Put what *source* did since it was forked onto *into* (by default the session it was forked from), and move
    *source* to the trash. When both went on after the fork, *rule* (one of RULES) says in which order, or which side is
    dropped; without one NeedsRule is raised and nothing is changed. Returns the session that has it all."""
    if rule is not None and rule not in RULES:
        raise WatchError(f"no merge rule {rule!r}: one of {', '.join(RULES)}")
    target = into or parent(source)
    if target is None:
        raise WatchError(f"which session {source.name} was forked from is not known (or it is gone); name one with "
                         "--into")
    if target == source:
        raise WatchError("a session cannot be absorbed into itself")
    if running(source):
        raise WatchError(f"{source.name} is still running; wait for it, or stop it with `freehand bg stop "
                         f"{source.name}`")
    a, b = Agent(target), Agent(source)
    try:
        with a._session_lock(), b._session_lock():
            _absorb(a, b, rule)
    except SessionBusy as exc:
        raise WatchError(f"{exc}; absorb once that turn has ended") from None
    data = _read(source / "session.json", {})
    data["absorbed"] = {"into": target.name, "time": time.time()}
    session._atomic_write_json(source / "session.json", data)
    session.trash(source)
    return target


def _absorb(a: Agent, b: Agent, rule: str | None) -> None:
    for agent in (a, b):
        agent.log_to_stderr = False
        agent.start()
    if a.provider.name != b.provider.name:
        raise WatchError(f"the sessions keep their conversations in different formats ({a.provider.name} and "
                         f"{b.provider.name})")
    shared = fork_point(a.items, b.items)
    if not shared:
        raise WatchError(f"{b.h.name} was not forked from {a.h.name}: their conversations have no beginning in common")
    forked = _read(b.h / "session.json", {}).get("forked_from") or {}
    known = int(forked.get("items") or 0) if forked.get("id") == a.h.name else shared
    ours, theirs = a.items[shared:], b.items[shared:]
    if shared < known:
        # What was one conversation up to the fork now differs before it: turns cannot be put one after the other.
        rules = ["discard-a", "discard-b"]
        if rule not in rules:
            raise NeedsRule("the part both sessions share was edited (or compacted) after the fork, so only one of the "
                            "two conversations can be kept", rules)
    elif ours and theirs and rule is None:
        raise NeedsRule("both sessions went on after the fork", list(RULES))
    if not ours and rule != "discard-b":
        rule = "discard-a"              # the common case: nothing of ours comes after the fork, so nothing is dropped
    elif not theirs and rule is None:
        rule = "discard-b"              # a watch that never got to do anything

    keep = b.log_dir / "outputs"
    moved = a.log_dir / "outputs" / b.h.name
    lines_a, lines_b = _journal(a.h), _journal(b.h)
    same = 0
    for x, y in zip(lines_a, lines_b):
        if x != y:
            break
        same += 1
    new_a, new_b = lines_a[same:], lines_b[same:]
    messages_a, messages_b = _read(a.h / "messages.json", []), _read(b.h / "messages.json", [])
    # the first records are the ones copied at the fork
    known_messages = 0
    for m, n in zip(messages_a, messages_b):
        if m != n:
            break
        known_messages += 1
    base, said_a, said_b = messages_a[:known_messages], messages_a[known_messages:], messages_b[known_messages:]

    def relocated(value: Any) -> Any:
        """Whole command outputs are kept in files, and named by the conversation: they move along with it."""
        old, new = json.dumps(str(keep) + "/")[1:-1], json.dumps(str(moved) + "/")[1:-1]
        return json.loads(json.dumps(value).replace(old, new))

    def shifted(records: list[dict[str, Any]], by: int, commits: bool) -> list[dict[str, Any]]:
        return [{**m, "items": int(m.get("items") or 0) + by, **({} if commits else {"commit": None})} for m in records]

    if rule != "discard-b":
        if keep.is_dir() and any(keep.iterdir()):
            shutil.copytree(keep, moved, dirs_exist_ok=True)
        # pictures are kept in the order the journal has the messages they came with
        seen = sum(int(e.get("images") or 0) for e in _records(lines_a[:same]) if e.get("kind") == "user")
        again = export.stored_images(a.h)[seen:] if rule == "theirs" else []
        for picture in [*export.stored_images(b.h)[seen:], *again]:
            export.store_image(a.h, picture.read_bytes())
    before, tokens = list(a.items), int(a.meta.get("last_context_tokens") or 0)
    now = round(time.time(), 3)
    journal = [json.dumps({"ts": now, "turn": a.meta["turn"], "kind": "absorb", "session": b.h.name, "rule": rule,
                           "shared_items": shared, "items_ours": len(ours), "items_theirs": len(theirs)})]
    rewind = json.dumps({"ts": now, "turn": a.meta["turn"], "kind": "rewind", "users": _messages_shown(lines_a[:same])})
    from_b = [json.dumps({**relocated(e), "absorbed_from": b.h.name}, ensure_ascii=False) for e in _records(new_b)]
    if rule == "discard-a":
        a.items = b.items[:shared] + relocated(theirs)
        journal += ([rewind] if ours else []) + from_b
        messages = base + shifted(said_b, 0, commits=False)
    elif rule == "ours":
        a.append_note(f"[harness] the user absorbed session {b.h.name}, forked from this one {len(ours)} items ago. "
                      "Its turns follow; they were written without knowing of the turns between the fork and here.")
        a.items += relocated(theirs)
        journal += from_b
        messages = messages_a + shifted(said_b, len(a.items) - len(b.items), commits=False)
    elif rule == "theirs":
        a.items = b.items[:shared] + relocated(theirs)
        a.append_note(f"[harness] the user absorbed session {b.h.name}, forked from this one: its turns are above. The "
                      "turns that follow are this session's own, written without knowing of them.")
        by = len(a.items) - shared
        a.items += ours
        # shown again after the watch's, without the model calls: those are already counted once
        journal += [rewind, *from_b, *(x for x in new_a if '"kind": "model_call"' not in x)]
        messages = base + shifted(said_b, 0, commits=False) + shifted(said_a, by, commits=True)
    else:                               # discard-b
        messages = messages_a
    _add_usage(a.meta, list(_records(new_b)))
    if a.items != before:
        a.meta.pop("compaction_usage", None)
        if rule == "discard-a":
            a.meta["last_context_tokens"] = b.meta.get("last_context_tokens") or tokens
        else:
            a.meta["last_context_tokens"] = estimate_tokens(tokens, before, a.items)[0] or tokens
            # Two lines of work put together are a conversation no API has seen: should it refuse them, the runtime
            # goes back to the last transcript it accepted, as it does for an edited one.
            a.edited_pending = True
        a.save_transcript()
        session._atomic_write_json(a.h / "messages.json", messages)
    a.save_meta()
    with open(a.log_dir / "journal.jsonl", "a", encoding="utf-8") as f:
        f.write("\n".join(journal) + "\n")


def _add_usage(meta: dict[str, Any], records: list[dict[str, Any]]) -> None:
    """The watch's calls were paid for whatever becomes of its turns: its session goes, so the target counts them."""
    for e in records:
        if e.get("kind") == "tool_call":
            meta["tool_calls"] = meta.get("tool_calls", 0) + 1
            if e.get("tool") == "bash":
                meta["bash_calls"] = meta.get("bash_calls", 0) + 1
        if e.get("kind") != "model_call":
            continue
        meta["turn"] += 1
        meta["model_calls"] = meta.get("model_calls", 0) + 1
        for key in ("input_tokens", "cached_tokens", "cache_write_tokens", "output_tokens", "reasoning_tokens"):
            meta[key] = meta.get(key, 0) + int(e.get(key) or 0)
        if e.get("cost_usd") is None:
            meta["cost_known"] = False
        else:
            meta["cost_usd"] = round(meta.get("cost_usd", 0) + float(e["cost_usd"]), 6)
        meta["model_latency_s"] = round(meta.get("model_latency_s", 0) + float(e.get("latency_s") or 0), 1)


# ---- listing ------------------------------------------------------------------------------------------------------- #
def row(d: Path) -> dict[str, Any]:
    from freehand import tui
    w = record(d)
    started = float(w.get("started") or 0)
    now = state(d)
    ended = float(w.get("ended") or 0) if now != "running" else time.time()
    return {"id": d.name, "path": d, "state": now, "task": " ".join(str(w.get("task") or "").split()),
            "took": tui.duration(max(ended - started, 0)) if ended else "", "summary": str(w.get("summary") or "")}
