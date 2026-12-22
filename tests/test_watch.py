"""Watches: a fork that works in the background (its own process, a scripted API) and is absorbed back."""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time

import pytest
from fakes import FakeResponses, call, say, transcript
from repl_driver import Driver, wait_until

from freehand import cli, export, session, watch
from freehand.runtime.agent import Agent


def ended(d, timeout=30.0):
    wait_until(lambda: not watch.running(d), timeout, "the watch to end")
    return watch.state(d)


def has(request, text):
    return text in json.dumps(request["input"])


def by_content(replies):
    """The watch and its session ask one fake API, in an order nobody promises: answered by their last message."""
    def answer(body):
        last = json.dumps(body["input"][-3:])
        return next((out for key, out in replies if key in last), [say("nothing scripted")])
    return [answer] * 20


@pytest.fixture
def api(tmp_path, monkeypatch):
    servers = []

    def start(script):
        srv = FakeResponses(script)
        servers.append(srv)
        session.save_setting("api_base", srv.url)
        return srv
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("FREEHAND_SESSION", raising=False)
    yield start
    for d in watch.every():
        if watch.running(d):
            watch.stop(d)
    for srv in servers:
        srv.close()


def talk(d, text):
    agent = Agent(d)
    agent.log_to_stderr = False
    agent.start()
    return agent.submit(text)


def base(tmp_path, text="remember 42"):
    d = session.create(tmp_path, interactive=True)
    talk(d, text)
    return d


def shown(d):
    return [e["text"] for e in export.timeline(d) if e["kind"] in ("user", "assistant")]


def test_a_watch_runs_in_the_background_and_leaves_its_session_free(tmp_path, api):
    srv = api(by_content([("remember 42", [say("noted")]),
                          ("wait for it", [call("bash", 1, command="sleep 3; echo built")]),
                          ("built", [say("the build ended")]), ("meanwhile", [say("still here")])]))
    a = base(tmp_path)
    t0 = time.time()
    d = watch.start(a, "wait for it")
    assert time.time() - t0 < 2.5 and watch.state(d) == "running"
    assert talk(a, "meanwhile")[1] == "still here"             # the session it came from is not held up
    assert watch.state(d) == "running"
    assert ended(d) == "done" and watch.record(d)["summary"] == "the build ended"
    assert any(has(r, "remember 42") and has(r, "wait for it") for r in srv.requests)     # it has the conversation
    assert not any(has(r, "wait for it") and has(r, "meanwhile") for r in srv.requests)   # and not what came after
    assert watch.of(a) == [d] and watch.parent(d) == a


def test_absorbing_a_watch_goes_on_from_it(tmp_path, api):
    srv = api([[say("noted")], [call("bash", 1, command="echo built")], [say("the build ended")], [say("yes")]])
    a = base(tmp_path)
    before, spent = transcript(a), session.info(a)["meta"]
    d = watch.start(a, "wait for it")
    assert ended(d) == "done"
    theirs, total = transcript(d), session.info(d)["meta"]
    assert watch.absorb(d) == a
    assert transcript(a)[:len(before)] == before and len(transcript(a)) == len(theirs)
    assert shown(a) == ["remember 42", "noted", "wait for it", "the build ended"]
    now = session.info(a)["meta"]
    for key in ("model_calls", "input_tokens", "output_tokens", "cost_usd", "tool_calls", "turn"):
        assert now[key] == total[key] > spent[key] or key == "cost_usd" and now[key] == total[key]
    assert not d.exists() and (tmp_path_home() / "trash" / d.name / "session.json").is_file()
    assert watch.of(a) == [] and d not in [s["path"] for s in session.all_sessions()]
    # the command's output moved along: the file the journal names is there
    outputs = [json.loads(x)["output"] for x in (a / "log" / "journal.jsonl").read_text().splitlines()
               if '"tool_result"' in x]
    assert outputs and all("built" in open(p).read() and str(a) in p for p in outputs)
    assert talk(a, "did it?")[1] == "yes" and has(srv.requests[-1], "the build ended")


def tmp_path_home():
    from freehand.runtime import auth
    return auth.home()


@pytest.mark.parametrize("rule, said, order", [
    ("ours", ["remember 42", "noted", "meanwhile", "still here", "wait for it", "it ended"], "AB"),
    ("theirs", ["remember 42", "noted", "wait for it", "it ended", "meanwhile", "still here"], "BA"),
    ("discard-a", ["remember 42", "noted", "wait for it", "it ended"], "B"),
    ("discard-b", ["remember 42", "noted", "meanwhile", "still here"], "A")])
