"""Tests for tha_computer.py. They replace sh() and the lock call with fakes: nothing real starts."""

import asyncio
import base64
import itertools
import json
import os
import stat
import subprocess
import sys
import types

import pytest

import tha_computer as t

CERT = b"test certificate"
CERT_OTHER = b"other certificate"


def b64(data):
    return base64.b64encode(data).decode()


# --- proof and pairing --------------------------------------------------------

def test_proof_matches_fixed_example():
    cn, sn = bytes(range(32)), bytes(range(32, 64))
    assert b64(t.proof("48217390", b"client", cn, sn, b"test certificate")) == "QjGG1u+4zimTQz8LubDss3d93T7g3UOux4uHfptYAvA="
    assert b64(t.proof("48217390", b"server", cn, sn, b"test certificate")) == "ze2F8gSemnZ8kDK9XTwgePiKdD/Fwk/B3L4SSyXtwUg="


class FakeConn:
    def __init__(self, server):
        self.server = server
        self.reply = None

    def request(self, method, path, body=None, headers=None):
        self.reply = self.server(path, json.loads(body))

    def getresponse(self):
        return types.SimpleNamespace(read=lambda: json.dumps(self.reply).encode())

    def close(self):
        pass


class PairServer:
    """The server's pairing routes. The code is `code`; `echo` sends our own proof back."""

    def __init__(self, code="48217390", echo=False, error=None):
        self.code, self.echo, self.error = code, echo, error
        self.server_nonce = bytes(range(32, 64))
        self.client_nonce = None

    def __call__(self, path, body):
        if path == "/computer/pair":
            if self.error:
                return {"error": self.error}
            self.client_nonce = base64.b64decode(body["client_nonce"])
            return {"pairing": "p1", "server_nonce": b64(self.server_nonce)}
        mine = t.proof(self.code, b"client", self.client_nonce, self.server_nonce, CERT)
        if base64.b64decode(body["proof"]) != mine:
            return {"error": "wrong_code"}
        theirs = mine if self.echo else t.proof(self.code, b"server", self.client_nonce, self.server_nonce, CERT)
        return {"proof": b64(theirs), "token": "tok", "name": "Mac"}


@pytest.fixture
def folder(tmp_path, monkeypatch):
    path = tmp_path / "Tha"
    monkeypatch.setattr(t, "FOLDER", str(path))
    return path


def run_pair(monkeypatch, server, codes, certs=None, host="localhost"):
    certs = itertools.chain(certs or [], itertools.repeat(CERT))
    monkeypatch.setattr(t, "_connect", lambda h: (FakeConn(server), next(certs)))
    answers = iter(codes)
    monkeypatch.setattr("builtins.input", lambda prompt="": next(answers))
    monkeypatch.setattr(t, "sh", lambda *a: (1, ""))  # no computer name: the host name is used
    t.pair(host)


def read_config(folder):
    with open(folder / "computer.json") as f:
        return json.load(f)


def test_pair_saves_after_right_code(folder, monkeypatch):
    run_pair(monkeypatch, PairServer(), ["4821 7390"])
    cfg = read_config(folder)
    assert cfg["token"] == "tok" and cfg["server"] == "localhost" and cfg["id"]
    assert cfg["certificate"].startswith("-----BEGIN CERTIFICATE-----")


def test_wrong_code_then_right_code_saves(folder, monkeypatch):
    run_pair(monkeypatch, PairServer(), ["11111111", "123", "48217390"])
    assert read_config(folder)["token"] == "tok"


def test_server_that_sends_back_our_proof_is_refused(folder, monkeypatch):
    with pytest.raises(SystemExit):
        run_pair(monkeypatch, PairServer(echo=True), ["48217390"])
    cfg = read_config(folder)
    assert "token" not in cfg and "certificate" not in cfg


def test_changed_certificate_stops(folder, monkeypatch):
    with pytest.raises(SystemExit):
        run_pair(monkeypatch, PairServer(), ["48217390"], certs=[CERT, CERT_OTHER])
    assert "token" not in read_config(folder)


def test_id_is_saved_before_first_request(folder, monkeypatch):
    def down(path, body):
        raise OSError("down")
    with pytest.raises(SystemExit):
        run_pair(monkeypatch, down, ["48217390"])
    assert len(read_config(folder)["id"]) == 36


def test_server_error_message(monkeypatch, folder, capsys):
    with pytest.raises(SystemExit):
        run_pair(monkeypatch, PairServer(error="no_board"), [])
    assert "Turn on the board, then try again." in capsys.readouterr().err


def test_impossible_host_name_is_a_clear_error(capsys):
    with pytest.raises(SystemExit):
        t._connect("a..b")
    assert "Could not reach the server" in capsys.readouterr().err


def test_config_and_folder_modes(folder, monkeypatch):
    run_pair(monkeypatch, PairServer(), ["48217390"])
    assert stat.S_IMODE(os.stat(folder / "computer.json").st_mode) == 0o600
    assert stat.S_IMODE(os.stat(folder).st_mode) == 0o700


