# Background sessions: fork, detach, and swap foreground

**Status:** Partly implemented · **Scope:** `session.py`, `control.py`, `cli.py`, the web UI's session list

## What is implemented: watches

`/watch TASK` (`freehand watch TASK`) is the first use of the three operations below: a **fork** that runs TASK
detached, can be brought to the **foreground**, and is **absorbed** back. The code is `watch.py`.

| Here | In the terminal and the shell |
|---|---|
| fork and detach | `/watch TASK`; also in the middle of a turn, from the transcript as last saved |
| list, stop | `/bg`, `/bg stop ID` |
| foreground | `/fg ID`; a watch that still runs is drawn from its journal as it goes |
| absorb, with the four rules | `/absorb [ID] [RULE]`, `freehand absorb ID [--into ID] [--merge RULE]` |
| absorb by itself | the terminal that has the session open, once the watch is done and nothing goes on here |

Where it differs from the proposal:

- Each watch has a process of its own instead of running in the Freehand that started it, so it outlives the window.
  That process holds `.state/watch.lock`; whether a watch runs is read from the lock, not from `meta.json`.
- There is no **needs you** state. Nothing in the terminal lets the model ask in the middle of a turn, so a watch with
  a question ends its turn with it and is *done*. The states are running, done, failed, stopped, and dead (its process
  went without recording an end).
- The fork point is the common prefix, as proposed. `session.json` also records how long the prefix was, which is what
  tells an edit of the shared part from a short one.
- Absorbing by itself uses the rule `ours`, the one that drops nothing and keeps the order in which this session saw
  things. A watch that is failed, stopped or dead, or that only a `discard` rule could absorb, is left to the person.
- When both sides are kept, one harness note marks the seam in the transcript. The source's snapshots are not listed.

Not built: detaching a turn that already runs, a sandbox per session, and the web interface.

Freehand can already fork a session (`session.fork`, `/fork`, `--resume ID --fork`). What it cannot do is
*keep one running while you look at another*, and *move the foreground between them*. This is that.

## The problem today

A session is a directory, and a turn holds `.state/session.lock`. Two Freehands on one session are refused:
`control.Session.locked_elsewhere()` is true, and the second window says the model is working on this session
in another Freehand. So the only way to run two threads of work is two directories, and the only way to
watch the second is to close the first. Detaching is not a state a session can be in; it is an absence of a
window.

## The three operations

**Fork** — a new session in the same folder, holding this conversation up to a point. Already exists.
The fork and the original work on the same files, which is what makes a branch a real experiment rather
than a copy.

