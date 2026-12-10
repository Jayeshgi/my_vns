"""Start the Windows development backend and Expo Go from the repository root."""

import ipaddress
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener

from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.core.config import settings

MOBILE = ROOT / "frontend" / "mobile"
LOCAL = Path(os.environ["LOCALAPPDATA"]) / "vns"
HTTP = build_opener(ProxyHandler({}))
LOOPBACK = {"127.0.0.1", "localhost", "::1"}


def listen_address():
    address = os.getenv("VNS_LAN_HOST")
    if not address:
        command = (
            "Get-NetIPConfiguration | Where-Object { $_.IPv4DefaultGateway -and "
            "$_.NetAdapter.Status -eq 'Up' -and $_.NetAdapter.NdisPhysicalMedium -in 1,9 } | "
            "ForEach-Object { $_.IPv4Address.IPAddress }"
        )
        output = subprocess.check_output(
            ["powershell.exe", "-NoProfile", "-Command", command],
            text=True,
            timeout=20,
        )
        candidates = list(dict.fromkeys(output.split()))
        if len(candidates) != 1:
            raise RuntimeError(
                "Connect to trusted Wi-Fi or set VNS_LAN_HOST to this PC's Wi-Fi IPv4 address."
            )
        address = candidates[0]
    ip = ipaddress.IPv4Address(address)
    if not ip.is_private or ip.is_loopback or ip.is_unspecified or ip.is_link_local:
        raise RuntimeError("VNS_LAN_HOST must be this PC's private Wi-Fi IPv4 address.")
    return str(ip)


def port_open(host, port):
    try:
        with socket.create_connection((host, port), timeout=0.5):
            return True
    except OSError:
        return False


def wait_for(description, ready, process=None, seconds=25):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if ready():
            return
        if process and process.poll() is not None:
            break
        time.sleep(0.4)
    raise RuntimeError(f"{description} did not start. Check the logs in {LOCAL}.")


def start_local_data_services():
    postgres = make_url(settings.database_url)
    redis = urlsplit(settings.redis_url)
    pg_port = postgres.port or 5432
    redis_port = redis.port or 6379
    if not port_open(postgres.host, pg_port):
        pg_ctl = (
            Path(os.environ["ProgramFiles"])
            / "PostgreSQL"
            / "17"
            / "bin"
            / "pg_ctl.exe"
        )
        data = LOCAL / "pgdata"
        if (
            postgres.host not in LOOPBACK
            or pg_port != 5433
            or not pg_ctl.is_file()
            or not (data / "PG_VERSION").is_file()
        ):
            raise RuntimeError(
                "Start the PostgreSQL instance configured in the backend .env."
            )
        subprocess.run(
            [
                str(pg_ctl),
                "-D",
                str(data),
                "-l",
                str(LOCAL / "postgres.log"),
                "-o",
                f"-h 127.0.0.1 -p {pg_port}",
                "-w",
                "-t",
                "20",
                "start",
            ],
            check=True,
        )
    if not port_open(redis.hostname, redis_port):
        servers = sorted((LOCAL / "redis").rglob("redis-server.exe"))
        if redis.hostname not in LOOPBACK or redis_port != 6379 or len(servers) != 1:
            raise RuntimeError(
                "Start the Redis instance configured in the backend .env."
            )
        with (LOCAL / "redis.stderr.log").open("ab") as log:
            process = subprocess.Popen(
                [
                    str(servers[0]),
                    "--bind",
                    "127.0.0.1",
                    "--port",
                    str(redis_port),
                    "--save",
                    "",
                    "--appendonly",
                    "no",
                ],
                cwd=LOCAL,
                stdout=log,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.DETACHED_PROCESS
                | subprocess.CREATE_NEW_PROCESS_GROUP,
            )
        wait_for("Redis", lambda: port_open(redis.hostname, redis_port), process)