def test_when_both_went_on_the_person_chooses(tmp_path, api, rule, said, order):
    api(by_content([("remember 42", [say("noted")]), ("wait for it", [say("it ended")]),
                    ("meanwhile", [say("still here")]), ("and now", [say("fine")])]))
    a = base(tmp_path)
    d = watch.start(a, "wait for it")
    assert ended(d) == "done"
    talk(a, "meanwhile")
    kept, calls = (a / "transcript.json").read_bytes(), session.info(a)["meta"]["model_calls"]
    with pytest.raises(watch.NeedsRule) as asked:
        watch.absorb(d)
    assert asked.value.rules == list(watch.RULES)
    assert (a / "transcript.json").read_bytes() == kept and d.exists()      # nothing was changed by asking
    watch.absorb(d, rule=rule)
    assert shown(a) == said
    text = json.dumps(transcript(a))
    at = {"A": text.find("still here"), "B": text.find("it ended")}
    assert [k for k in sorted(at, key=at.get) if at[k] >= 0] == list(order)
    assert ("[harness] the user absorbed session" in text) == (len(order) == 2)     # the seam is said, once
    assert session.info(a)["meta"]["model_calls"] == calls + 1                    # paid for, whatever was kept
    records = json.loads((a / "messages.json").read_text()) if (a / "messages.json").exists() else []
    items = transcript(a)
    for m in records:                                                             # /undo and rewind find them
        assert m["text"] in json.dumps(items[m["items"]])
    assert talk(a, "and now")[1] == "fine"


def test_an_edited_beginning_is_said_not_guessed(tmp_path, api):
    api([[say("noted")], [say("it ended")]])
    a = base(tmp_path)
    d = watch.start(a, "wait for it")
    assert ended(d) == "done"
    data = json.loads((a / "transcript.json").read_text())
    data["items"][0]["content"][0]["text"] = "remember 43"
    (a / "transcript.json").write_text(json.dumps(data))
    for rule in (None, "ours", "theirs"):
        with pytest.raises(watch.WatchError):
            watch.absorb(d, rule=rule)
    assert d.exists()


def test_a_shared_beginning_that_was_cut_offers_only_one_side(tmp_path, api):
    api([[say("noted")], [say("it ended")]])
    a = base(tmp_path)
    d = watch.start(a, "wait for it")
    assert ended(d) == "done"
    data = json.loads((a / "transcript.json").read_text())
    data["items"] = data["items"][:1]
    (a / "transcript.json").write_text(json.dumps(data))
    with pytest.raises(watch.NeedsRule) as asked:
        watch.absorb(d)
    assert asked.value.rules == ["discard-a", "discard-b"]
    watch.absorb(d, rule="discard-a")
    assert "it ended" in json.dumps(transcript(a))


def test_stopping_a_watch_kills_its_command_and_leaves_a_valid_session(tmp_path, api):
    api([[say("noted")], [call("bash", 1, command="echo $$ > pid; sleep 60")]])
    a = base(tmp_path)
    d = watch.start(a, "wait for it")
    with pytest.raises(watch.WatchError, match="still running"):
        watch.absorb(d)
    wait_until(lambda: (tmp_path / "pid").exists() and (tmp_path / "pid").read_text().strip(), what="the command")
    assert watch.stop(d) and watch.state(d) == "stopped"
    pid = int((tmp_path / "pid").read_text())

    def gone():
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return True
        return False
    wait_until(gone, 5, "the command to be gone")
    calls = {i["call_id"] for i in transcript(d) if i.get("type") == "function_call"}
    assert calls == {i["call_id"] for i in transcript(d) if i.get("type") == "function_call_output"}
    assert watch.stop(d) is False


def test_a_watch_whose_process_was_killed_is_dead_not_running(tmp_path, api):
    api([[say("noted")], [call("bash", 1, command="sleep 3")]])
    a = base(tmp_path)
    d = watch.start(a, "wait for it")
    wait_until(lambda: (d / ".state" / "watch.pid").exists(), what="the process")
    os.kill(int((d / ".state" / "watch.pid").read_text()), signal.SIGKILL)
    assert ended(d, 5) == "dead"                # though the command it had started is still there: it has no lock


