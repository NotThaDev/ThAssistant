# /// script
# requires-python = ">=3.13"
# dependencies = ["websockets==17.4"]
# ///
"""Tha's program for this Mac: pairs with the ThAssistant server and runs a fixed list of actions.

Usage: tha_computer.py pair [server] | run [--with-parent]
"""

import asyncio
import base64
import binascii
import ctypes
import difflib
import glob
import hashlib
import hmac
import http.client
import json
import os
import re
import secrets
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import uuid

PORT = 8002
FOLDER = os.path.join(os.path.expanduser("~"), "Library", "Application Support", "Tha")
ACT_DELAY = 1.0  # seconds between the answer to a risky action and the action itself
DELAYED = {"suspend", "restart", "shut_down"}
APP_DIRS = ["/Applications", "/System/Applications", "/System/Applications/Utilities", os.path.expanduser("~/Applications")]
NESTED_DIR = "/Applications"  # one folder below this is searched too
LOCK_LIB = "/System/Library/PrivateFrameworks/login.framework/login"
HOST_MESSAGE = "The server must be a host name or an address: letters, digits, dots and dashes only."
BAD_ANSWER = "The server did not answer properly."
PAIR_ERRORS = {
    "no_board": "Turn on the board, then try again.",
    "old_firmware": "Update the board's firmware first.",
    "busy": "Another computer is being paired. Try again in 2 minutes.",
    "expired": "The code expired. Start again.",
}

# What macOS shows as "Now Playing" gets the command: MediaRemote, from osascript (JavaScript).
MEDIA_JXA = '''ObjC.import("Foundation");
function run(argv){
 $.NSBundle.bundleWithPath("/System/Library/PrivateFrameworks/MediaRemote.framework/").load;
 let app = null;
 try { app = ObjC.unwrap($.NSClassFromString("MRNowPlayingRequest").localNowPlayingPlayerPath.client.bundleIdentifier); } catch (e) {}
 if (!app) return "nothing_playing";
 ObjC.bindFunction("MRMediaRemoteSendCommand", ["bool", ["int", "id"]]);
 const sent = $.MRMediaRemoteSendCommand(parseInt(argv[0]), $());
 delay(0.3);  // the command leaves before the script ends
 return sent ? "sent" : "failed";
}'''
MEDIA = {"media_play": 0, "media_pause": 1, "media_next": 4, "media_previous": 5}
DISPLAY_JXA = '''ObjC.import("Foundation");
function run(argv){
 const fm = $.NSFileManager.defaultManager;
 return JSON.stringify(argv.map(p => ObjC.unwrap(fm.displayNameAtPath(p))));
}'''
CLOSE_JXA = '''ObjC.import("AppKit");
function run(argv){
 const apps = $.NSWorkspace.sharedWorkspace.runningApplications;
 for (let i = 0; i < apps.count; i++) {
  const app = apps.objectAtIndex(i);
  if (app.bundleURL && ObjC.unwrap(app.bundleURL.path) === argv[0]) { app.terminate; return "closed"; }
 }
 return "not_open";
}'''


class Failure(Exception):
    def __init__(self, error, similar=None):
        super().__init__(error)
        self.error = error
        self.similar = similar


def die(message):
    print(message, file=sys.stderr)
    raise SystemExit(1)


def log(text):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), text, flush=True)


def b64(data):
    return base64.b64encode(data).decode()


def _b64(text):
    try:
        return base64.b64decode(text, validate=True)
    except (TypeError, ValueError, binascii.Error):
        return b""


def valid_host(host):
    return isinstance(host, str) and re.fullmatch(r"[A-Za-z0-9.-]{1,253}", host) is not None


def proof(code, side, client_nonce, server_nonce, cert_der):
    key = hashlib.scrypt(code.encode(), salt=client_nonce + server_nonce, n=2**15, r=8, p=1,
                         maxmem=64 * 2**20, dklen=32)
    return hmac.new(key, side + client_nonce + server_nonce + cert_der, hashlib.sha256).digest()


# --- the only function that starts programs ---------------------------------

