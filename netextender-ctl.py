#!/usr/bin/env python3
"""Collect NetExtender state for the Omarchy bar plugin.

nxcli insists on a terminal, so every call runs under a pseudo-TTY. Profile
passwords stay in NetExtender's own files and are never copied into this
helper's JSON.
"""

from __future__ import annotations

import json
import os
import pty
import re
import select
import shutil
import signal
import stat
import subprocess
import tempfile
import termios
import sys
import time
from pathlib import Path

NXCLI = "/opt/netextender/nxcli"
TESTED_CLI_VERSION = "10.3.6"
CLI_VERSION = re.compile(r"Version\s+(\d+\.\d+\.\d+)(?:\((\d+)\))?")
CLI_VERSION_CACHE = Path.home() / ".cache" / "io.github.gbordiga.nx-vpn-panel" / "cli-version"
SECRET_TOOL = "/usr/bin/secret-tool"
KEYRING_SERVICE = "gbordiga.netextender"
KEYRING_TIMEOUT = 5
LOGIN_PASSWORD_MARKERS = {"user password", "input password", "password of", "password:"}
PROFILE_FILE = Path("/etc/SonicWall/NetExtender/Config/profile.json")
SERVICE = "NEService.service"
SAFE_NAME = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
SAFE_USER = re.compile(r"^[A-Za-z0-9._@+-]{0,64}$")
SAFE_DOMAIN = re.compile(r"^[A-Za-z0-9._ -]{0,64}$")
HOSTNAME = re.compile(
    r"^(?=.{1,253}$)([A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)"
    r"(?:\.(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?))*$"
)
IPV4 = re.compile(r"^(?:\d{1,3}\.){3}\d{1,3}$")
PROTOCOLS = {"auto": "Auto", "wireguard": "WireGuard", "tls": "TLS", "dtls": "DTLS"}
ANSI = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
MAX_TEXT = 160
MAX_PROFILES = 32
STATUS_TIMEOUT = 8
DISCONNECT_TIMEOUT = 20
ADD_TIMEOUT = 40
MAX_OUTPUT = 65536
SERVICE_LOG = Path("/var/log/SonicWall/NetExtender/neservice.log")
SETTING_FILE = Path("/etc/SonicWall/NetExtender/Config/setting.json")
USER_LOG_DIR = Path.home() / ".SonicWall" / "NetExtender" / "log"
LOG_EXPORT_ROOT = None
LOGIN_TIMEOUT = 300
SAFE_CERT_ID = re.compile(r"^[0-9]{1,4}$")
SAFE_ANSWER = re.compile(r"^[^\x00-\x08\x0b\x0c\x0e-\x1f]{0,128}$")
DOMAIN_ROW = re.compile(
    r"^\|\s*(\d+)\s*\|\s*([^|]*?)\s*\|\s*([^|]*?)\s*\|",
    re.M,
)

CONNECTED_KEYS = ("connected", "isconnected")
STATE_KEYS = ("state", "status", "sessionstate")
PENDING_STATE_TOKENS = (
    "logging", "totp", "otp", "mfa", "passcode", "authenticat", "connecting", "pending",
    "needauth", "needsms", "needcert", "needsaml", "needepc", "needpda", "needchangepass",
    "neednewpin", "needsyspin", "neednextpin", "needchallenge", "needbackup", "connectnotice",
    "canceling", "reconnecting", "needduo",
)
FAILED_STATE_TOKENS = ("failed", "passwdchanged", "passwordchanged")
CLEAR_JSON_STATE_RE = re.compile(
    r"^(?:state\s*[:_-]?\s*)?(?:disconnected|disconnecting|not\s+connected|connected|logon\s*success|idle|down|up|online|offline|logged\s*out|logout|established|logging\s*failed|connecting\s*failed|otp\s*failed|passwd\s*changed|password\s*changed)$",
    re.I,
)
STATUS_ERROR_RE = re.compile(
    r"(?:\b(?:error|failed|denied|timeout|exception|traceback)\b|timed\s+out|not\s+found|usage:|unknown command|unable to\b|cannot\b|nx service|neservice|\bdaemon\b)",
    re.I,
)
CLEAR_TEXT_STATUS = re.compile(r"\b(?:disconnected|not\s+connected|connected|idle|logged\s+out)\b", re.I)
CLEAR_COMPACT_STATUS = re.compile(r"state(?:disconnected|connected|idle|logout)\b", re.I)
NAME_KEYS = ("name", "connection", "connectionname", "profilename", "profile")
SERVER_KEYS = ("server", "host", "gateway")
SUFFIX_KEYS = ("domainsuffixes", "dnssuffix", "dnssuffixes", "dnssuffixlist")
IP_KEYS = ("ipv4", "ip", "clientip", "virtualip", "assignedip")
PROTO_KEYS = ("protocol", "proto")
SECONDS_KEYS = ("connectedseconds", "duration", "uptime")
SENT_KEYS = ("sentbytes", "tx", "bytessent")
RECV_KEYS = ("recvbytes", "rx", "bytesrecv", "bytesreceived")


def clip(value, limit=MAX_TEXT):
    text = str(value or "").replace("\x00", "").strip()
    if len(text) > limit:
        return text[: limit - 1] + "…"
    return text


def strip_term(text):
    cleaned = ANSI.sub("", str(text or ""))
    return re.sub(r"\r+\n", "\n", cleaned).replace("\r", "\n")


def kill_and_reap(pid):
    try:
        os.kill(pid, 9)
    except OSError:
        pass
    try:
        _, status = os.waitpid(pid, 0)
        return status
    except ChildProcessError:
        return None


def run_nxcli(args, timeout):
    binary = NXCLI if os.path.isfile(NXCLI) else shutil.which("nxcli")
    if not binary:
        return 127, "", "nxcli is not installed"
    env = os.environ.copy()
    env["TERM"] = "dumb"
    env["NXCLI_NO_COLOR"] = "1"
    pid, fd = pty.fork()
    if pid == 0:
        try:
            os.execve(binary, [binary, *args], env)
        except OSError:
            os._exit(127)
    output = bytearray()
    deadline = time.monotonic() + timeout
    status = None
    error = ""
    try:
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                status = kill_and_reap(pid)
                error = "timed out"
                break
            ready, _, _ = select.select([fd], [], [], remaining)
            if not ready:
                continue
            try:
                chunk = os.read(fd, 8192)
            except OSError:
                chunk = b""
            if not chunk:
                break
            output.extend(chunk)
            if len(output) > MAX_OUTPUT:
                status = kill_and_reap(pid)
                error = "nxcli output was too large"
                break
        if status is None:
            try:
                _, status = os.waitpid(pid, 0)
            except ChildProcessError:
                status = None
    finally:
        try:
            os.close(fd)
        except OSError:
            pass
    text = strip_term(bytes(output[:MAX_OUTPUT]).decode("utf-8", "replace"))
    if error == "timed out":
        return 124, text, error
    if error:
        return 1, text, error
    code = os.waitstatus_to_exitcode(status) if status is not None else 1
    return code, text, ""