@pytest.mark.parametrize("host", ["localhost", "192.168.1.20", "mac-mini.local"])
def test_valid_hosts(host):
    assert t.valid_host(host)


@pytest.mark.parametrize("host", ["", "a;b", "$(id)", "a b", "../x", "host/path", None])
def test_invalid_hosts(host):
    assert not t.valid_host(host)


# --- fake system ----------------------------------------------------------------

class FakeSystem:
    """Replaces sh(): records every program and answers from `answers` (substring -> (code, output))."""

    def __init__(self, displays=None):
        self.calls = []
        self.displays = displays or {}
        self.answers = {}

    def __call__(self, *args):
        self.calls.append(args)
        if len(args) > 4 and args[4] == t.DISPLAY_JXA:
            paths = args[5:]
            return 0, json.dumps([self.displays.get(os.path.basename(p), os.path.basename(p)[:-4]) for p in paths])
        joined = " ".join(args)
        for key, answer in self.answers.items():
            if key in joined:
                return answer
        return 0, ""

    def started(self):
        return [c for c in self.calls if c[0] in ("open", "pmset") or c[0] == "osascript"]


@pytest.fixture
def apps(tmp_path, monkeypatch):
    root = tmp_path / "Applications"
    root.mkdir()
    for name in ["Calculator.app", "Spotify.app", "Notes.app"]:
        (root / name).mkdir()
    monkeypatch.setattr(t, "APP_DIRS", [str(root)])
    monkeypatch.setattr(t, "NESTED_DIR", str(tmp_path / "nowhere"))
    return root


@pytest.fixture
def system(apps, monkeypatch):
    fake = FakeSystem(displays={"Calculator.app": "Calcolatrice"})
    monkeypatch.setattr(t, "sh", fake)
    return fake


# --- actions ----------------------------------------------------------------------

def test_unknown_action_starts_nothing(system):
    assert t.run_action("format_disk", {}) == {"ok": False, "error": "unknown_action"}
    assert t.run_action(["open_app"], {}) == {"ok": False, "error": "unknown_action"}
    assert system.calls == []


@pytest.mark.parametrize("name", [
    'Calc"ulator', "Calc;rm -rf ~", "Calc$(id)", "../Calculator", "-a Calculator", "--args",
    "Calc`id`", "", "x" * 65, "Calculator\nopen",
])
@pytest.mark.parametrize("action", ["open_app", "close_app"])
def test_hostile_app_names_start_nothing(system, action, name):
    result = t.run_action(action, {"app": name})
    assert result["ok"] is False and result["error"] == "app_not_found"
    assert not [c for c in system.calls if c[0] in ("open", "pmset")]
    assert all("NSWorkspace" not in " ".join(c) for c in system.calls)


@pytest.mark.parametrize("name", ["calcolatrice", "CALCULATOR", "Calculator", "CaLcOlAtRiCe"])
def test_app_found_by_file_or_system_name(system, apps, name):
    assert t.run_action("open_app", {"app": name}) == {"ok": True}
    assert ("open", "-a", str(apps / "Calculator.app")) in system.calls


def test_similar_names_in_original_spelling(system):
    result = t.run_action("open_app", {"app": "Calcolatric"})
    assert result["error"] == "app_not_found"
    assert result["similar"][0] == "Calcolatrice"
    assert len(result["similar"]) <= 5


def test_close_app_not_open(system):
    system.answers["NSWorkspace"] = (0, "not_open")
    assert t.run_action("close_app", {"app": "Spotify"}) == {"ok": False, "error": "app_not_open"}


def test_close_app_running(system, apps):
    system.answers["NSWorkspace"] = (0, "closed")
    assert t.run_action("close_app", {"app": "Spotify"}) == {"ok": True}
    assert str(apps / "Spotify.app") in system.calls[-1]


@pytest.mark.parametrize("level", [True, False, -1, 101, "50", 50.0, None])
def test_volume_set_refuses_bad_levels(system, level):
    assert t.run_action("volume_set", {"level": level}) == {"ok": False, "error": "failed"}
    assert system.calls == []


def test_volume_set_sends_level_as_argument(system):
    assert t.run_action("volume_set", {"level": 50}) == {"ok": True}
    script, level = system.calls[-1][:-1], system.calls[-1][-1]
    assert level == "50" and "50" not in " ".join(script)


def test_volume_up_is_capped_at_100(system):
    system.answers["get volume settings"] = (0, "95")
    assert t.run_action("volume_up", {}) == {"ok": True}
    assert system.calls[-1][-1] == "100"


def test_volume_down_is_not_below_0(system):
    system.answers["get volume settings"] = (0, "5")
    assert t.run_action("volume_down", {}) == {"ok": True}
    assert system.calls[-1][-1] == "0"


def test_volume_unreadable_fails(system):
    system.answers["get volume settings"] = (0, "missing value")
    assert t.run_action("volume_up", {}) == {"ok": False, "error": "failed"}