def test_a_watch_does_not_import_the_projects_files(tmp_path, api):
    api([[say("noted")], [say("it ended")]])
    a = base(tmp_path)
    (tmp_path / "json.py").write_text("raise SystemExit('the json.py of the project was run')\n")
    d = watch.start(a, "wait for it")
    assert ended(d) == "done", (d / "log" / "watch.log").read_text()


def test_a_failed_watch_says_why(tmp_path, api):
    srv = api([[say("noted")]])
    a = base(tmp_path)
    srv.close()
    session._atomic_write_json(a / "config.json", {**json.loads((a / "config.json").read_text()),
                                                   "request_max_retries": 0, "stream_max_retries": 0,
                                                   "unbounded_connection_retries": False, "retry_budget_s": 0})
    d = watch.start(a, "wait for it")
    assert ended(d) == "failed" and watch.record(d)["summary"]


def test_the_shell_commands(tmp_path, api, capsys):
    api([[say("noted")], [say("it ended")]])
    a = base(tmp_path)
    assert cli.main(["watch", "wait", "for", "it"]) == 0
    name = capsys.readouterr().out.strip()
    d = session.sessions_dir() / name
    assert ended(d) == "done"
    assert cli.main(["bg"]) == 0
    assert f"{name}  done" in capsys.readouterr().out
    talk(a, "meanwhile")
    assert cli.main(["absorb", name]) == 2 and "discard-b" in capsys.readouterr().err
    assert cli.main(["absorb", name, "--merge", "ours"]) == 0
    assert cli.main(["absorb", name]) == 1                              # it is gone from the lists
    assert cli.main(["watch", "  "]) == 1


def test_the_model_can_start_a_watch_from_its_own_bash(tmp_path, api):
    freehand = f"{sys.executable} -m freehand"
    srv = api(by_content([("Watching in a fork", [say("started")]), ("look out", [say("seen")]),
                          ("go on", [call("bash", 1, command=f"{freehand} watch look out")]),
                          ("remember 42", [say("noted")])]))
    a = base(tmp_path)
    env = {**os.environ, "PYTHONPATH": str(session.PROMPT.parents[1])}
    out = subprocess.run([sys.executable, "-m", "freehand", "-p", "go on", "--resume", a.name], cwd=tmp_path, env=env,
                         capture_output=True, text=True, timeout=60)
    assert out.stdout.strip() == "started", out.stderr
    [d] = watch.of(a)                                                   # of this session, though its turn was running
    assert ended(d) == "done" and watch.record(d)["summary"] == "seen"
    asked = next(r for r in srv.requests if has(r, "look out") and not has(r, "Watching in a fork"))
    assert has(asked, "go on")                                          # the turn under way, as far as it was saved


def test_the_terminal_watches_while_the_model_works_and_absorbs(tmp_path, api):
    api(by_content([("tell me", [say("the build ended")]),
                    ("long job", [call("bash", 1, command="sleep 8; echo over")]),
                    ("remember 42", [say("noted")]), ("over", [say("job over")])]))
    session.save_setting("absorb_watches", False)
    a = session.create(tmp_path, interactive=True)
    drv = Driver(a, tmp_path)
    try:
        drv.turn("remember 42")
        started = drv.app.turns_started
        drv.send("long job\r")
        wait_until(lambda: drv.app.turns_started > started and drv.app.busy, what="the turn")
        drv.send("/watch tell me when the build ends\r")
        wait_until(lambda: "Watching in the background as" in drv.out, what="the watch, in the middle of a turn")
        assert drv.app.busy
        [d] = watch.of(a)
        assert ended(d) == "done"
        time.sleep(1.5)                                                 # the window looks once a second
        assert drv.app.busy and "Watch done" not in drv.out             # not into the middle of the model's work
        drv.wait_idle()
        wait_until(lambda: "Watch done" in drv.out and "the build ended" in drv.out, what="the notice")
        drv.send("/bg\r")
        wait_until(lambda: d.name in drv.out.split("Watch done")[-1], what="the list")
        drv.send("/absorb ours\r")
        wait_until(lambda: f"Absorbed {d.name}" in drv.out, what="absorbing")
        assert drv.app.dir == a and "the build ended" in json.dumps(drv.app.agent.items)
        drv.quit()
    finally:
        drv.app.agent.cancel()