def api_ready(origin):
    try:
        with HTTP.open(origin + "/api/v1/plans", timeout=2) as response:
            plans = json.load(response)
        if not isinstance(plans, list):
            return False
        with HTTP.open(origin + "/registration?number=MH05AZ0425", timeout=2):
            return False
    except HTTPError as exc:
        return exc.code in (401, 403) and "/registration?" in exc.url
    except (OSError, ValueError, URLError):
        return False


def vns_metro_running(host):
    try:
        request = Request(
            f"http://{host}:8081/",
            headers={
                "Accept": "application/expo+json",
                "expo-platform": "ios",
            },
        )
        with HTTP.open(request, timeout=3) as response:
            manifest = json.load(response)
        config = json.loads((MOBILE / "app.json").read_text(encoding="utf-8"))["expo"]
        return manifest["extra"]["expoClient"]["slug"] == config["slug"]
    except (OSError, ValueError, KeyError, URLError):
        return False


def stop_child(process):
    if not process or process.poll() is not None:
        return
    try:
        process.send_signal(signal.CTRL_BREAK_EVENT)
        process.wait(timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        process.terminate()
        process.wait(timeout=5)


def main():
    host = listen_address()
    node = shutil.which("node.exe")
    cli = MOBILE / "node_modules" / "expo" / "bin" / "cli"
    if not node or not cli.is_file():
        raise RuntimeError(
            "Install Node.js and run npm ci from mobile once before starting Expo."
        )
    LOCAL.mkdir(parents=True, exist_ok=True)
    start_local_data_services()

    origin = f"http://{host}:8765"
    api_process = None
    try:
        if not api_ready(origin):
            if port_open(host, 8765):
                raise RuntimeError("Port 8765 is already in use by another server.")
            with (LOCAL / "phone-otp.log").open("ab") as log:
                api_process = subprocess.Popen(
                    [
                        sys.executable,
                        "-m",
                        "uvicorn",
                        "mobile_api:app",
                        "--app-dir",
                        "plate_recognition",
                        "--host",
                        "0.0.0.0",
                        "--port",
                        "8765",
                        "--no-access-log",
                        "--no-proxy-headers",
                    ],
                    env=dict(os.environ, DEV_WEB_ORIGINS=json.dumps([f"http://{host}:8081", "http://localhost:8081", "http://127.0.0.1:8081"])),
                    cwd=ROOT,
                    stdout=log,
                    stderr=subprocess.STDOUT,
                    creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
                )
            wait_for("VNS backend", lambda: api_ready(origin), api_process)

        print(f"VNS phone backend: {origin}", flush=True)
        print(f"Mock phone recovery log: {LOCAL / 'phone-otp.log'}", flush=True)
        if port_open(host, 8081) or port_open("127.0.0.1", 8081):
            if not vns_metro_running(host):
                raise RuntimeError(
                    "Port 8081 is occupied. Close the other Metro or development server."
                )
            print(f"VNS Metro is already running at exp://{host}:8081.", flush=True)
            if api_process:
                print(
                    "Keep this window open for the backend. Ctrl+C stops it.",
                    flush=True,
                )
                api_process.wait()
            return

        env = dict(
            os.environ,
            EXPO_PUBLIC_SCANNER_URL=origin,
            EXPO_PUBLIC_LOCAL_API_PORT="8765",
            REACT_NATIVE_PACKAGER_HOSTNAME=host,
        )
        print(
            f"PC: http://localhost:8081 | Android development app: http://{host}:8081. Ctrl+C stops this session.",
            flush=True,
        )
        result = subprocess.run(
            [node, str(cli), "start", "--dev-client", "--lan", "--port", "8081"],
            cwd=MOBILE,
            env=env,
        )
        if result.returncode:
            raise RuntimeError(f"Expo exited with code {result.returncode}.")
    finally:
        stop_child(api_process)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as error:
        print(f"VNS startup failed: {error}", file=sys.stderr)
        sys.exit(1)