def test_mute_and_unmute(system):
    assert t.run_action("mute", {}) == {"ok": True}
    assert t.run_action("unmute", {}) == {"ok": True}
    assert "set volume with output muted" in " ".join(system.calls[0])


def test_media_with_nothing_playing(system):
    system.answers["MRNowPlayingRequest"] = (0, "nothing_playing")
    assert t.run_action("media_play", {}) == {"ok": False, "error": "nothing_playing"}
    assert len(system.calls) == 1


@pytest.mark.parametrize("action,number", [("media_play", "0"), ("media_pause", "1"),
                                           ("media_next", "4"), ("media_previous", "5")])
def test_media_sends_command_number_as_argument(system, action, number):
    system.answers["MRNowPlayingRequest"] = (0, "sent")
    assert t.run_action(action, {}) == {"ok": True}
    assert len(system.calls) == 1 and system.calls[0][-1] == number


def test_lock_uses_the_lock_function_not_a_program(system, monkeypatch):
    locked = []
    monkeypatch.setattr(t, "lock_screen", lambda: locked.append(True))
    assert t.run_action("lock", {}) == {"ok": True}
    assert locked == [True] and system.calls == []


def test_risky_action_answers_before_it_acts(system, monkeypatch):
    monkeypatch.setattr(t, "ACT_DELAY", 0)
    sent = []

    async def send(message):
        sent.append(message)
        system.calls.append(("ANSWER", message["id"]))

    for action in ["suspend", "restart", "shut_down"]:
        system.calls.clear()
        asyncio.run(t.handle({"id": 7, "action": action}, send))
        assert system.calls[0] == ("ANSWER", 7)
        assert len(system.calls) >= 2
    assert sent[0] == {"id": 7, "ok": True}


def test_suspend_runs_pmset(system, monkeypatch):
    monkeypatch.setattr(t, "ACT_DELAY", 0)
    asyncio.run(t.handle({"id": 1, "action": "suspend"}, lambda m: asyncio.sleep(0)))
    assert ("pmset", "sleepnow") in system.calls


def test_permission_denied_answers_no_permission(system):
    system.answers["set volume with output muted"] = (1, "execution error: Not authorized (-1743)")
    assert t.run_action("mute", {}) == {"ok": False, "error": "no_permission"}


def test_not_allowed_text_answers_no_permission(system):
    system.answers["set volume with output muted"] = (1, "Not allowed to send keystrokes")
    assert t.run_action("mute", {}) == {"ok": False, "error": "no_permission"}


def test_other_failure_answers_failed(system):
    system.answers["set volume with output muted"] = (1, "something else")
    assert t.run_action("mute", {}) == {"ok": False, "error": "failed"}


@pytest.mark.parametrize("answer,line", [((1, "Not authorized to send Apple events (-1743)"), "Permission: missing"),
                                         ((0, "122"), "Permission: ok")])
def test_the_permission_is_logged_for_the_installer(monkeypatch, capsys, answer, line):
    monkeypatch.setattr(t, "sh", lambda *a, **k: answer)
    t.check_permission()
    assert line in capsys.readouterr().out


# --- the Mac app ----------------------------------------------------------------

def test_program_ends_when_the_app_is_gone():
    code = "import time, tha_computer; tha_computer.exit_with_parent(); print('ready', flush=True); time.sleep(60)"
    p = subprocess.Popen([sys.executable, "-c", code], cwd=os.path.dirname(t.__file__),
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        assert p.stdout.readline() == b"ready\n" and p.poll() is None
        p.stdin.close()
        assert p.wait(timeout=10) == 0
    finally:
        p.kill()


def test_texts_that_the_app_looks_for():
    here = os.path.dirname(t.__file__)
    with open(t.__file__) as program, open(os.path.join(here, "app", "src", "status.rs")) as app:
        program, app = program.read(), app.read()
    for text in ("Code on the board: ", "Connected.", "Connection closed.", "Connection failed: ",
                 "Pair the computer again.", "Permission: "):
        assert text in program and text in app, text
    assert "Could not reach the server" in program  # main.rs adds a hint to it


# --- connection messages --------------------------------------------------------

class FakeSocket:
    def __init__(self, messages):
        self.messages = messages
        self.sent = []

    def __aiter__(self):
        async def gen():
            for m in self.messages:
                yield m
        return gen()

    async def send(self, text):
        self.sent.append(json.loads(text))


def test_repeated_or_old_message_id_is_ignored(system):
    ws = FakeSocket([
        json.dumps({"id": 1, "action": "mute"}),
        json.dumps({"id": 1, "action": "mute"}),
        json.dumps({"id": 0, "action": "mute"}),
        "not json",
        json.dumps({"id": 2, "action": "unmute"}),
    ])
    asyncio.run(t.session(ws))
    assert [m["id"] for m in ws.sent] == [1, 2]
    assert sum(1 for c in system.calls if c[0] == "osascript") == 2