def service_active():
    try:
        result = subprocess.run(
            ["systemctl", "is-active", "--quiet", SERVICE],
            check=False,
            timeout=3,
        )
        return result.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def tunnel_up():
    try:
        result = subprocess.run(
            ["ip", "-br", "link"],
            check=False,
            capture_output=True,
            text=True,
            timeout=3,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    for line in result.stdout.splitlines():
        name = line.split(None, 1)[0] if line.strip() else ""
        if name.startswith("snwl") or name.startswith("nx"):
            return "UP" in line.split()
    return False


def first_value(data, keys):
    if not isinstance(data, dict):
        return ""
    lowered = {str(key).lower(): value for key, value in data.items()}
    for key in keys:
        if key.lower() in lowered and lowered[key.lower()] not in (None, ""):
            return lowered[key.lower()]
    return ""


def walk_dicts(value, found):
    if isinstance(value, dict):
        found.append(value)
        for item in value.values():
            walk_dicts(item, found)
    elif isinstance(value, list):
        for item in value[:MAX_PROFILES]:
            walk_dicts(item, found)


def parse_json_status(payload):
    try:
        data = json.loads(payload)
    except json.JSONDecodeError:
        start = payload.find("{")
        end = payload.rfind("}")
        if start < 0 or end <= start:
            return None
        try:
            data = json.loads(payload[start : end + 1])
        except json.JSONDecodeError:
            return None
    dicts = []
    walk_dicts(data, dicts)
    connected = None
    info = {
        "connection": "",
        "server": "",
        "dnsSuffix": "",
        "virtualIp": "",
        "virtualIp6": "",
        "protocol": "",
        "dns": "",
        "routes": "",
        "routes6": "",
        "throughput": 0,
        "connectedSeconds": 0,
        "sentBytes": 0,
        "recvBytes": 0,
        "tunnelAll": False,
    }
    for item in dicts:
        flag = first_value(item, CONNECTED_KEYS)
        if isinstance(flag, bool):
            connected = flag if connected is None else (connected or flag)
        state = str(first_value(item, STATE_KEYS) or "").lower()
        if state:
            compact_state = state.replace("_", "").replace(" ", "")
            if any(token in compact_state for token in FAILED_STATE_TOKENS):
                connected = False if connected is None else connected
            elif any(token in compact_state for token in ("disconnect", "idle", "down", "logout")):
                connected = False if connected is None else connected
            elif any(token in compact_state for token in PENDING_STATE_TOKENS):
                connected = False if connected is None else connected
            elif any(token in compact_state for token in ("connect", "logonsuccess", "up", "online", "established")):
                connected = True
        name = clip(first_value(item, NAME_KEYS), 64)
        server = clip(first_value(item, SERVER_KEYS), 128)
        suffix = suffix_text(first_value(item, SUFFIX_KEYS))
        ip = clip(first_value(item, IP_KEYS), 64)
        ip6 = clip(first_value(item, ("ipv6",)), 80)
        proto = clip(first_value(item, PROTO_KEYS), 32)
        dns = clip(first_value(item, ("nameservers", "dns")), 128)
        routes = clip(first_value(item, ("routesv4", "routes")), 200)
        routes6 = clip(first_value(item, ("routesv6",)), 200)
        throughput = first_value(item, ("throughput",))
        seconds = first_value(item, SECONDS_KEYS)
        sent = first_value(item, SENT_KEYS)
        recv = first_value(item, RECV_KEYS)
        tunnel = first_value(item, ("tunnelall", "tunnelAll"))
        if name and not info["connection"]:
            info["connection"] = name
        if server and not info["server"]:
            info["server"] = server
        if suffix and not info["dnsSuffix"]:
            info["dnsSuffix"] = suffix
        if ip and not info["virtualIp"]:
            info["virtualIp"] = ip
        if ip6 and not info["virtualIp6"]:
            info["virtualIp6"] = ip6
        if proto and not info["protocol"]:
            info["protocol"] = proto
        if dns and not info["dns"]:
            info["dns"] = dns
        if routes and not info["routes"]:
            info["routes"] = routes
        if routes6 and not info["routes6"]:
            info["routes6"] = routes6
        if throughput not in ("", None) and not info["throughput"]:
            try:
                info["throughput"] = max(0, float(throughput))
            except (TypeError, ValueError):
                pass
        if seconds not in ("", None) and not info["connectedSeconds"]:
            try:
                info["connectedSeconds"] = max(0, int(float(seconds)))
            except (TypeError, ValueError):
                pass
        if sent not in ("", None) and not info["sentBytes"]:
            try:
                info["sentBytes"] = max(0, int(float(sent)))
            except (TypeError, ValueError):
                pass
        if recv not in ("", None) and not info["recvBytes"]:
            try:
                info["recvBytes"] = max(0, int(float(recv)))
            except (TypeError, ValueError):
                pass
        if isinstance(tunnel, bool):
            info["tunnelAll"] = tunnel
    if connected is None and (info["virtualIp"] or info["connectedSeconds"]):
        connected = True
    if connected is None:
        return None
    info["connected"] = bool(connected)
    return info


def parse_text_status(text):
    lowered = text.lower()
    info = {
        "connected": False,
        "connection": "",
        "server": "",
        "dnsSuffix": "",
        "virtualIp": "",
        "virtualIp6": "",
        "protocol": "",
        "dns": "",
        "routes": "",
        "routes6": "",
        "throughput": 0,
        "connectedSeconds": 0,
        "sentBytes": 0,
        "recvBytes": 0,
        "tunnelAll": False,
    }
    if "disconnected" in lowered or "not connected" in lowered:
        return info
    if "connected" in lowered:
        info["connected"] = True
    ip_match = re.search(r"\b(?:\d{1,3}\.){3}\d{1,3}\b", text)
    if ip_match:
        info["virtualIp"] = ip_match.group(0)
    suffix_match = re.search(r"DNS Suffix\s*:\s*(.+)", text, re.I)
    if suffix_match:
        info["dnsSuffix"] = suffix_text(suffix_match.group(1).strip())
        info["connected"] = True
    dns_match = re.search(r"^\s*DNS\s*:\s*(.+)$", text, re.I | re.M)
    if dns_match:
        info["dns"] = clip(dns_match.group(1), 128)
    routes_match = re.search(r"IPv4 Routes\s*:\s*(.+)", text, re.I)
    if routes_match:
        info["routes"] = clip(routes_match.group(1), 200)
    routes6_match = re.search(r"IPv6 Routes\s*:\s*(.+)", text, re.I)
    if routes6_match:
        info["routes6"] = clip(routes6_match.group(1), 200)
    proto_match = re.search(r"Protocol\s*:\s*(.+)", text, re.I)
    if proto_match:
        info["protocol"] = clip(proto_match.group(1), 32)
    server_match = re.search(r"Server\s*:\s*(.+)", text, re.I)
    if server_match:
        info["server"] = clip(server_match.group(1), 128)
    return info


def parse_status_output(text):
    stripped = text.strip()
    parsed = parse_json_status(stripped) if stripped else None
    if parsed is None:
        parsed = parse_text_status(stripped)
    return parsed


def profile_from_mapping(item):
    if not isinstance(item, dict):
        return None
    name = clip(first_value(item, NAME_KEYS + ("id",)), 64)
    if not name:
        return None
    server = clip(first_value(item, SERVER_KEYS), 128)
    port = first_value(item, ("port",))
    if server and port not in ("", None) and ":" not in server:
        server = clip(f"{server}:{port}", 128)
    return {
        "name": name,
        "server": server,
        "username": clip(first_value(item, ("username", "user")), 64),
        "domain": clip(first_value(item, ("domain", "domainname")), 64),
        "protocol": clip(first_value(item, PROTO_KEYS), 32),
        "clientCert": clip(first_value(item, ("clientcert", "clientCert")), 64),
        "domainType": clip(first_value(item, ("domaintype", "domainType")), 32),
        "safe": bool(SAFE_NAME.match(name)),
    }


def load_profiles_from_file(path=None):
    path = PROFILE_FILE if path is None else path
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError:
        return None
    if len(raw) > 262144:
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None
    items = []
    if isinstance(data, dict):
        for key in ("profiles", "connections", "Profiles"):
            if isinstance(data.get(key), list):
                items = data.get(key)
                break
    elif isinstance(data, list):
        items = data
    profiles = []
    for item in items[:MAX_PROFILES]:
        parsed = profile_from_mapping(item)
        if parsed:
            profiles.append(parsed)
    return profiles


def parse_connection_table(text):
    profiles = []
    for line in text.splitlines():
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if len(cells) < 3:
            continue
        if cells[0].upper() == "ID" or cells[1].upper() == "NAME":
            continue
        name = clip(cells[1], 64)
        if not name:
            continue
        profiles.append({
            "name": name,
            "server": clip(cells[2], 128),
            "username": "",
            "domain": "",
            "protocol": "",
            "safe": bool(SAFE_NAME.match(name)),
        })
        if len(profiles) >= MAX_PROFILES:
            break
    return profiles


def suffix_text(value):
    if isinstance(value, list):
        parts = [clip(item, 128) for item in value[:8] if str(item or "").strip()]
        return clip(", ".join(parts), 128)
    return clip(value, 128)


def keyring_attributes(name, username, server):
    return [
        "service", KEYRING_SERVICE,
        "profile", str(name or ""),
        "username", str(username or ""),
        "server", str(server or ""),
    ]


def profile_identity(name):
    for profile in load_profiles_from_file() or []:
        if profile.get("name") == name:
            return str(name), str(profile.get("username") or ""), str(profile.get("server") or "")
    return str(name or ""), "", ""


def run_secret_tool(args, stdin_text=None):
    if not os.path.isfile(SECRET_TOOL):
        return 1, ""
    try:
        proc = subprocess.run(
            [SECRET_TOOL, *args],
            input=None if stdin_text is None else stdin_text.encode("utf-8"),
            capture_output=True,
            timeout=KEYRING_TIMEOUT,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return 1, ""
    return proc.returncode, proc.stdout.decode("utf-8", "replace")


def lookup_password(name, username, server):
    if not SAFE_NAME.match(name or ""):
        return ""
    code, output = run_secret_tool(["lookup", *keyring_attributes(name, username, server)])
    if code != 0:
        return ""
    secret = output[:-1] if output.endswith("\n") else output
    if not secret or "\n" in secret or "\r" in secret or not SAFE_ANSWER.match(secret):
        return ""
    return secret


def password_saved(name, username, server):
    return lookup_password(name, username, server) != ""


def store_password(name, username, server, password):
    secret = str(password or "")
    if not SAFE_NAME.match(name or "") or not secret or "\n" in secret or "\r" in secret or not SAFE_ANSWER.match(secret):
        return False
    code, _ = run_secret_tool(
        ["store", "--label", "NetExtender " + name, *keyring_attributes(name, username, server)],
        secret,
    )
    return code == 0 and lookup_password(name, username, server) == secret


def clear_password(name, username, server):
    if not SAFE_NAME.match(name or ""):
        return False
    run_secret_tool(["clear", *keyring_attributes(name, username, server)])
    return lookup_password(name, username, server) == ""


def forget_password(name):
    if not SAFE_NAME.match(name or ""):
        return {"ok": False, "message": "Unsafe connection name"}
    identity = profile_identity(name)
    if not clear_password(*identity):
        return {"ok": False, "message": "Could not forget the saved password"}
    return {"ok": True, "message": "Saved password forgotten"}


def connection_password(payload):
    password = str((payload or {}).get("password") or "")
    if not password:
        return "", ""
    if "\n" in password or "\r" in password or not SAFE_ANSWER.match(password):
        return "", "Password contains unsupported characters"
    return password, ""


def save_connection_password(name, password):
    if not password:
        return ""
    # The key uses the saved profile, including host:port. The add form drops
    # the default 443, and a lookup with that shorter server would miss it.
    if not store_password(*profile_identity(name), password):
        return "The password could not be saved in the keyring"
    return ""


def normalized_server(value):
    text = str(value or "").strip()
    if not text:
        return ""
    host, port = split_server(text if ":" in text else f"{text}:443")
    if not host:
        return text.lower()
    return host.lower() if port == "443" else f"{host.lower()}:{port}"


def profile_matches(profile, cleaned):
    if not profile or profile.get("name") != cleaned.get("name"):
        return False
    if normalized_server(profile.get("server")) != normalized_server(cleaned.get("server")):
        return False
    if str(profile.get("username") or "") != str(cleaned.get("username") or ""):
        return False
    if str(profile.get("domain") or "").lower() != str(cleaned.get("domain") or "").lower():
        return False
    protocol = str(profile.get("protocol") or "").strip().lower()
    wanted = str(cleaned.get("protocol") or "").strip().lower()
    return (not protocol) or protocol == wanted


def retain_connection_password(name, previous, password):
    current = profile_identity(name)
    if password:
        if current != previous:
            clear_password(*previous)
        return save_connection_password(name, password)
    if current == previous:
        return ""
    secret = lookup_password(*previous)
    clear_password(*previous)
    if not secret:
        return ""
    if not store_password(*current, secret):
        return "The password could not be saved in the keyring"
    return ""


def password_rejected(text):
    lower = (text or "").lower()
    markers = (
        "invalid password",
        "incorrect password",
        "wrong password",
        "password is incorrect",
        "password incorrect",
        "password rejected",
        "invalid credentials",
        "invalid username or password",
    )
    return any(marker in lower for marker in markers)


def hide_pty_echo(fd):
    try:
        attrs = termios.tcgetattr(fd)
        attrs[3] = attrs[3] & ~termios.ECHO
        termios.tcsetattr(fd, termios.TCSANOW, attrs)
    except termios.error:
        pass


def redact_secret(text, secret):
    value = str(text or "")
    secret = str(secret or "")
    if secret:
        value = value.replace(secret, "<redacted>")
    return value


def load_profiles():
    from_file = load_profiles_from_file()
    if from_file is not None:
        return from_file
    code, output, _ = run_nxcli(["connection", "list"], STATUS_TIMEOUT)
    if code != 0 and not output.strip():
        return []
    return parse_connection_table(output)


def nxcli_binary():
    if os.path.isfile(NXCLI):
        return NXCLI
    return shutil.which("nxcli")


def parse_cli_version(text):
    match = CLI_VERSION.search(text or "")
    if not match:
        return ""
    return match.group(1)


def cli_version_mismatch(version):
    return bool(version) and version != TESTED_CLI_VERSION


def cli_version():
    binary = nxcli_binary()
    if not binary:
        return ""
    try:
        stamp = str(os.path.getmtime(binary))
    except OSError:
        stamp = ""
    try:
        cached = json.loads(CLI_VERSION_CACHE.read_text(encoding="utf-8"))
        if (
            isinstance(cached, dict)
            and cached.get("binary") == binary
            and cached.get("mtime") == stamp
            and parse_cli_version("Version " + str(cached.get("version") or "")) == cached.get("version")
        ):
            return str(cached.get("version") or "")
    except (OSError, json.JSONDecodeError):
        pass
    _code, output, error = run_nxcli(["version"], STATUS_TIMEOUT)
    version = parse_cli_version(output or error)
    if version:
        try:
            CLI_VERSION_CACHE.parent.mkdir(parents=True, exist_ok=True)
            CLI_VERSION_CACHE.write_text(
                json.dumps({"binary": binary, "mtime": stamp, "version": version}),
                encoding="utf-8",
            )
        except OSError:
            pass
    return version


def snapshot():
    installed = nxcli_binary() is not None
    service = False
    connected = False
    info = parse_text_status("")
    error = ""
    code = 0
    raw = ""
    run_error = ""
    if installed:
        service = service_active()
        if service:
            code, raw, run_error = run_nxcli(["status", "--format"], STATUS_TIMEOUT)
            if run_error and not raw:
                error = run_error
            elif "failed to set terminal" in raw.lower():
                error = "nxcli needs a terminal"
            elif "connect to nx service failed" in raw.lower():
                error = "NetExtender service is not reachable"
                service = False
            else:
                info = parse_status_output(raw)
                connected = bool(info.get("connected"))
                if code not in (0, 124) and not raw.strip():
                    error = clip(raw or f"nxcli exited {code}")
        else:
            error = "NetExtender service is stopped"
        if tunnel_up():
            connected = True
            info["connected"] = True
    profiles = load_profiles() if installed else []
    for profile in profiles:
        profile["passwordSaved"] = password_saved(
            str(profile.get("name") or ""),
            str(profile.get("username") or ""),
            str(profile.get("server") or ""),
        )
    if connected and not info.get("connection"):
        host = str(info.get("server") or "").split(":")[0].strip().lower()
        matches = []
        for profile in profiles:
            profile_host = str(profile.get("server") or "").split(":")[0].strip().lower()
            if host and profile_host == host:
                matches.append(profile)
        if len(matches) == 1:
            info["connection"] = matches[0].get("name") or ""
        elif len(profiles) == 1:
            info["connection"] = profiles[0].get("name") or ""
    dns_suffix = suffix_text(info.get("dnsSuffix")) if connected else ""
    version = cli_version() if installed else ""
    if not installed or not service or connected:
        login_state = "clear"
    else:
        login_state, _ = classify_login_status(code, raw, run_error)
    pending = login_state == "pending"
    return {
        "ok": error == "",
        "installed": installed,
        "service": service,
        "connected": connected,
        "pendingLogin": pending,
        "loginStatus": login_state,
        "cliVersion": version,
        "testedCliVersion": TESTED_CLI_VERSION,
        "cliVersionMismatch": cli_version_mismatch(version),
        "connection": clip(info.get("connection"), 64),
        "server": clip(info.get("server"), 128),
        "dnsSuffix": dns_suffix,
        "virtualIp": clip(info.get("virtualIp"), 64),
        "virtualIp6": clip(info.get("virtualIp6"), 80),
        "protocol": clip(info.get("protocol"), 32),
        "dns": clip(info.get("dns"), 128),
        "routes": clip(info.get("routes"), 200),
        "routes6": clip(info.get("routes6"), 200),
        "throughput": float(info.get("throughput") or 0),
        "connectedSeconds": int(info.get("connectedSeconds") or 0),
        "sentBytes": int(info.get("sentBytes") or 0),
        "recvBytes": int(info.get("recvBytes") or 0),
        "tunnelAll": bool(info.get("tunnelAll")),
        "profiles": profiles,
        "error": clip(error, 200),
    }


def disconnect():
    if pending_login():
        return {"ok": False, "message": "Another NetExtender login is already in progress"}
    if not session_connected():
        return {"ok": True, "message": "Disconnected"}
    code, output, error = run_nxcli(["disconnect"], DISCONNECT_TIMEOUT)
    text = clip(output or error, 200)
    ok = code == 0 and "fail" not in output.lower()
    return {"ok": ok, "message": text or ("Disconnected" if ok else "Disconnect failed")}


def valid_ipv4(value):
    if not IPV4.match(value or ""):
        return False
    return all(0 <= int(part) <= 255 for part in value.split("."))


def split_server(value):
    text = str(value or "").strip()
    if text.startswith("[") and "]" in text:
        return "", ""
    host, port = text, "443"
    if text.count(":") == 1:
        host, port = text.split(":", 1)
    if not port.isdigit() or not (1 <= int(port) <= 65535):
        return "", ""
    if IPV4.match(host or ""):
        return (host, port) if valid_ipv4(host) else ("", "")
    if HOSTNAME.match(host or ""):
        return host, port
    return "", ""


def validate_add(payload):
    if not isinstance(payload, dict):
        return None, "Connection details are missing"
    name = str(payload.get("name") or "").strip()
    username = str(payload.get("username") or "").strip()
    domain = str(payload.get("domain") or "").strip()
    protocol_key = str(payload.get("protocol") or "Auto").strip().lower()
    host, port = split_server(payload.get("server"))
    if not SAFE_NAME.match(name):
        return None, "Use a connection name with letters, numbers, dots, dashes, or underscores"
    if not host:
        return None, "Enter a server host name or IP address"
    if not SAFE_USER.match(username):
        return None, "Username contains unsupported characters"
    if not SAFE_DOMAIN.match(domain):
        return None, "Domain contains unsupported characters"
    if protocol_key not in PROTOCOLS:
        return None, "Protocol must be Auto, WireGuard, TLS, or DTLS"
    server = host if port == "443" else f"{host}:{port}"
    return {
        "name": name,
        "server": server,
        "username": username,
        "domain": domain,
        "protocol": PROTOCOLS[protocol_key],
    }, ""


def parse_domain_choices(text):
    choices = []
    seen = set()
    for match in DOMAIN_ROW.finditer(text or ""):
        choice_id = match.group(1)
        name = match.group(2).strip()
        if choice_id in seen or name.upper() == "NAME":
            continue
        seen.add(choice_id)
        choices.append({"id": choice_id, "name": name, "type": match.group(3).strip()})
    return choices


def choose_domain_id(choices, domain):
    if not choices:
        return None
    wanted = str(domain or "").strip().lower()
    if wanted:
        for choice in choices:
            if choice["name"].lower() == wanted:
                return choice["id"]
        return None
    for choice in choices:
        if choice["name"].lower() == "choose during login":
            return choice["id"]
    return choices[0]["id"]


def domain_choice_error(choices, domain):
    names = ", ".join(choice["name"] for choice in choices if choice["name"])
    wanted = str(domain or "").strip()
    if wanted:
        return clip(f"Domain {wanted} is not on the server. Available: {names}", 200)
    return clip(f"Select a domain. Available: {names}", 200)


def log_offset(path=None):
    path = SERVICE_LOG if path is None else path
    try:
        return path.stat().st_size
    except OSError:
        return 0


def log_since(offset, path=None, limit=MAX_OUTPUT):
    path = SERVICE_LOG if path is None else path
    try:
        with path.open("rb") as handle:
            handle.seek(max(0, int(offset or 0)))
            return handle.read(limit).decode("utf-8", "replace")
    except OSError:
        return ""


def certificate_untrusted(text, server, log_text=""):
    blob = f"{text or ''}\n{log_text or ''}".lower()
    markers = (
        "certificate warning",
        "x509:",
        "certificate is not",
        "untrusted certificate",
        "certificate is not trusted",
    )
    if not any(marker in blob for marker in markers):
        return False
    host = str(server or "").split(":")[0].strip().lower()
    if host and host in blob:
        return True
    return "certificate warning" in blob or "x509:" in blob


def profile_saved(name):
    profiles = load_profiles_from_file(PROFILE_FILE)
    if not profiles:
        return False
    return any(item.get("name") == name for item in profiles)


def delete_connection(name):
    if not SAFE_NAME.match(name or ""):
        return False
    run_nxcli(["connection", "del", name], DISCONNECT_TIMEOUT)
    return not profile_saved(name)


def add_args(cleaned):
    args = [
        "connection", "add", cleaned["name"],
        "-s", cleaned["server"],
        "-v", cleaned["protocol"],
    ]
    if cleaned["username"]:
        args.extend(["-u", cleaned["username"]])
    return args


def finish_add(text, name, server, existed, log_at, cert_warning=False, trusted_cert=False):
    lower = (text or "").lower()
    if "duplicated" in lower or "please input a new connection name" in lower or ("already" in lower and "exist" in lower):
        return {"ok": False, "message": "That connection name already exists"}
    saved_now = (not existed) and profile_saved(name)
    if "has been connected" in lower and "is added" not in lower and not saved_now:
        return {"ok": False, "message": "Disconnect NetExtender before adding a connection"}
    if "is added" in lower or (existed and "update a connection" in lower) or saved_now:
        result = {"ok": True, "message": "Connection updated" if existed else "Connection added"}
        if (not trusted_cert) and (cert_warning or certificate_untrusted(text, server, log_since(log_at))):
            result["warning"] = "The server certificate is not verified"
        return result
    if "invalid server address" in lower:
        return {"ok": False, "message": "Invalid server address"}
    if "invalid domain name" in lower:
        return {"ok": False, "message": "Domain contains unsupported characters"}
    if "please select a domain" in lower:
        return {"ok": False, "message": "The server asked for a domain and the save timed out"}
    if "do you want to proceed" in lower or certificate_untrusted(text, server, log_since(log_at)):
        return {"ok": False, "message": "The server certificate is not trusted"}
    return {"ok": False, "message": clip(text or "Could not add the connection", 200)}


def profile_domain(name):
    for profile in load_profiles_from_file() or []:
        if profile.get("name") == name:
            return str(profile.get("domain") or "")
    return ""


def run_nxcli_add(
    args,
    domain,
    timeout,
    name="",
    server="",
    existed=False,
    log_at=0,
    clear_domain=False,
    interactive=False,
):
    binary = NXCLI if os.path.isfile(NXCLI) else shutil.which("nxcli")
    if not binary:
        return {"ok": False, "message": "nxcli is not installed"}
    env = os.environ.copy()
    env["TERM"] = "dumb"
    env["NXCLI_NO_COLOR"] = "1"
    pid, fd = pty.fork()
    if pid == 0:
        try:
            os.execve(binary, [binary, *args], env)
        except OSError:
            os._exit(127)
    output = bytearray()
    deadline = time.monotonic() + timeout
    status = None
    answered_domain = False
    answered_username = False
    answered_save = False
    cleared_domain_step = not clear_domain
    menu_at = 0
    answered_edit_menu = False
    answered_confirm = False
    declined_cert = False
    trusted_cert = False
    cert_prompt_at = 0
    waiting_cert = False
    active_cert_prompt = None
    active_cert_allows_trust = False
    auto_viewed_cert = False
    cert_issue_line = ""
    oversized = False
    try:
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                kill_and_reap(pid)
                text = strip_term(bytes(output[:MAX_OUTPUT]).decode("utf-8", "replace"))
                return finish_add(
                    text or "timed out",
                    name,
                    server,
                    existed,
                    log_at,
                    cert_warning=declined_cert,
                    trusted_cert=trusted_cert,
                )
            watch = [fd, sys.stdin] if interactive else [fd]
            ready, _, _ = select.select(watch, [], [], min(0.25, remaining))
            if fd in ready:
                try:
                    chunk = os.read(fd, 8192)
                except OSError:
                    chunk = b""
                if not chunk:
                    break
                output.extend(chunk)
            text = strip_term(bytes(output[:MAX_OUTPUT]).decode("utf-8", "replace"))
            lower = text.lower()
            if interactive and sys.stdin in ready:
                line = sys.stdin.readline()
                if not line:
                    quit_nxcli(pid, fd, text)
                    return {"ok": False, "message": "Canceled"}
                try:
                    reply = json.loads(line)
                except json.JSONDecodeError:
                    reply = {}
                if not isinstance(reply, dict) or reply.get("cancel"):
                    quit_nxcli(pid, fd, text)
                    return {"ok": False, "message": "Canceled"}
                if waiting_cert:
                    answer = str(reply.get("answer") or "").strip()
                    if answer.lower() == "t" and not active_cert_allows_trust:
                        quit_nxcli(pid, fd, text)
                        return {"ok": False, "message": "The server certificate is not trusted"}
                    allowed = {
                        str(choice.get("id") or "").lower()
                        for choice in ((active_cert_prompt or {}).get("choices") or [])
                    }
                    if (not answer) or (allowed and answer.lower() not in allowed) or not SAFE_ANSWER.match(answer):
                        quit_nxcli(pid, fd, text)
                        return {"ok": False, "message": "Login answer contains unsupported characters"}
                    os.write(fd, (answer + "\n").encode("utf-8"))
                    cert_prompt_at = len(text)
                    waiting_cert = False
                    active_cert_prompt = None
                    active_cert_allows_trust = False
                    if answer.lower() == "q":
                        declined_cert = True
                    elif answer.lower() == "t":
                        trusted_cert = True
                    deadline = time.monotonic() + timeout
                    continue
            recent = lower[menu_at:]
            cert_recent = lower[cert_prompt_at:]
            if waiting_cert:
                pass
            elif "duplicated" in recent or "please input a new connection name" in recent:
                kill_and_reap(pid)
                return {"ok": False, "message": "That connection name already exists"}
            elif (not answered_domain) and (
                "please input domain name" in recent
                or "input domain name:" in recent
                or "input domain:" in recent
            ):
                os.write(fd, (domain + "\n").encode("utf-8"))
                answered_domain = True
            elif (not answered_domain) and "please select a domain" in recent:
                choices = parse_domain_choices(text[menu_at:])
                choice_id = choose_domain_id(choices, domain)
                if choice_id is None:
                    kill_and_reap(pid)
                    return {"ok": False, "message": domain_choice_error(choices, domain)}
                os.write(fd, (choice_id + "\n").encode("utf-8"))
                answered_domain = True
            elif (not answered_username) and "input username" in recent:
                os.write(fd, b"\n")
                answered_username = True
            elif otp_waiting(text):
                kill_and_reap(pid)
                return {"ok": False, "message": "NetExtender is still waiting for the verification code"}
            elif "do you want to proceed" in cert_recent and (interactive or not declined_cert):
                if interactive:
                    prompt_pos = cert_recent.rfind("do you want to proceed")
                    prompt_tail = cert_recent[prompt_pos:]
                    if "(" in prompt_tail and ")" not in prompt_tail:
                        pass
                    else:
                        prompt = classify_prompt(text[cert_prompt_at:])
                        if prompt and prompt.get("kind") == "choice" and prompt.get("choices"):
                            if is_cert_trust_prompt(prompt):
                                has_fp = detail_has_fingerprint(prompt.get("detail", ""))
                                if not cert_issue_line:
                                    cert_issue_line = extract_cert_issue_line(text[cert_prompt_at:])
                                if not has_fp:
                                    view_id = cert_view_choice(prompt)
                                    if view_id and not auto_viewed_cert:
                                        os.write(fd, (view_id + "\n").encode("utf-8"))
                                        cert_prompt_at = len(text)
                                        auto_viewed_cert = True
                                        deadline = time.monotonic() + timeout
                                        continue
                                if cert_issue_line and cert_issue_line.lower() not in str(prompt.get("detail") or "").lower():
                                    detail = str(prompt.get("detail") or "").strip()
                                    prompt = dict(prompt)
                                    prompt["detail"] = f"{cert_issue_line}\n{detail}" if detail else cert_issue_line
                                prompt, allows_trust = gate_cert_trust_prompt(prompt)
                                active_cert_allows_trust = allows_trust
                            else:
                                active_cert_allows_trust = False
                            emit(prompt)
                            waiting_cert = True
                            active_cert_prompt = prompt
                            deadline = time.monotonic() + LOGIN_TIMEOUT
                else:
                    # Never grant blanket persistent trust automatically;
                    # non-interactive callers decline and require explicit review.
                    os.write(fd, b"Q\n")
                    cert_prompt_at = len(text)
                    declined_cert = True
            elif (not answered_save) and "save this connection anyway" in lower:
                os.write(fd, b"Y\n")
                answered_save = True
            elif (not cleared_domain_step) and "what field do you want to edit" in lower:
                domain_opt = re.search(r"\[(\d+)\]\s*domain\b", lower)
                os.write(fd, f"{domain_opt.group(1) if domain_opt else '4'}\n".encode("utf-8"))
                cleared_domain_step = True
                menu_at = len(lower)
            elif cleared_domain_step and (not answered_edit_menu) and "what field do you want to edit" in recent:
                os.write(fd, b"Q\n")
                answered_edit_menu = True
            elif (not answered_confirm) and "is that ok" in lower:
                os.write(fd, b"y\n")
                answered_confirm = True
            waited = os.waitpid(pid, os.WNOHANG)
            if waited[0]:
                status = waited[1]
                break
            if len(output) > MAX_OUTPUT:
                kill_and_reap(pid)
                oversized = True
                break
        if status is None and not oversized:
            try:
                _, status = os.waitpid(pid, 0)
            except ChildProcessError:
                status = None
    finally:
        try:
            os.close(fd)
        except OSError:
            pass
    text = strip_term(bytes(output[:MAX_OUTPUT]).decode("utf-8", "replace"))
    if oversized and "is added" not in text.lower():
        return {"ok": False, "message": "nxcli output was too large"}
    return finish_add(
        text,
        name,
        server,
        existed,
        log_at,
        cert_warning=declined_cert,
        trusted_cert=trusted_cert,
    )


def add_connection(payload, interactive=False):
    cleaned, error = validate_add(payload)
    if error:
        return {"ok": False, "message": error}
    password, password_error = connection_password(payload)
    if password_error:
        return {"ok": False, "message": password_error}
    if pending_login():
        return {"ok": False, "message": "Another NetExtender login is already in progress"}
    if profile_saved(cleaned["name"]):
        return {"ok": False, "message": "That connection name already exists"}
    # nxcli ignores -d and then saves an empty domain. The interactive
    # prompt is what actually stores the domain on the profile.
    # Persistent certificate-trust overrides are omitted so TLS verification is
    # never bypassed blindly; when interactive, nxcli's own certificate prompt
    # is forwarded directly to the panel.
    result = run_nxcli_add(
        add_args(cleaned),
        cleaned["domain"],
        ADD_TIMEOUT,
        name=cleaned["name"],
        server=cleaned["server"],
        existed=False,
        log_at=log_offset(),
        interactive=interactive,
    )
    if result.get("ok"):
        warning = save_connection_password(cleaned["name"], password)
        if warning:
            result["warning"] = warning
    return result


def connected_banner(text):
    lower = (text or "").lower()
    return "has been connected" in lower or "connected!!!" in lower


def session_connected():
    return bool(snapshot().get("connected"))


def read_json_line():
    raw = sys.stdin.readline()
    if not raw.strip():
        return {}
    return json.loads(raw)


def parse_cert_table(text):
    certs = []
    for line in (text or "").splitlines():
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if len(cells) < 4 or cells[0].upper() == "ID":
            continue
        if not SAFE_CERT_ID.match(cells[0]):
            continue
        certs.append({
            "id": cells[0],
            "subject": clip(cells[1], 80),
            "issuer": clip(cells[2], 80),
            "expires": clip(cells[3], 40),
        })
        if len(certs) >= 16:
            break
    return certs


def list_certs():
    code, output, error = run_nxcli(["cert", "list"], STATUS_TIMEOUT)
    if error and not output:
        return {"ok": False, "message": error, "certs": []}
    return {"ok": code == 0 or "certificate" in output.lower(), "certs": parse_cert_table(output)}


def cert_path_ok(path):
    text = str(path or "")
    if not text or "\n" in text or "\x00" in text:
        return False
    candidate = Path(text)
    if not candidate.is_absolute() or not candidate.is_file():
        return False
    return candidate.suffix.lower() in (".p12", ".pfx")


def add_cert(payload):
    path = str((payload or {}).get("path") or "")
    password = str((payload or {}).get("password") or "")
    if not cert_path_ok(path):
        return {"ok": False, "message": "Choose a .p12 or .pfx certificate file"}
    if not SAFE_ANSWER.match(password):
        return {"ok": False, "message": "Certificate password contains unsupported characters"}
    # The password stays on the pseudo-terminal. It is not placed on the
    # nxcli command line, where other processes could read it.
    return drive_nxcli(
        ["cert", "add", path],
        lambda text: "Input the certficate password:" if "certficate password" in text.lower() or "certificate password" in text.lower() else "",
        password,
        20,
        success_tokens=("certificate", "added", "installed", "success"),
    )


def delete_cert(cert_id):
    if not SAFE_CERT_ID.match(cert_id or ""):
        return {"ok": False, "message": "Unknown certificate"}
    code, output, error = run_nxcli(["cert", "del", cert_id], DISCONNECT_TIMEOUT)
    if connected_banner(output) and "removed" not in output.lower() and "deleted" not in output.lower():
        return {"ok": False, "message": "Disconnect NetExtender before changing certificates"}
    ok = code == 0 and "fail" not in output.lower()
    return {"ok": ok, "message": clip(output or error or ("Certificate removed" if ok else "Could not remove the certificate"), 200)}


def load_settings():
    try:
        data = json.loads(SETTING_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        data = {}
    proxy = data.get("proxy") if isinstance(data.get("proxy"), dict) else {}
    return {
        "mtu": int(data.get("mtu") or 1420),
        "forceTls12Only": data.get("forceTls12Only") is True,
        "disableAutoUpgrade": data.get("disableAutoUpgrade") is True,
        "browser": clip(data.get("useBrowser") or "default", 32),
        "debugOn": data.get("debugOn") is True,
        "proxy": {
            "enabled": proxy.get("enabled") is True,
            "server": clip(proxy.get("server"), 128),
            "port": clip(proxy.get("port"), 8),
            "username": clip(proxy.get("username"), 64),
            "bypass": clip(proxy.get("bypass"), 128),
        },
    }


def manage_snapshot():
    settings = load_settings()
    if nxcli_binary() is None:
        return {"ok": True, "settings": settings, "certs": [], "log": []}
    certs = list_certs().get("certs") or []
    return {"ok": True, "settings": settings, "certs": certs, "log": recent_log()}


def recent_log(limit=40):
    lines = []
    paths = [SERVICE_LOG, USER_LOG_DIR / "ui.log"]
    for path in paths:
        try:
            raw = path.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        kept = []
        for line in raw:
            if not line.strip():
                continue
            low = line.lower()
            if any(token in low for token in ("password", "passwd", "token", "secret", "cookie")):
                kept.append("<redacted>")
            else:
                kept.append(clip(line, 180))
        lines.extend(kept[-limit:])
    return lines[-limit:]


def log_export_root():
    if LOG_EXPORT_ROOT is not None:
        return Path(LOG_EXPORT_ROOT)
    xdg_state = os.environ.get("XDG_STATE_HOME", "").strip()
    state_base = Path(xdg_state) if xdg_state and Path(xdg_state).is_absolute() else (Path.home() / ".local" / "state")
    return state_base / "io.github.gbordiga.nx-vpn-panel" / "logs"


def ensure_private_dir(path):
    target = Path(path)
    if not target.is_absolute():
        return False
    uid = os.getuid()
    base = target.parent.parent
    if base.is_symlink():
        return False
    if not base.exists():
        try:
            base.mkdir(parents=True, mode=0o700, exist_ok=True)
        except OSError:
            return False
    try:
        base_fd = os.open(base, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError:
        return False
    try:
        base_st = os.fstat(base_fd)
        if not stat.S_ISDIR(base_st.st_mode) or base_st.st_uid != uid:
            return False
    except OSError:
        return False
    finally:
        try:
            os.close(base_fd)
        except OSError:
            pass
    # Refuse symlinks on the target and its app-owned parent.
    for directory in (target.parent, target):
        if directory.is_symlink():
            return False
        if not directory.exists():
            try:
                os.mkdir(directory, 0o700)
            except FileExistsError:
                pass
            except OSError:
                return False
        try:
            fd = os.open(directory, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        except OSError:
            return False
        try:
            st = os.fstat(fd)
            if not stat.S_ISDIR(st.st_mode) or st.st_uid != uid:
                return False
            if stat.S_IMODE(st.st_mode) & 0o077:
                os.fchmod(fd, 0o700)
                st = os.fstat(fd)
                if stat.S_IMODE(st.st_mode) & 0o077:
                    return False
        except OSError:
            return False
        finally:
            try:
                os.close(fd)
            except OSError:
                pass
    return True


def export_logs():
    root = log_export_root()
    if not ensure_private_dir(root):
        return {"ok": False, "message": "Could not create the log export folder"}
    try:
        target = Path(tempfile.mkdtemp(prefix="export-", dir=str(root)))
        os.chmod(target, 0o700)
    except OSError:
        return {"ok": False, "message": "Could not create the log export folder"}
    code, output, error = run_nxcli(["log", "export", "-p", str(target)], 40)
    ok = code == 0 and "fail" not in output.lower()
    if not ok:
        try:
            target.rmdir()
        except OSError:
            pass
    return {
        "ok": ok,
        "message": clip(output or error or ("Logs exported" if ok else "Could not export logs"), 200),
        "path": str(target) if ok else "",
    }


def set_log_debug(enabled):
    code, output, error = run_nxcli(["log", "debug", "on" if enabled else "off"], STATUS_TIMEOUT)
    ok = code == 0 and "fail" not in output.lower()
    return {"ok": ok, "message": clip(output or error or ("Debug log updated" if ok else "Could not change the debug log"), 200)}


def delete_profile(name):
    if not SAFE_NAME.match(name or ""):
        return {"ok": False, "message": "Unsafe connection name"}
    if session_connected():
        return {"ok": False, "message": "Disconnect NetExtender before changing a connection"}
    if pending_login():
        return {"ok": False, "message": "Another NetExtender login is already in progress"}
    profiles = load_profiles_from_file(PROFILE_FILE)
    if profiles is not None and not any(item.get("name") == name for item in profiles):
        return {"ok": False, "message": "That connection does not exist"}
    identity = profile_identity(name)
    code, output, error = run_nxcli(["connection", "del", name], DISCONNECT_TIMEOUT)
    if connected_banner(output) and profile_saved(name):
        return {"ok": False, "message": "Disconnect NetExtender before changing a connection"}
    lower = (output or "").lower()
    ok = (not profile_saved(name)) and "no specified profile found" not in lower and "cannot find" not in lower
    if ok:
        clear_password(*identity)
    return {"ok": ok, "message": clip(output or error or ("Connection deleted" if ok else "Could not delete the connection"), 200)}


def edit_args(cleaned):
    return [
        "connection", "edit", cleaned["name"],
        "-s", cleaned["server"],
        "-v", cleaned["protocol"],
        "-u", cleaned["username"],
        "-d", cleaned["domain"],
    ]


def edit_connection(payload, interactive=False):
    cleaned, error = validate_add(payload)
    if error:
        return {"ok": False, "message": error}
    password, password_error = connection_password(payload)
    if password_error:
        return {"ok": False, "message": password_error}
    if session_connected():
        return {"ok": False, "message": "Disconnect NetExtender before changing a connection"}
    if pending_login():
        return {"ok": False, "message": "Another NetExtender login is already in progress"}
    if not profile_saved(cleaned["name"]):
        return {"ok": False, "message": "That connection does not exist"}
    previous = profile_identity(cleaned["name"])
    # Domain is answered interactively, same as add: -d alone is not reliable.
    result = run_nxcli_add(
        edit_args(cleaned),
        cleaned["domain"],
        ADD_TIMEOUT,
        name=cleaned["name"],
        server=cleaned["server"],
        existed=True,
        log_at=log_offset(),
        interactive=interactive,
    )
    updated = result if result.get("ok") else None
    message = str(result.get("message") or "")
    if updated is None and "Disconnect" in message:
        return result
    failed = (
        "failed" in message.lower()
        or "cancel edit" in message.lower()
        or "not trusted" in message.lower()
        or "canceled" in message.lower()
        or "already exists" in message.lower()
        or "duplicated" in message.lower()
    )
    if updated is None and not failed:
        profiles = load_profiles_from_file() or []
        for profile in profiles:
            if profile_matches(profile, cleaned):
                updated = {"ok": True, "message": "Connection updated"}
                break
    if updated is None:
        return {"ok": False, "message": message or "Could not update the connection"}
    if not cleaned["domain"] and profile_domain(cleaned["name"]):
        cleared = run_nxcli_add(
            ["connection", "edit", cleaned["name"]],
            "",
            ADD_TIMEOUT,
            name=cleaned["name"],
            server=cleaned["server"],
            existed=True,
            log_at=log_offset(),
            clear_domain=True,
            interactive=interactive,
        )
        if not cleared.get("ok"):
            return {"ok": False, "message": str(cleared.get("message") or "Could not update the connection")}
    warning = retain_connection_password(cleaned["name"], previous, password)
    if warning:
        updated["warning"] = warning
    return updated


def save_settings(payload):
    if session_connected():
        return {"ok": False, "message": "Disconnect NetExtender before changing settings"}
    try:
        mtu = int((payload or {}).get("mtu"))
    except (TypeError, ValueError):
        return {"ok": False, "message": "MTU must be a number from 1000 to 9000"}
    if mtu < 1000 or mtu > 9000:
        return {"ok": False, "message": "MTU must be a number from 1000 to 9000"}
    browser = str((payload or {}).get("browser") or "default").strip() or "default"
    if not re.match(r"^[A-Za-z0-9._ -]{1,32}$", browser):
        return {"ok": False, "message": "Browser name contains unsupported characters"}
    wanted = {
        "mtu": mtu,
        "forceTls12Only": (payload or {}).get("forceTls12Only") is True,
        "disableAutoUpgrade": (payload or {}).get("disableAutoUpgrade") is True,
        "browser": browser,
    }
    return drive_settings(wanted)


BROWSER_ALIASES = {
    "default": ("default", "default browser"),
    "default browser": ("default", "default browser"),
    "firefox": ("firefox",),
    "chrome": ("google chrome", "chrome"),
    "google chrome": ("google chrome", "chrome"),
    "brave": ("brave",),
    "edge": ("microsoft edge", "edge"),
    "microsoft edge": ("microsoft edge", "edge"),
    "opera": ("opera",),
}


def parse_browser_choices(text):
    choices = []
    seen = set()
    for line in (text or "").splitlines():
        if not line.startswith("|"):
            continue
        cells = [cell.strip() for cell in line.strip("|").split("|")]
        if len(cells) < 2 or not cells[0].isdigit() or cells[0] in seen:
            continue
        seen.add(cells[0])
        choices.append({"id": cells[0], "name": cells[1]})
    return choices


def browser_choice_id(table_text, wanted):
    target = str(wanted or "").strip().lower()
    if not target:
        return None
    choices = parse_browser_choices(table_text)
    if target.isdigit():
        for choice in choices:
            if choice["id"] == target:
                return choice["id"]
        return target if not choices else None
    names = BROWSER_ALIASES.get(target, (target,))
    for choice in choices:
        if choice["name"].lower() in names:
            return choice["id"]
    return None


def drive_settings(wanted):
    binary = NXCLI if os.path.isfile(NXCLI) else shutil.which("nxcli")
    if not binary:
        return {"ok": False, "message": "nxcli is not installed"}
    current = load_settings()
    pid, fd = pty.fork()
    if pid == 0:
        env = os.environ.copy()
        env["TERM"] = "dumb"
        env["NXCLI_NO_COLOR"] = "1"
        try:
            os.execve(binary, [binary, "settings", "edit"], env)
        except OSError:
            os._exit(127)
    output = bytearray()
    deadline = time.monotonic() + 40
    answered = set()
    answered_at = 0
    applied = {
        "mtu": current["mtu"],
        "forceTls12Only": current["forceTls12Only"],
        "disableAutoUpgrade": current["disableAutoUpgrade"],
        "browser": current["browser"],
    }
    try:
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                kill_and_reap(pid)
                return {"ok": False, "message": "Saving settings timed out"}
            ready, _, _ = select.select([fd], [], [], min(0.25, remaining))
            if ready:
                try:
                    chunk = os.read(fd, 8192)
                except OSError:
                    chunk = b""
                if not chunk:
                    break
                output.extend(chunk)
            text = strip_term(bytes(output[:MAX_OUTPUT]).decode("utf-8", "replace"))
            fresh = text[answered_at:] if answered_at <= len(text) else text
            lower = fresh.lower()
            if connected_banner(text) and "index of property" not in text.lower():
                kill_and_reap(pid)
                return {"ok": False, "message": "Disconnect NetExtender before changing settings"}
            reply = None
            key = None
            if "index of property" in lower and "menu" not in answered:
                if applied["mtu"] != wanted["mtu"]:
                    reply, key = "1\n", "menu"
                elif applied["forceTls12Only"] != wanted["forceTls12Only"]:
                    reply, key = "2\n", "menu"
                elif applied["disableAutoUpgrade"] != wanted["disableAutoUpgrade"]:
                    reply, key = "3\n", "menu"
                elif str(applied["browser"]) != str(wanted["browser"]):
                    reply, key = "4\n", "menu"
                else:
                    reply, key = "Q\n", "quit"
            elif "set the mtu value" in lower and "mtu" not in answered:
                reply, key = f"{wanted['mtu']}\n", "mtu"
            elif "force tls 1.2 only?" in lower and "tls" not in answered:
                reply, key = ("Y\n" if wanted["forceTls12Only"] else "N\n"), "tls"
            elif "disable auto upgrade?" in lower and "upgrade" not in answered:
                reply, key = ("Y\n" if wanted["disableAutoUpgrade"] else "N\n"), "upgrade"
            elif "choose the index of browser:" in lower and "browser" not in answered:
                browser_id = browser_choice_id(fresh, wanted["browser"])
                if browser_id is None:
                    kill_and_reap(pid)
                    return {"ok": False, "message": "Browser name contains unsupported characters"}
                reply, key = f"{browser_id}\n", "browser"
            elif "save?" in lower and "quit" in answered and "save" not in answered:
                reply, key = "y\n", "save"
            if reply is not None:
                os.write(fd, reply.encode("utf-8"))
                answered.add(key)
                answered_at = len(text)
                if key not in ("menu", "quit", "save"):
                    answered.discard("menu")
                    if key == "mtu":
                        applied["mtu"] = wanted["mtu"]
                    elif key == "tls":
                        applied["forceTls12Only"] = wanted["forceTls12Only"]
                    elif key == "upgrade":
                        applied["disableAutoUpgrade"] = wanted["disableAutoUpgrade"]
                    elif key == "browser":
                        applied["browser"] = wanted["browser"]
            waited = os.waitpid(pid, os.WNOHANG)
            if waited[0]:
                break
        if "quit" not in answered:
            try:
                os.waitpid(pid, 0)
            except ChildProcessError:
                pass
    finally:
        try:
            os.close(fd)
        except OSError:
            pass
    saved = load_settings()
    ok = settings_match(saved, wanted)
    return {"ok": ok, "message": "Settings saved" if ok else "Could not save settings", "settings": saved}


def settings_match(saved, wanted):
    return (
        saved.get("mtu") == wanted.get("mtu")
        and saved.get("forceTls12Only") is wanted.get("forceTls12Only")
        and saved.get("disableAutoUpgrade") is wanted.get("disableAutoUpgrade")
        and str(saved.get("browser") or "default") == str(wanted.get("browser") or "default")
    )


def save_proxy(payload):
    if session_connected():
        return {"ok": False, "message": "Disconnect NetExtender before changing the proxy"}
    enabled = (payload or {}).get("enabled") is True
    if not enabled:
        code, output, error = run_nxcli(["proxy", "disable", "--clean"], DISCONNECT_TIMEOUT)
        ok = code == 0 and not connected_banner(output)
        return {"ok": ok, "message": clip(output or error or ("Proxy disabled" if ok else "Could not disable the proxy"), 200)}
    server = str((payload or {}).get("server") or "").strip()
    username = str((payload or {}).get("username") or "").strip()
    password = str((payload or {}).get("password") or "")
    bypass = str((payload or {}).get("bypass") or "").strip()
    host, _port = split_server(server)
    if not server or ":" not in server or not host or not SAFE_ANSWER.match(server) or not SAFE_USER.match(username) or not SAFE_ANSWER.match(password) or not SAFE_ANSWER.match(bypass):
        return {"ok": False, "message": "Enter a proxy server as host:port"}
    args = ["proxy", "enable", "-s", server]
    if username:
        args.extend(["-u", username])
    if bypass:
        args.extend(["-b", bypass])
    if password:
        # Prefer the prompt over argv so the proxy password is not visible
        # in the process list.
        return drive_nxcli(
            args,
            lambda text: "password" if "password" in text.lower() else "",
            password,
            15,
            success_tokens=("proxy", "updated", "enabled"),
            require_answer=True,
            unanswered_message="nxcli did not prompt for the proxy password",
        )
    code, output, error = run_nxcli(args, DISCONNECT_TIMEOUT)
    ok = code == 0 and "fail" not in output.lower() and not connected_banner(output)
    return {"ok": ok, "message": clip(output or error or ("Proxy saved" if ok else "Could not save the proxy"), 200)}


def drive_nxcli(args, prompt_check, answer, timeout, success_tokens=(), require_answer=False, unanswered_message=""):
    binary = NXCLI if os.path.isfile(NXCLI) else shutil.which("nxcli")
    if not binary:
        return {"ok": False, "message": "nxcli is not installed"}
    pid, fd = pty.fork()
    if pid == 0:
        env = os.environ.copy()
        env["TERM"] = "dumb"
        env["NXCLI_NO_COLOR"] = "1"
        try:
            os.execve(binary, [binary, *args], env)
        except OSError:
            os._exit(127)
    hide_pty_echo(fd)
    output = bytearray()
    deadline = time.monotonic() + timeout
    answered = False
    status = None
    try:
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                kill_and_reap(pid)
                return {"ok": False, "message": "timed out"}
            ready, _, _ = select.select([fd], [], [], min(0.25, remaining))
            if ready:
                try:
                    chunk = os.read(fd, 4096)
                except OSError:
                    chunk = b""
                if not chunk:
                    break
                output.extend(chunk)
            text = strip_term(bytes(output[-4000:]).decode("utf-8", "replace"))
            if (not answered) and prompt_check(text):
                os.write(fd, (answer + "\n").encode("utf-8"))
                answered = True
            waited = os.waitpid(pid, os.WNOHANG)
            if waited[0]:
                status = waited[1]
                break
        if status is None:
            try:
                _, status = os.waitpid(pid, 0)
            except ChildProcessError:
                status = None
    finally:
        try:
            os.close(fd)
        except OSError:
            pass
    text = redact_secret(strip_term(bytes(output[:MAX_OUTPUT]).decode("utf-8", "replace")), answer)
    lower = text.lower()
    ok = "fail" not in lower and "invalid" not in lower and "error" not in lower
    if require_answer and not answered:
        return {"ok": False, "message": unanswered_message or "Command failed"}
    if success_tokens and not any(token in lower for token in success_tokens):
        ok = ok and answered
    return {"ok": ok, "message": clip(text or ("Done" if ok else "Command failed"), 200)}


CHOICE_PAIR = re.compile(r"[\(\[]?\s*([A-Za-z0-9])\s*:\s*([^,\)]+)")
BRACKET_CHOICE = re.compile(r"\[([A-Za-z])\]\s*([A-Za-z][A-Za-z ]*)")
QR_GLYPHS = ("█", "▀", "▄", "▌", "▐")


def parse_letter_choices(text):
    choices = []
    seen = set()
    for match in CHOICE_PAIR.finditer(text or ""):
        choice_id = match.group(1)
        label = clip(match.group(2), 40)
        if choice_id in seen or not label:
            continue
        seen.add(choice_id)
        choices.append({"id": choice_id, "label": label})
    for match in BRACKET_CHOICE.finditer(text or ""):
        letter = match.group(1)
        rest = match.group(2).strip()
        choice_id = letter.upper() if letter.islower() else letter
        label = clip((letter + rest) if letter.islower() else rest, 40)
        if choice_id in seen or not label:
            continue
        seen.add(choice_id)
        choices.append({"id": letter, "label": label})
    return choices


def looks_like_qr(text):
    blob = text or ""
    return sum(blob.count(glyph) for glyph in QR_GLYPHS) >= 24


def otp_waiting(text):
    lower = (text or "").lower()
    return "verification code" in lower or ("input passcode" in lower and "do you want to proceed" in lower)


def _json_login_state(payload):
    text = (payload or "").strip()
    if not text:
        return None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start < 0 or end <= start:
            return None
        try:
            data = json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            return None
    dicts = []
    walk_dicts(data, dicts)
    saw_clear = False
    saw_unknown_state = False
    for item in dicts:
        state = str(first_value(item, STATE_KEYS) or "").strip().lower()
        if not state:
            continue
        compact_state = state.replace("_", "").replace(" ", "")
        if any(token in compact_state for token in FAILED_STATE_TOKENS):
            saw_clear = True
        elif any(token in compact_state for token in ("disconnect", "idle", "down", "logout")):
            saw_clear = True
        elif any(token in compact_state for token in PENDING_STATE_TOKENS):
            return "pending"
        elif CLEAR_JSON_STATE_RE.match(state):
            saw_clear = True
        else:
            saw_unknown_state = True
    if saw_unknown_state:
        return "unknown"
    if saw_clear:
        return "clear"
    if parse_json_status(text) is not None:
        return "clear"
    return "unknown"


def status_has_pending_login(raw):
    compact = (raw or "").lower().replace("_", "").replace(" ", "")
    if "stateloggingfailed" in compact or "stateconnectingfailed" in compact or "stateotpfailed" in compact:
        return False
    if "needtotp" in compact or "statelogging" in compact:
        return True
    return _json_login_state(raw) == "pending"


def classify_login_status(code, raw, run_error=""):
    if status_has_pending_login(raw):
        return "pending", ""
    text = str(raw or "")
    lower = text.lower()
    err_lower = str(run_error or "").lower()
    if "nxcli is not installed" in err_lower or (code == 127 and not text.strip()):
        return "unknown", "nxcli is not installed"
    if "failed to set terminal" in lower:
        return "unknown", "nxcli needs a terminal"
    if "connect to nx service failed" in lower:
        return "unknown", "NetExtender service is not reachable"
    if run_error:
        if "output was too large" in err_lower:
            return "unknown", "nxcli output was too large"
        return "unknown", "Status error"
    if code != 0:
        return "unknown", "Status error"
    stripped = text.strip()
    if not stripped:
        return "unknown", "Status error"
    json_state = _json_login_state(stripped)
    if json_state == "pending":
        return "pending", ""
    if json_state == "clear":
        return "clear", ""
    if json_state == "unknown":
        return "unknown", "Status error"
    if STATUS_ERROR_RE.search(lower):
        return "unknown", "Status error"
    compact = lower.replace(" ", "")
    if CLEAR_TEXT_STATUS.search(lower) or CLEAR_COMPACT_STATUS.search(compact):
        return "clear", ""
    return "unknown", "Status error"


def login_status():
    code, raw, error = run_nxcli(["status"], STATUS_TIMEOUT)
    return classify_login_status(code, raw, error)


def pending_login():
    return login_status()[0] == "pending"


def pending_totp():
    return pending_login()


def wait_pid_exit(pid, timeout):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            waited = os.waitpid(pid, os.WNOHANG)
        except ChildProcessError:
            return True
        if waited[0]:
            return True
        time.sleep(0.05)
    return False


def quit_nxcli(pid, fd, text=""):
    if otp_waiting(text):
        try:
            os.write(fd, b"Q\n")
        except OSError:
            pass
        if wait_pid_exit(pid, 1.5):
            return
    try:
        os.write(fd, b"\x03")
    except OSError:
        pass
    if wait_pid_exit(pid, 2.0):
        return
    kill_and_reap(pid)


def cancel_pending_login():
    binary = nxcli_binary()
    if not binary:
        return {"ok": False, "message": "nxcli is not installed"}
    state, detail = login_status()
    if state == "clear":
        return {"ok": True, "message": "No pending login"}
    if state != "pending":
        return {"ok": False, "message": detail or "Status error"}
    env = os.environ.copy()
    env["TERM"] = "dumb"
    env["NXCLI_NO_COLOR"] = "1"
    pid, fd = pty.fork()
    if pid == 0:
        try:
            os.execve(binary, [binary, "connection", "list"], env)
        except OSError:
            os._exit(127)
    output = bytearray()
    started = time.monotonic()
    deadline = started + 5
    answered = False
    reaped = False
    try:
        while time.monotonic() < deadline:
            ready, _, _ = select.select([fd], [], [], 0.2)
            if ready:
                try:
                    chunk = os.read(fd, 4096)
                except OSError:
                    chunk = b""
                if not chunk:
                    break
                output.extend(chunk)
            text = strip_term(bytes(output).decode("utf-8", "replace"))
            if not answered:
                try:
                    if otp_waiting(text):
                        os.write(fd, b"Q\n")
                        answered = True
                    elif text and (classify_prompt(text) or time.monotonic() - started >= 0.6):
                        os.write(fd, b"\x03")
                        answered = True
                    elif time.monotonic() - started >= 1.5:
                        os.write(fd, b"\x03")
                        answered = True
                except OSError:
                    answered = True
            if os.waitpid(pid, os.WNOHANG)[0]:
                reaped = True
                break
        else:
            kill_and_reap(pid)
            reaped = True
    finally:
        if not reaped:
            if not wait_pid_exit(pid, 1.0):
                kill_and_reap(pid)
        try:
            os.close(fd)
        except OSError:
            pass
    state, _ = login_status()
    if state == "clear":
        return {"ok": True, "message": "Login canceled"}
    if state == "pending":
        return {"ok": False, "message": "Could not cancel the pending login"}
    return {"ok": False, "message": "Could not verify that the pending login ended"}


def passcode_menu_choice(prompt):
    if not prompt or prompt.get("kind") != "choice":
        return ""
    for choice in prompt.get("choices") or []:
        label = str(choice.get("label") or "").lower()
        if "input passcode" in label:
            return str(choice.get("id") or "")
    return ""


FINGERPRINT_KV_RE = re.compile(r"^\s*(sha[- ]?256|sha[- ]?1)\s*:\s*(.+)$", re.I | re.M)


def detail_has_fingerprint(text):
    for match in FINGERPRINT_KV_RE.finditer(str(text or "")):
        algo = re.sub(r"[- ]", "", match.group(1).lower())
        value = re.sub(r"[:\s]", "", match.group(2)).lower()
        if not value or not re.fullmatch(r"[0-9a-f]+", value):
            continue
        if algo == "sha256" and len(value) == 64:
            return True
        if algo == "sha1" and len(value) == 40:
            return True
    return False


def extract_cert_issue_line(text):
    for line in (text or "").splitlines():
        cleaned = line.strip()
        low = cleaned.lower()
        if low.startswith(("server certificate issue:", "certificate warning:")):
            return clip(cleaned, 200)
    return ""


def is_cert_trust_prompt(prompt):
    if not prompt or prompt.get("kind") != "choice":
        return False
    if "do you want to proceed" not in str(prompt.get("prompt") or "").lower():
        return False
    return any(
        "trust" in str(choice.get("label") or "").lower()
        or str(choice.get("id") or "").lower() == "t"
        for choice in (prompt.get("choices") or [])
    )


def cert_view_choice(prompt):
    if not is_cert_trust_prompt(prompt):
        return ""
    for choice in prompt.get("choices") or []:
        label = str(choice.get("label") or "").lower()
        if "view cert" in label or str(choice.get("id") or "").lower() == "v":
            return str(choice.get("id") or "")
    return ""


def gate_cert_trust_prompt(prompt):
    if not is_cert_trust_prompt(prompt):
        return prompt, False
    has_fp = detail_has_fingerprint(prompt.get("detail", ""))
    gated = dict(prompt)
    if has_fp:
        gated["choices"] = [
            choice
            for choice in (prompt.get("choices") or [])
            if str(choice.get("id") or "").lower() != "v"
            and "view cert" not in str(choice.get("label") or "").lower()
        ]
        return gated, True
    gated["choices"] = [
        choice
        for choice in (prompt.get("choices") or [])
        if str(choice.get("id") or "").lower() != "t"
        and "trust" not in str(choice.get("label") or "").lower()
    ]
    return gated, False


def extract_choice_detail(preceding_text, prompt_window):
    blob = (preceding_text or "").strip()
    lower = f"{blob}\n{prompt_window or ''}".lower()
    cert_markers = ("certificate", "issuer", "subject", "fingerprint", "sha256", "sha-256", "sha1", "valid", "x509", "self-signed")
    if not blob or not any(marker in lower for marker in cert_markers):
        return ""
    cert_start = blob.lower().rfind("certificate:")
    if cert_start >= 0:
        cert_lines = blob[cert_start:].splitlines()
        summary = []
        fingerprints = []
        issue_line = extract_cert_issue_line(blob[:cert_start])
        if issue_line:
            summary.append(issue_line)
        i = 0
        while i < len(cert_lines):
            text = cert_lines[i].strip()
            low = text.lower()
            if low.startswith(("subject:", "issuer:", "serial number:", "not before:", "not after")):
                summary.append(clip(text, 120))
            elif low.startswith(("sha256:", "sha-256:", "sha1:", "sha-1:")):
                parts = [text]
                while i + 1 < len(cert_lines):
                    nxt = cert_lines[i + 1].strip()
                    if nxt and re.match(r"^[0-9a-f]{2}(?::[0-9a-f]{2})+:?$", nxt, re.I):
                        parts.append(nxt)
                        i += 1
                    else:
                        break
                joined = re.sub(r":\s+", ":", "".join(parts[1:])) if len(parts) > 1 else ""
                line = (parts[0] + joined) if joined else parts[0]
                fingerprints.append(clip(re.sub(r"\s+", " ", line), 140))
            i += 1
        if summary or fingerprints:
            body = clip("\n".join(summary), 600)
            if fingerprints:
                return "\n".join([body, *fingerprints]) if body else "\n".join(fingerprints)
            return body
    kept = []
    for line in blob.splitlines():
        text = line.strip()
        if not text:
            continue
        low = text.lower()
        if any(token in low for token in ("password", "passwd", "token", "secret", "cookie")):
            continue
        kept.append(clip(text, 120))
    return clip("\n".join(kept[-10:]), 600)


def classify_prompt(text):
    source = text[-8000:]
    tail = source[-1500:]
    lower = tail.lower()
    candidates = []

    def add(marker, kind, secret=False):
        pos = lower.rfind(marker)
        if pos >= 0:
            candidates.append((pos, kind, secret, marker))

    add("confirm new password", "password", True)
    add("confirm new pin", "pin", True)
    add("old password", "password", True)
    add("new password", "password", True)
    add("new pin", "pin", True)
    add("user password", "password", True)
    add("input password", "password", True)
    add("password of", "password", True)
    add("password:", "password", True)
    add("input username", "username")
    add("please input domain name", "domain")
    add("input domain name", "domain")
    add("input domain:", "domain")
    add("input the passcode", "passcode", True)
    add("backup code", "passcode", True)
    add("please input pin", "pin", True)
    add("smart card authentication pin", "pin", True)
    add("smart card pin", "pin", True)
    add("please select a client cert id", "cert")
    add("select a client certificate id", "cert")
    add("please select a domain", "domainChoice")
    add("select otp method", "choice")
    add("change now?", "choice")
    add("do you want to proceed", "choice")
    add("is that ok", "choice")
    if not candidates:
        return None
    candidates.sort(key=lambda item: item[0])
    pos, kind, secret, marker = candidates[-1]
    choices = []
    detail = ""
    if kind == "choice":
        window = tail[pos:pos + 220]
        choices = parse_letter_choices(window)
        tail_offset = len(source) - len(tail)
        detail = extract_choice_detail(source[:tail_offset + pos], window)
        if not choices and "is that ok" in marker:
            choices = [
                {"id": "y", "label": "Yes"},
                {"id": "n", "label": "No"},
                {"id": "e", "label": "Exit"},
            ]
    elif kind == "domainChoice":
        choices = [{"id": item["id"], "label": item["name"]} for item in parse_domain_choices(text)]
    elif kind == "cert":
        choices = [{"id": item["id"], "label": item["subject"] or item["id"]} for item in parse_cert_table(text)]
        if not choices:
            choices = [{"id": "-1", "label": "Quit"}]
    return {
        "event": "prompt",
        "kind": kind,
        "secret": secret,
        "prompt": marker,
        "detail": detail,
        "choices": choices,
        "saveable": kind == "password" and marker in LOGIN_PASSWORD_MARKERS and not any(
            token in lower[max(0, pos - 24):pos + len(marker)]
            for token in ("old password", "new password", "confirm new password")
        ),
    }


def login_failed(text):
    lower = (text or "").lower()
    markers = (
        "login failed",
        "authentication failed",
        "logon canceled",
        "user canceled",
        "auth failed",
        "unable to connect",
        "epc failed",
        "endpoint security",
        "logon failed",
    )
    return any(marker in lower for marker in markers)


def connect_session(name):
    if not SAFE_NAME.match(name or ""):
        emit({"event": "done", "ok": False, "message": "Unsafe connection name"})
        return 2
    if session_connected():
        emit({"event": "done", "ok": False, "message": "Disconnect NetExtender before starting another connection"})
        return 2
    if pending_login():
        emit({"event": "done", "ok": False, "message": "Another NetExtender login is already in progress"})
        return 2
    binary = NXCLI if os.path.isfile(NXCLI) else shutil.which("nxcli")
    if not binary:
        emit({"event": "done", "ok": False, "message": "nxcli is not installed"})
        return 2
    pid, fd = pty.fork()
    if pid == 0:
        env = os.environ.copy()
        env["TERM"] = "dumb"
        env["NXCLI_NO_COLOR"] = "1"
        try:
            os.execve(binary, [binary, "connect", name], env)
        except OSError:
            os._exit(127)
    hide_pty_echo(fd)
    output = bytearray()

    def stop(_signum=None, _frame=None):
        current = strip_term(bytes(output).decode("utf-8", "replace"))
        quit_nxcli(pid, fd, current)
        raise SystemExit(1)

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    deadline = time.monotonic() + LOGIN_TIMEOUT
    last_prompt = ""
    answered_at = 0
    browser_notice = False
    qr_notice = False
    notice_shown = False
    identity = profile_identity(name)
    used_saved = False
    password_was_rejected = False
    emit({"event": "status", "message": "Connecting"})
    try:
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                current = strip_term(bytes(output).decode("utf-8", "replace"))
                quit_nxcli(pid, fd, current)
                emit({"event": "done", "ok": False, "message": "Login timed out"})
                return 2
            ready, _, _ = select.select([fd, sys.stdin], [], [], min(0.25, remaining))
            if fd in ready:
                try:
                    chunk = os.read(fd, 8192)
                except OSError:
                    chunk = b""
                if not chunk:
                    break
                output.extend(chunk)
                if len(output) > MAX_OUTPUT:
                    output = output[-MAX_OUTPUT:]
            text = strip_term(bytes(output).decode("utf-8", "replace"))
            prompt = classify_prompt(text[answered_at:])
            if prompt and prompt["prompt"] != last_prompt and prompt["kind"] != "status":
                if used_saved and prompt.get("kind") == "password" and prompt.get("saveable"):
                    password_was_rejected = True
                saved = ""
                if prompt.get("saveable") and not used_saved:
                    saved = lookup_password(*identity)
                if saved:
                    used_saved = True
                    os.write(fd, (saved + "\n").encode("utf-8"))
                    answered_at = len(text)
                    last_prompt = ""
                    deadline = time.monotonic() + LOGIN_TIMEOUT
                else:
                    auto = passcode_menu_choice(prompt)
                    if auto:
                        # The OTP menu only asks whether to type the code.
                        # Choose that and wait for the passcode prompt.
                        os.write(fd, (auto + "\n").encode("utf-8"))
                        answered_at = len(text)
                        last_prompt = ""
                        deadline = time.monotonic() + LOGIN_TIMEOUT
                    else:
                        last_prompt = prompt["prompt"]
                        emit(prompt)
                        deadline = time.monotonic() + LOGIN_TIMEOUT
            elif (not browser_notice) and ("saml" in text.lower() or "open browser" in text.lower() or "opening browser" in text.lower()) and not prompt:
                browser_notice = True
                emit({"event": "info", "kind": "browser", "message": "Complete sign-in in the browser"})
            elif (not qr_notice) and looks_like_qr(text[answered_at:]) and not prompt:
                qr_notice = True
                emit({"event": "info", "kind": "qr", "message": "Scan the QR code, then enter the passcode"})
            elif (not notice_shown) and "connect notice" in text.lower() and not prompt:
                notice_shown = True
                emit({"event": "info", "kind": "notice", "message": "Review the connection notice"})
            if sys.stdin in ready:
                line = sys.stdin.readline()
                if not line:
                    quit_nxcli(pid, fd, text)
                    emit({"event": "done", "ok": False, "message": "Login canceled"})
                    return 2
                try:
                    payload = json.loads(line)
                except json.JSONDecodeError:
                    payload = {"cancel": True}
                if payload.get("cancel"):
                    quit_nxcli(pid, fd, text)
                    emit({"event": "done", "ok": False, "message": "Login canceled"})
                    return 2
                answer = str(payload.get("answer") or "")
                if not SAFE_ANSWER.match(answer):
                    quit_nxcli(pid, fd, text)
                    emit({"event": "done", "ok": False, "message": "Login answer contains unsupported characters"})
                    return 2
                os.write(fd, (answer + "\n").encode("utf-8"))
                answered_at = len(text)
                last_prompt = ""
                deadline = time.monotonic() + LOGIN_TIMEOUT
            waited = os.waitpid(pid, os.WNOHANG)
            if waited[0]:
                break
        try:
            _, status = os.waitpid(pid, 0)
        except ChildProcessError:
            status = None
    finally:
        try:
            os.close(fd)
        except OSError:
            pass
    text = strip_term(bytes(output[-MAX_OUTPUT:]).decode("utf-8", "replace"))
    ok = (connected_banner(text) or session_connected()) and not login_failed(text)
    message = "Connected" if ok else clip(text.strip().splitlines()[-1] if text.strip() else "Login failed", 200)
    if login_failed(text):
        ok = False
        message = "Login failed"
    if used_saved and not ok and (password_was_rejected or password_rejected(text)):
        clear_password(*identity)
        message = "The saved password was rejected"
    emit({"event": "done", "ok": ok, "message": message})
    return 0 if ok else 2


def emit(payload):
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main(argv):
    command = argv[1] if len(argv) > 1 else "status"
    if command == "status":
        emit(snapshot())
        return 0
    if command == "disconnect":
        result = disconnect()
        emit(result)
        return 0 if result.get("ok") else 2
    if command == "cancel-login":
        result = cancel_pending_login()
        emit(result)
        return 0 if result.get("ok") else 2
    if command in ("connect", "connect-session"):
        name = argv[2] if len(argv) > 2 else ""
        return connect_session(name)
    if command == "manage":
        emit(manage_snapshot())
        return 0
    if command == "delete":
        name = argv[2] if len(argv) > 2 else ""
        result = delete_profile(name)
        emit(result)
        return 0 if result.get("ok") else 2
    if command == "forget-password":
        name = argv[2] if len(argv) > 2 else ""
        result = forget_password(name)
        emit(result)
        return 0 if result.get("ok") else 2
    if command == "cert-del":
        result = delete_cert(argv[2] if len(argv) > 2 else "")
        emit(result)
        return 0 if result.get("ok") else 2
    if command == "log-export":
        result = export_logs()
        emit(result)
        return 0 if result.get("ok") else 2
    if command == "log-debug":
        result = set_log_debug((argv[2] if len(argv) > 2 else "") == "on")
        emit(result)
        return 0 if result.get("ok") else 2
    if command in ("add-session", "edit-session"):
        try:
            payload = read_json_line()
        except json.JSONDecodeError:
            emit({"event": "done", "ok": False, "message": "Connection details are not valid JSON"})
            return 2
        if command == "add-session":
            result = add_connection(payload, interactive=True)
        else:
            result = edit_connection(payload, interactive=True)
        emit({"event": "done", **result})
        return 0 if result.get("ok") else 2
    if command in ("add", "edit", "cert-add", "settings", "proxy"):
        try:
            # One line is enough. Reading a fixed block waits for EOF, and the
            # bar keeps the helper's stdin open after writing the payload.
            payload = read_json_line()
        except json.JSONDecodeError:
            emit({"ok": False, "message": "Connection details are not valid JSON"})
            return 2
        if command == "add":
            result = add_connection(payload)
        elif command == "edit":
            result = edit_connection(payload)
        elif command == "cert-add":
            result = add_cert(payload)
        elif command == "settings":
            result = save_settings(payload)
        else:
            result = save_proxy(payload)
        emit(result)
        return 0 if result.get("ok") else 2
    emit({"ok": False, "message": "Unknown command"})
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