def test_a_running_watch_is_shown_as_it_goes(tmp_path, api):
    api(by_content([("remember 42", [say("noted")]), ("wait for it", [call("bash", 1, command="sleep 3; echo built")]),
                    ("built", [say("the build ended")]), ("and then", [say("then this")])]))
    a = base(tmp_path)
    d = watch.start(a, "wait for it")
    drv = Driver(a, tmp_path)
    drv.send(f"/fg {d.name}\r")
    wait_until(lambda: "goes back to it. This watch" in drv.out, what="the foreground")
    assert drv.app.dir == d
    drv.send("and then\r")
    wait_until(lambda: "back in the input" in drv.out, what="the refusal")
    wait_until(lambda: "the build ended" in drv.out and "This watch is done" in drv.out, 30, "the rest of the watch")
    assert drv.out.count("the build ended") == 1
    drv.send("\r")                                                      # the message given back is sent now
    wait_until(lambda: "then this" in drv.out, what="the next turn")
    drv.wait_idle()
    drv.send("/absorb\r")                                               # from inside it: back to where it came from
    wait_until(lambda: f"Absorbed {d.name} into {a.name}" in drv.out, what="absorbing")
    assert drv.app.dir == a and "then this" in json.dumps(transcript(a))
    drv.quit()


def order(d, *texts):
    items = json.dumps(transcript(d))
    return [items.index(t) for t in texts]


def test_a_watch_that_is_done_comes_back_by_itself_after_the_models_work(tmp_path, api):
    srv = api(by_content([("tell me", [say("the build ended")]),
                          ("long job", [call("bash", 1, command="sleep 5; echo over")]),
                          ("remember 42", [say("noted")]), ("over", [say("job over")]), ("so?", [say("both known")])]))
    a = session.create(tmp_path, interactive=True)
    drv = Driver(a, tmp_path)
    try:
        drv.turn("remember 42")
        drv.send("/watch tell me when the build ends\r")
        wait_until(lambda: watch.of(a), what="the watch")
        drv.send("long job\r")
        wait_until(lambda: drv.app.busy, what="the turn")
        [d] = watch.of(a)
        assert ended(d) == "done"
        time.sleep(1.5)                                                 # the window looks once a second
        assert drv.app.busy and d.exists() and "Watch done" not in drv.out      # not into the middle of the work
        wait_until(lambda: "its turns are now part of" in drv.out and "the build ended" in drv.out, what="absorbing")
        assert not d.exists() and watch.of(a) == []
        at = order(a, "noted", "job over", "the build ended")           # nothing dropped, this session's turns first
        assert at == sorted(at)
        drv.turn("so?")
        assert has(srv.requests[-1], "job over") and has(srv.requests[-1], "the build ended")
        drv.quit()
    finally:
        drv.app.agent.cancel()


def test_a_message_sent_while_a_watch_comes_back_waits_and_knows_of_it(tmp_path, api, monkeypatch):
    srv = api(by_content([("remember 42", [say("noted")]), ("tell me", [say("the build ended")]),
                          ("quick one", [say("answered")])]))
    a = base(tmp_path)
    real, under_way = watch.absorb, []

    def slow(*args):
        under_way.append(True)
        time.sleep(1.5)
        return real(*args)
    monkeypatch.setattr(watch, "absorb", slow)
    drv = Driver(a, tmp_path)
    watch.start(a, "tell me")
    wait_until(lambda: under_way, 30, "absorbing to begin")
    drv.send("quick one\r")
    wait_until(lambda: "answered" in drv.out, 30, "the reply")
    drv.wait_idle()
    assert has(srv.requests[-1], "the build ended")
    at = order(a, "noted", "the build ended", "quick one", "answered")
    assert at == sorted(at)
    drv.quit()


@pytest.mark.parametrize("why", ["failed", "edited", "cut"])
def test_a_watch_that_needs_a_decision_is_left_to_the_person(tmp_path, api, why):
    said = {"status": 400, "error": {"message": "no such thing"}} if why == "failed" else [say("the build ended")]
    api(by_content([("remember 42", [say("noted")]), ("tell me", said)]))
    a = base(tmp_path)
    d = watch.start(a, "tell me")
    assert ended(d) == ("failed" if why == "failed" else "done")
    data = json.loads((a / "transcript.json").read_text())
    if why == "edited":
        data["items"][0]["content"][0]["text"] = "remember 43"
    elif why == "cut":
        data["items"] = data["items"][:1]
    (a / "transcript.json").write_text(json.dumps(data))
    drv = Driver(a, tmp_path)
    wait_until(lambda: f"/absorb {d.name} brings it back" in " ".join(drv.out.split()), 30, "the notice")
    assert d.exists() and "the build ended" not in json.dumps(transcript(a))
    drv.quit()