def sh(*args, timeout=4):
    """Run a program with a list of arguments (never a shell). Returns (exit code, output)."""
    try:
        r = subprocess.run(list(args), capture_output=True, text=True, timeout=timeout)
    except (subprocess.TimeoutExpired, OSError):
        return -1, ""
    return r.returncode, (r.stdout + r.stderr).strip()


def denied(text):
    return "-1743" in text or "not allowed" in text.lower()


def osa(*args):
    code, out = sh("osascript", *args)
    if denied(out):
        raise Failure("no_permission")
    if code != 0:
        raise Failure("failed")
    return out


# --- config -------------------------------------------------------------------

def config_path():
    return os.path.join(FOLDER, "computer.json")


def load_config():
    try:
        with open(config_path()) as f:
            cfg = json.load(f)
    except (OSError, ValueError):
        return {}
    return cfg if isinstance(cfg, dict) else {}


def save_config(cfg):
    os.makedirs(FOLDER, mode=0o700, exist_ok=True)
    os.chmod(FOLDER, 0o700)
    fd, tmp = tempfile.mkstemp(dir=FOLDER, prefix=".computer-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w") as f:
            os.fchmod(f.fileno(), 0o600)
            json.dump(cfg, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, config_path())
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def load_running_config():
    cfg = load_config()
    if not all(isinstance(cfg.get(k), str) for k in ("id", "server", "certificate", "token")) \
            or not valid_host(cfg["server"]):
        die("Pair the computer first.")
    return cfg


def computer_name():
    code, out = sh("scutil", "--get", "ComputerName")
    name = out if code == 0 and out else socket.gethostname()
    return re.sub(r"[^\w '.-]", "", name)[:32].strip() or "Mac"


# --- pairing ------------------------------------------------------------------