**Detach** — the session keeps running with no window attached. A detached session is not a special kind of
process: it is a session whose foreground is elsewhere. The turn runs in the Freehand that started it (the
desktop's server, or `freehand daemon`), and the terminal that typed the prompt is free.

**Swap** — bring a background session to the foreground, and send the one that was in the foreground back.
Swapping does not move the session: the directory, the transcript and the running turn stay where they are.
Only which one the window shows changes.

## What has to be true

1. **A session is either foreground or background, and one window has at most one foreground.** The state
   lives in the session's own `.state/meta.json` (`foreground: <window id> | null`), not in a global
   registry, so two Freehands disagreeing is visible rather than silent.
2. **A background session keeps its lock.** Detaching does not release `.state/session.lock`; the turn that
   is running keeps it. A swap that would need the lock waits, exactly as a second window waits today.
3. **Foreground is a view, not an owner.** Any window may show any session. Writing to one that another
   window shows is allowed and is the point: you steer a background agent from the window you are in.
4. **The journal is the source of truth, not the window.** A window that swaps in renders from
   `log/journal.jsonl` and replays what it missed (`control.Session.replay_after`), which is how it already
   follows a session it did not start.

## The commands

    freehand fork [--rew N] [--detach]     # a new session from here; --detach leaves it running unseen
    freehand detach                        # this session goes to the background, the terminal is free
    freehand bg                            # list: id, title, state (running / needs you / done), age
    freehand fg ID                         # bring ID to the foreground; the current one goes back
    freehand fg --next | --prev            # cycle, the way a terminal cycles windows

In the terminal these are `/fork`, `/bg`, `/detach`, `/fg`. In the web UI and the desktop, the session list
gains the same three states the challenge's agent views use: **running**, **needs you**, **done** — and a row
that can be clicked to become the foreground.

## Why "needs you" is the state that matters

A background session is only useful if it can tell you when it is stuck. Freehand already records the
question in the journal (`control.Session.asked()`), so the list can show *waiting for an answer* without
a new mechanism: a session whose last journal entry is an unanswered `ask` is in **needs you**, and
`freehand fg` on it opens the question.

## What is not in this

- **Running a session in another process.** A detached session runs in the Freehand that started it. Running
  one in a *different* Freehand means two processes on one directory, which the lock already refuses; that
  is a daemon-per-session design and a much larger change.
- **Merging two sessions.** A fork that diverges stays diverged. Freehand has no merge, and inventing one
  for transcripts is a different problem.
- **Scheduling.** Nothing here decides what runs when. `freehand bg` is a list, not a queue.

## Prior art, and what is borrowed

- **Claude Code's agent view** (`claude agents`, `/background`): one screen of background sessions with
  running / needs input / done, and "attach to the row" to enter the conversation. Borrowed: the three states
  and the idea that attaching is a view change, not a process move.
- **omp's session tree** (`/rewind`, `/tree`, `/fork`, `/fork pane`): a session is a tree, and a fork can
  open in another pane. Borrowed: fork-with-a-rewind, and the fork appearing somewhere else immediately.
- **freehand's own journal**: `log/journal.jsonl` with `replay_after`, which already lets a window follow a
  session it did not start. Borrowed: nothing new — this is the mechanism the rest rests on.

## The smallest first step

`freehand bg` and `freehand fg ID`, reading `.state/meta.json` and the journal, with no new storage. A
session is in the background when no window claims it and its turn is running or it has an unanswered
question. That gives the swap without touching the lock, the daemon, or the UI, and it is testable: start a
turn, detach, list, and swap back.

## True isolation: one sandbox per detached session

A detached session that runs in the same Freehand shares one process, one `/tmp`, one HOME and one set of
file descriptors with every other detached session. A turn that writes `/tmp/feed.db` collides with another
turn doing the same, and a crash takes every background session with it. The answer is the sandbox this desk
already runs Freehand in: **one bubblewrap sandbox per detached session**.

### What `daemon.ensure` gives us, and what it does not

`daemon.ensure(cwd)` starts `python -m freehand web --daemon` with `start_new_session=True` and records one
server in `~/.freehand/web.json`, replacing an older build when it is idle. That is one server for the whole
home, so it cannot be the isolation unit. The per-session daemon needs three changes:

1. **Its own state file.** `read_state()` reads a fixed path; a session daemon writes
   `~/.freehand/sessions/<id>/.state/daemon.json` instead, so two daemons do not overwrite each other's
   address. (`--state PATH`, threaded through `ensure`, `ping` and `_call`.)
2. **Its own `/tmp` and HOME.** The sandbox gives each session a tmpfs, so a benchmark's scratch database,
   a build tree and a cache belong to that session alone.
3. **Its own PID namespace.** A session's processes are invisible to another session's, and `pkill -f` in one
   cannot reach the other.

### The sandbox a detached session gets

The same view `freehand-bubblewrap` builds, per session:

- **Writable:** the session's own directory, `~/.freehand`, and each `--rw` path.
- **Read-only:** `/usr`, `/etc`, `/nix`, the toolchains, the D-Bus and systemd sockets.
- **Absent:** other sessions' directories, `~/.ssh`, the Bao credentials unless `--bao` is asked for.
- **Its own:** `/tmp`, PIDs, IPC and UTS namespaces. `--host-pids` when a session must profile the host.
- **Root through the broker:** `sudo` inside is the stand-in that sends checked requests to
  ` freehand-root@<id>.service`, so a session can install a unit or run bpftrace without being root.

### The commands

    freehand detach [--sandbox]        # run this session on, in its own sandbox
    freehand sessiond list             # the sandboxes: id, state, uptime, what they hold
    freehand fg ID                     # the view swaps; the sandbox keeps running either way
    freehand sessiond end ID           # end one sandbox; the session and its transcript stay

A swap is a view change and costs nothing: the sandbox, the running turn and the journal stay where they
are. Ending a sandbox is the only destructive operation, and it ends the process, not the session.

### The costs, stated plainly

- **Memory.** A Freehand server is a process; N detached sessions are N processes, roughly 100–200 MB each.
  The cap is a knob (`FREEHAND_SESSIOND_MAX`, default 4) and the oldest idle one ends first, on the same
  rule the daemon already uses for an idle server.
- **Startup.** A sandbox starts in well under a second; the server inside it takes seconds. A swap that
  brings a *stopped* session to the foreground pays that, and a swap between two running ones pays nothing.
- **What isolation does not buy.** Two sessions in the same folder still share those files — that is what a
  fork is for. Isolation is about processes, `/tmp`, crashes and credentials, not about the working tree.

### Failure modes worth naming

- **A sandbox that cannot start** (no bubblewrap, or the home is gone) must fall back to the shared daemon
  and say so, not fail the detach silently.
- **A session that outlives its sandbox** — the machine restarted — leaves a session whose state says
  running. `sessiond list` reports it as *dead* rather than pretending, and `fg` on it opens the journal at
  the last turn.
- **Credentials.** `--bao` per session, not per home: a background session that mints GitHub tokens should
  be the one that has them, and the others should not.

## The opposite of a fork: absorbing a branch

A fork makes one session two. Its inverse takes two sessions and makes one, and it is a different operation
from a merge, because a fork has a fact a merge does not: **the two share a known prefix**. ` session.fork`
copies the transcript, the journal, the message records, the images and the snapshots at the moment it runs,
so every item before the fork point is byte-identical in both, and everything after is the branch's own.

### Finding the fork point

Not a stored pointer — a comparison. Both sessions hold `transcript.json` and a `transcript_sha` in
`.state/meta.json`; the fork point is the longest common prefix of the two item lists, by item identity.
The journal agrees: it is copied verbatim, so the two journals share a prefix of records too. When the
prefixes differ in length by more than the items each side added, one of them was edited after the fork,
and the operation says so rather than guessing.

### The two cases

**One side moved on** — the common case. `A` sat idle after the fork and `B` did the work. Absorbing puts
`B`'s suffix onto `A`: `A` keeps its identity (id, title, config, its snapshot lineage) and its conversation
continues from `B`'s. `B` is marked absorbed and leaves the lists, its directory kept under `trash/` as
` session.trash` already does, so a mistake can be undone by moving it back.

    freehand absorb B          # into the session in this folder that B was forked from
    freehand absorb B --into A # or name the target

**Both sides moved on** — a real merge, and it needs a rule you choose, not one the tool invents:

    freehand absorb B --merge ours    # A's turns after the fork point, then B's
    freehand absorb B --merge theirs  # B's, then A's
    freehand absorb B --merge discard-a   # B's alone, A's after the point dropped
    freehand absorb B --merge discard-b   # A's alone

Interleaving two lines of work by timestamp is not offered. It produces a transcript that never happened:
turns that refer to answers given later, tool results before the edit they describe. A merge here is a
concatenation with a stated order, and the transcript says which.

### What absorbing does and does not carry

- **The files are already shared.** A fork does not copy the working tree; both sessions work on the same
  folder. So there is no file merge, and nothing to un-share.
- **Snapshots are per session.** ` snapshots.git` is copied at the fork and each side commits to its own
  after. Absorbing keeps the target's lineage and records the source's commits as a note in the transcript,
  because silently rewriting which history a session claims is the kind of quiet lie that costs a week.
- **Config stays with the target.** The point of absorbing into `A` is keeping `A`'s model, knobs and title.
  `B`'s config is kept in the absorbed directory, not merged in.
- **The journal is appended, not rewritten.** `A`'s journal gains the records of `B`'s turns after the fork
  point, with a record saying they came from `B`. The transcript stays the thing a window renders; the
  journal stays the audit.

### Why this is the inverse and not a copy

A copy leaves two sessions that agree, and the next edit divergence is invisible. Absorbing removes the
duplicate: one session, one list entry, one lineage, and a record of where the other one went. The fork
point remains findable afterwards, because the common prefix is still there — so `absorb` can be undone by
forking again at the same point.