def _connect(server):
    """Connect without checking the certificate: it is not known yet. Returns (connection, DER)."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    conn = http.client.HTTPSConnection(server, PORT, context=ctx, timeout=10)
    try:
        conn.connect()
    except (OSError, UnicodeError):  # UnicodeError: a name such as a..b
        conn.close()
        die(f"Could not reach the server on port {PORT}. Is Tha running?")
    return conn, conn.sock.getpeercert(True)


def _post(conn, path, body):
    try:
        conn.request("POST", path, body=json.dumps(body), headers={"Content-Type": "application/json"})
        data = json.loads(conn.getresponse().read())
    except socket.timeout:
        die("The server did not answer in time.")
    except (OSError, ValueError):
        die(BAD_ANSWER)
    if not isinstance(data, dict):
        die(BAD_ANSWER)
    return data


def _fail(error):
    die(PAIR_ERRORS.get(error, "Pairing failed."))


def pair(server="localhost"):
    cfg = load_config()
    if not isinstance(cfg.get("id"), str):
        cfg["id"] = str(uuid.uuid4())
        save_config(cfg)  # kept even if this pairing fails, so the next try is the same computer
    client_nonce = secrets.token_bytes(32)
    conn, first_cert = _connect(server)
    data = _post(conn, "/computer/pair", {"id": cfg["id"], "client_nonce": b64(client_nonce)})
    conn.close()
    if "error" in data:
        _fail(data["error"])
    pairing, server_nonce = data.get("pairing"), _b64(data.get("server_nonce"))
    if not isinstance(pairing, str) or len(server_nonce) != 32:
        die(BAD_ANSWER)
    name = computer_name()
    for _ in range(5):
        code = "".join(c for c in input("Code on the board: ") if c.isdigit())
        if len(code) != 8:
            print("The code has 8 digits.")
            continue
        conn, cert = _connect(server)
        if cert != first_cert:
            conn.close()
            die("The certificate changed during pairing. Start again.")
        mine = proof(code, b"client", client_nonce, server_nonce, cert)
        data = _post(conn, "/computer/pair/confirm", {"pairing": pairing, "name": name, "proof": b64(mine)})
        conn.close()
        if data.get("error") == "wrong_code":
            print("Wrong code.")
            continue
        if "error" in data:
            _fail(data["error"])
        # Checked before anything is saved: a device in the middle cannot pass this.
        if not hmac.compare_digest(_b64(data.get("proof")), proof(code, b"server", client_nonce, server_nonce, cert)):
            die("This is not Tha's server.")
        token = data.get("token")
        if not isinstance(token, str):
            die(BAD_ANSWER)
        cfg.update(server=server, certificate=ssl.DER_cert_to_PEM_cert(cert), token=token,
                   name=data.get("name", name))
        save_config(cfg)
        print(f"Paired as {cfg['name']}.")
        return
    die("Too many wrong codes. Start again.")


# --- actions ------------------------------------------------------------------

def app_paths():
    paths = []
    for folder in APP_DIRS:
        paths += glob.glob(os.path.join(glob.escape(folder), "*.app"))
    paths += glob.glob(os.path.join(glob.escape(NESTED_DIR), "*", "*.app"))
    return sorted(set(paths))


def _shown_names(paths):
    """The name each app has in the system language, in one osascript call."""
    fallback = [os.path.basename(p)[:-4] for p in paths]
    if not paths:
        return fallback
    code, out = sh("osascript", "-l", "JavaScript", "-e", DISPLAY_JXA, *paths)
    try:
        names = json.loads(out) if code == 0 else None
    except ValueError:
        names = None
    if not isinstance(names, list) or len(names) != len(paths):
        return fallback
    return [str(n)[:-4] if str(n).endswith(".app") else str(n) for n in names]


def find_app(name):
    if not isinstance(name, str) or not 0 < len(name) <= 64 or name.startswith("-") or not name.isprintable():
        raise Failure("app_not_found")
    paths = app_paths()
    pairs = []  # (name, path): the file name and the name in the system language
    for path, shown in zip(paths, _shown_names(paths)):
        pairs += [(os.path.basename(path)[:-4], path), (shown, path)]
    wanted = name.casefold()
    for candidate, path in pairs:
        if candidate.casefold() == wanted:
            return path
    originals = {}
    for candidate, _ in pairs:
        originals.setdefault(candidate.casefold(), candidate)
    close = difflib.get_close_matches(wanted, list(originals), n=5, cutoff=0.6)
    raise Failure("app_not_found", similar=[originals[c][:64] for c in close])


def open_app(msg):
    if sh("open", "-a", find_app(msg.get("app")))[0] != 0:
        raise Failure("failed")


def close_app(msg):
    if osa("-l", "JavaScript", "-e", CLOSE_JXA, find_app(msg.get("app"))) != "closed":
        raise Failure("app_not_open")


def _set_volume(level):
    osa("-e", "on run argv", "-e", "set volume output volume (item 1 of argv as integer)", "-e", "end run",
        str(level))


def _current_volume():
    try:
        return int(osa("-e", "output volume of (get volume settings)"))
    except ValueError:
        raise Failure("failed")


def volume_set(msg):
    level = msg.get("level")
    if type(level) is not int or not 0 <= level <= 100:
        raise Failure("failed")
    _set_volume(level)


def volume_up(_msg):
    _set_volume(min(100, _current_volume() + 10))


def volume_down(_msg):
    _set_volume(max(0, _current_volume() - 10))


def mute(_msg):
    osa("-e", "set volume with output muted")


def unmute(_msg):
    osa("-e", "set volume without output muted")


def _media(number):
    out = osa("-l", "JavaScript", "-e", MEDIA_JXA, str(number))
    if out != "sent":
        raise Failure("nothing_playing" if out == "nothing_playing" else "failed")


def media_play(_msg):
    _media(MEDIA["media_play"])


def media_pause(_msg):
    _media(MEDIA["media_pause"])


def media_next(_msg):
    _media(MEDIA["media_next"])


def media_previous(_msg):
    _media(MEDIA["media_previous"])


def lock_screen():
    ctypes.CDLL(LOCK_LIB).SACLockScreenImmediate()


def lock(_msg):
    try:
        lock_screen()
    except OSError:
        raise Failure("failed")


def suspend(_msg):
    if sh("pmset", "sleepnow")[0] != 0:
        raise Failure("failed")


def restart(_msg):
    osa("-e", 'tell application "System Events" to restart')


def shut_down(_msg):
    osa("-e", 'tell application "System Events" to shut down')


ACTIONS = {
    "open_app": open_app, "close_app": close_app,
    "volume_set": volume_set, "volume_up": volume_up, "volume_down": volume_down,
    "mute": mute, "unmute": unmute,
    "media_play": media_play, "media_pause": media_pause, "media_next": media_next,
    "media_previous": media_previous,
    "lock": lock, "suspend": suspend, "restart": restart, "shut_down": shut_down,
}


def run_action(action, msg):
    fn = ACTIONS.get(action) if isinstance(action, str) else None
    if fn is None:
        return {"ok": False, "error": "unknown_action"}
    try:
        fn(msg)
    except Failure as e:
        out = {"ok": False, "error": e.error}
        if e.similar:
            out["similar"] = e.similar
        return out
    except Exception as exc:
        log(f"{action} failed: {type(exc).__name__}")
        return {"ok": False, "error": "failed"}
    return {"ok": True}


def check_permission():
    """Makes macOS ask for the permission now: a restart answers before it acts, so a refusal would come too late."""
    code, out = sh("osascript", "-e", 'tell application "System Events" to count processes', timeout=60)
    log("Permission: ok" if code == 0 and not denied(out) else "Permission: missing")  # install.sh and the Mac app read this line


# --- connection ---------------------------------------------------------------

def parse(raw):
    try:
        msg = json.loads(raw)
    except (TypeError, ValueError):
        return None
    if not isinstance(msg, dict) or type(msg.get("id")) is not int:
        return None
    return msg


async def handle(msg, send):
    mid, action = msg["id"], msg.get("action")
    if isinstance(action, str) and action in DELAYED:
        await send({"id": mid, "ok": True})  # the answer must leave before the Mac sleeps or restarts
        await asyncio.sleep(ACT_DELAY)
        result = await asyncio.to_thread(run_action, action, msg)
        log(f"{action}: {result}")
        return
    result = await asyncio.to_thread(run_action, action, msg)
    await send({"id": mid, **result})


async def session(ws):
    last = 0  # the id must grow within one connection
    async for raw in ws:
        msg = parse(raw)
        if msg is None or msg["id"] <= last:
            continue
        last = msg["id"]
        await handle(msg, lambda m: ws.send(json.dumps(m)))


def refusal(exc):
    if isinstance(exc, ssl.SSLCertVerificationError) or \
            isinstance(exc.__cause__, ssl.SSLCertVerificationError):
        return "The server's certificate is not the saved one. Pair the computer again."
    if getattr(getattr(exc, "response", None), "status_code", None) in (401, 403):
        return "The server refused the token. Pair the computer again."
    return None


async def serve(cfg):
    import websockets  # only here, so the other commands and the tests need no install

    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_REQUIRED
    ctx.load_verify_locations(cadata=cfg["certificate"])  # only the saved certificate is accepted
    url = f"wss://{cfg['server']}:{PORT}/computer/v1/"
    headers = {"Device-Id": cfg["id"], "Authorization": "Bearer " + cfg["token"]}
    delay, refused = 1, False
    while True:
        started = time.monotonic()
        try:
            async with websockets.connect(url, ssl=ctx, additional_headers=headers, max_size=16384) as ws:
                refused = False
                log("Connected.")
                await session(ws)
            log("Connection closed.")
        except Exception as exc:
            reason = refusal(exc)
            if reason:
                if not refused:
                    log(reason)
                    refused = True
                await asyncio.sleep(30)
                continue
            log(f"Connection failed: {type(exc).__name__}.")
        if time.monotonic() - started >= 60:
            delay = 1
        await asyncio.sleep(delay)
        delay = min(delay * 2, 30)


def exit_with_parent():
    """Ends the program when its input closes: the app that started it is gone, even if it was killed."""
    def wait():
        while os.read(0, 1024):
            pass
        os._exit(0)
    threading.Thread(target=wait, daemon=True).start()


def main(argv):
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        die("Do not run this as root.")
    command = argv[1] if len(argv) > 1 else ""
    if command == "pair" and len(argv) <= 3:
        server = argv[2] if len(argv) == 3 else "localhost"
        if not valid_host(server):
            die(HOST_MESSAGE)
        pair(server)
        return 0
    if command == "run" and argv[2:] in ([], ["--with-parent"]):
        cfg = load_running_config()
        if argv[2:]:
            exit_with_parent()
        check_permission()
        asyncio.run(serve(cfg))
        return 0
    die("usage: tha_computer.py pair [server] | run [--with-parent]")


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
