"""Entry point of the single-process app: `python -m jobportal [run|migrate|coverage]`.

run (default): one process, one asyncio loop. The scheduler, the AI worker and the dashboard (uvicorn) all live
in it; the dashboard listens on 127.0.0.1 only.

  * Single instance: the listening socket is bound first. A second start cannot bind it, finds the first one
    answering and just opens the dashboard.
  * data/jobportal.pid holds the process id (used by stop.bat). data/stop.request is a file stop.bat creates to
    ask for a graceful stop (a hidden Windows process cannot receive Ctrl+C). Ctrl+C and SIGTERM work too.
  * No loop.add_signal_handler (not available on Windows): plain signal.signal handlers that hand over to the
    loop with call_soon_threadsafe.
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import logging
import os
import signal
import socket
import sys
import threading
import traceback
import urllib.request
import webbrowser
from collections.abc import Sequence
from datetime import timedelta
from pathlib import Path

from jobportal.config import AppConfig, load_config, project_root
from jobportal.logging_setup import collect_secrets, key_env_names, setup_logging

log = logging.getLogger("jobportal")

PID_FILE = "jobportal.pid"
STOP_FILE = "stop.request"
STOP_POLL_S = 1.0
SHUTDOWN_GRACE_S = 25.0
PAGE_MARKER = 'data-page="feed"'      # present in the dashboard's index.html: tells "our app" from another program


# --------------------------------------------------------------------------- small helpers

def _data_dir(cfg: AppConfig) -> Path:
    return cfg.db_path.parent


def pid_alive(pid: int) -> bool:
    """Is a process with this id running? (os.kill(pid, 0) is NOT safe on Windows: it would terminate it.)"""
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = wintypes.HANDLE
        handle = kernel32.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = wintypes.DWORD()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return False
            return code.value == 259                              # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def read_pid(path: Path) -> int | None:
    try:
        return int(path.read_text(encoding="ascii").strip())
    except (OSError, ValueError):
        return None


def bind_listener(host: str, port: int) -> socket.socket:
    """Bind and listen. Raises OSError when the port is taken (that is the single-instance guard)."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if os.name == "nt":
            # Without this, Windows may let a second process share the port.
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        else:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1" if host == "localhost" else host, port))
        sock.listen(2048)
        sock.setblocking(False)
    except BaseException:
        sock.close()
        raise
    return sock


def dashboard_url(cfg: AppConfig) -> str:
    return f"http://127.0.0.1:{cfg.port}/"


def probe_dashboard(url: str, timeout: float = 4.0) -> bool:
    """True when `url` answers with this app's dashboard page."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))     # never through a proxy
    try:
        with opener.open(url, timeout=timeout) as resp:
            body = resp.read(8192).decode("utf-8", errors="replace")
        return PAGE_MARKER in body
    except Exception:  # noqa: BLE001 - any failure means "not answering as our dashboard"
        return False


def open_browser(url: str) -> None:
    try:
        webbrowser.open(url)
    except Exception:  # noqa: BLE001
        log.warning("could not open the browser; open %s yourself", url)


def _say(message: str) -> None:
    """Console message that survives pythonw (no stdout) and legacy Windows code pages."""
    if sys.stdout is not None:
        with contextlib.suppress(Exception):
            print(message)


# --------------------------------------------------------------------------- run

def _make_server(app: object, cfg: AppConfig):  # noqa: ANN202
    import uvicorn

    class QuietServer(uvicorn.Server):
        """uvicorn must not install its own signal handlers (it re-raises the signal after shutdown, which
        would cut our own cleanup short). We stop it through should_exit."""

        def install_signal_handlers(self) -> None:      # uvicorn < 0.29
            return None

        @contextlib.contextmanager
        def capture_signals(self):                      # type: ignore[no-untyped-def]  # uvicorn >= 0.29
            yield

    config = uvicorn.Config(app, host=cfg.host, port=cfg.port, log_config=None, access_log=False,
                            loop="asyncio", http="h11", ws="none", lifespan="off",
                            timeout_graceful_shutdown=5)
    return QuietServer(config)


async def _serve(cfg: AppConfig, sock: socket.socket, do_open_browser: bool) -> int:
    from jobportal.pipeline.cycle import AppRuntime, run_cycle
    from jobportal.pipeline.scheduler import Scheduler
    from jobportal.web.app import create_app
    from jobportal.web.wiring import build_deps

    loop = asyncio.get_running_loop()
    stop = asyncio.Event()

    def request_stop(reason: str) -> None:
        def _set() -> None:
            if not stop.is_set():
                log.info("stopping: %s", reason)
                stop.set()
        with contextlib.suppress(RuntimeError):          # loop already closed
            loop.call_soon_threadsafe(_set)

    if threading.current_thread() is threading.main_thread():
        for name in ("SIGINT", "SIGTERM", "SIGBREAK"):   # SIGBREAK exists on Windows only
            sig = getattr(signal, name, None)
            if sig is not None:
                with contextlib.suppress(ValueError, OSError):
                    signal.signal(sig, lambda signum, frame, _n=name: request_stop(_n))

    data_dir = _data_dir(cfg)
    pid_path, stop_path = data_dir / PID_FILE, data_dir / STOP_FILE
    runtime: AppRuntime | None = None
    scheduler: Scheduler | None = None
    server = None
    server_task: asyncio.Task[None] | None = None
    watcher: asyncio.Task[None] | None = None
    exit_code = 0
    try:
        with contextlib.suppress(OSError):
            stop_path.unlink()                           # a stale request from an earlier stop.bat
        pid_path.write_text(str(os.getpid()), encoding="ascii")

        runtime = AppRuntime.create(cfg)                 # applies store migrations, builds fetcher, AI chain
        runtime.startup()                                # closes interrupted runs, loads companies.csv
        scheduler = Scheduler(lambda: run_cycle(runtime), timedelta(minutes=cfg.cycle_minutes))
        deps = build_deps(runtime, scheduler, loop)
        server = _make_server(create_app(deps), cfg)

        async def serve_web() -> None:
            try:
                await server.serve(sockets=[sock])
            except asyncio.CancelledError:
                raise
            except BaseException as exc:                 # uvicorn calls sys.exit(1) when it cannot start
                log.error("web server stopped: %s", exc if str(exc) else type(exc).__name__)
            finally:
                request_stop("web server ended")

        async def watch_stop_file() -> None:
            while True:
                await asyncio.sleep(STOP_POLL_S)
                if stop_path.exists():
                    with contextlib.suppress(OSError):
                        stop_path.unlink()
                    request_stop("stop requested (stop.bat)")

        server_task = asyncio.create_task(serve_web(), name="web")
        watcher = asyncio.create_task(watch_stop_file(), name="stop-watch")
        runtime.start_ai_worker()
        scheduler.start()
        log.info("job portal running at %s (pid %d); logs in %s", dashboard_url(cfg), os.getpid(), cfg.logs_dir)

        if do_open_browser:
            for _ in range(100):                         # up to ~10 s for the server to start answering
                if server.started or server_task.done():
                    break
                await asyncio.sleep(0.1)
            if server.started:
                await asyncio.to_thread(open_browser, dashboard_url(cfg))

        await stop.wait()
    except Exception:
        log.exception("fatal error while running")
        exit_code = 1
    finally:
        # Shut down in this order: stop taking web requests, stop the scheduler (a running cycle gets a short
        # time to finish), then the AI worker, HTTP client and database.
        if watcher is not None:
            watcher.cancel()
        if server is not None:
            server.should_exit = True
        if server_task is not None:
            try:
                await asyncio.wait_for(asyncio.shield(server_task), timeout=SHUTDOWN_GRACE_S)
            except (asyncio.TimeoutError, asyncio.CancelledError, Exception):  # noqa: BLE001
                server_task.cancel()
                await asyncio.gather(server_task, return_exceptions=True)
        if scheduler is not None:
            try:
                await scheduler.stop(timeout=20.0)
            except Exception:  # noqa: BLE001
                log.exception("scheduler did not stop cleanly")
        if runtime is not None:
            try:
                await runtime.aclose()
            except Exception:  # noqa: BLE001
                log.exception("shutdown cleanup failed")
        with contextlib.suppress(OSError):
            sock.close()
        with contextlib.suppress(OSError):
            if read_pid(pid_path) == os.getpid():
                pid_path.unlink()
        log.info("job portal stopped")
    return exit_code


def cmd_run(cfg: AppConfig, *, no_browser: bool) -> int:
    secrets = collect_secrets(key_env_names(cfg.ai_chain_path), cfg.env)
    setup_logging(cfg.logs_dir, secrets)
    url = dashboard_url(cfg)
    try:
        sock = bind_listener(cfg.host, cfg.port)
    except OSError as exc:
        pid = read_pid(_data_dir(cfg) / PID_FILE)
        ours = probe_dashboard(url) or (pid is not None and pid_alive(pid))
        if ours:
            log.info("already running; opening %s", url)
            _say(f"The job portal is already running. Opening {url}")
            if not no_browser:
                open_browser(url)
            return 0
        log.error("port %d is not available (%s) and it is not the job portal", cfg.port, exc)
        _say(f"Port {cfg.port} is used by another program. Change 'port' in config/app.yaml and start again.")
        return 2

    def _hook(exc_type, exc, tb) -> None:                # noqa: ANN001
        log.critical("unhandled exception", exc_info=(exc_type, exc, tb))

    sys.excepthook = _hook
    try:
        return asyncio.run(_serve(cfg, sock, not no_browser))
    except KeyboardInterrupt:
        return 0
    except Exception:
        log.critical("job portal crashed", exc_info=True)
        return 1


# --------------------------------------------------------------------------- migrate and coverage

def cmd_migrate(cfg: AppConfig) -> int:
    from jobportal.store import Database
    from jobportal.store.db import schema_version

    db = Database(cfg.db_path, migrate=False)
    try:
        applied = db.migrate()
        version = schema_version(db.read())
    finally:
        db.close()
    suffix = f" (applied {applied})" if applied else " (already up to date)"
    _say(f"Database {cfg.db_path}: schema version {version}{suffix}")
    return 0


_STATUS_COLUMNS = ("working", "blocked", "unsupported", "needs_review")


def _coverage_table(title: str, rows: dict[str, dict[str, int]]) -> list[str]:
    width = max([len(title)] + [len(k) for k in rows]) + 2
    header = f"{title:<{width}}" + "".join(f"{c:>14}" for c in _STATUS_COLUMNS) + f"{'total':>9}"
    lines = [header, "-" * len(header)]
    for key in sorted(rows):
        counts = rows[key]
        lines.append(f"{key:<{width}}" + "".join(f"{counts.get(c, 0):>14}" for c in _STATUS_COLUMNS)
                     + f"{sum(counts.values()):>9}")
    return lines


def coverage_summary(cfg: AppConfig) -> str:
    """Text summary of company statuses (enabled companies only) per group and per ATS family."""
    from jobportal.store import Database, Repository

    if not cfg.db_path.exists():
        return f"No database yet at {cfg.db_path}. Start the app once first."
    db = Database(cfg.db_path, migrate=False)
    try:
        health = Repository(db).company_health()
    except Exception as exc:  # noqa: BLE001 - e.g. the database exists but was never migrated
        return f"Cannot read the database ({type(exc).__name__}: {exc}). Start the app once, or run update.bat."
    finally:
        db.close()
    enabled = [h for h in health if h.enabled]
    total: dict[str, int] = {}
    by_group: dict[str, dict[str, int]] = {}
    by_family: dict[str, dict[str, int]] = {}
    for h in enabled:
        total[h.status] = total.get(h.status, 0) + 1
        family = h.ats_type or "(not detected)"
        for group in (h.groups or ["(no group)"]):      # a company in two groups counts in both rows
            by_group.setdefault(group, {})
            by_group[group][h.status] = by_group[group].get(h.status, 0) + 1
        by_family.setdefault(family, {})
        by_family[family][h.status] = by_family[family].get(h.status, 0) + 1
    lines = [f"Companies in companies.csv: {len(health)} ({len(enabled)} enabled, {len(health) - len(enabled)} disabled)",
             "Overall (enabled): " + ", ".join(f"{c} {total.get(c, 0)}" for c in _STATUS_COLUMNS),
             "(a company in several groups is counted once in each group row)", ""]
    lines += _coverage_table("By group", by_group) + [""] + _coverage_table("By ATS family", by_family)
    lines += ["", "Why each company is not working: reports/coverage.csv (written after every cycle) or the Health page."]
    return "\n".join(lines)


def cmd_coverage(cfg: AppConfig) -> int:
    text = coverage_summary(cfg)
    if sys.stdout is not None:
        with contextlib.suppress(Exception):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[union-attr]
        print(text)
    return 0


# --------------------------------------------------------------------------- command line

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="jobportal", description="Local job portal (new postings only).")
    sub = parser.add_subparsers(dest="command")
    run = sub.add_parser("run", help="start the app (the default)")
    run.add_argument("--no-browser", action="store_true", help="do not open the dashboard in the browser")
    sub.add_parser("migrate", help="create or upgrade the database, then exit")
    sub.add_parser("coverage", help="print working/blocked/unsupported/needs_review counts, then exit")
    parser.add_argument("--no-browser", action="store_true", help=argparse.SUPPRESS)
    return parser


def _startup_failure(root: Path, text: str) -> None:
    """Config could not even be read: leave a note where the README says to look, and tell the console."""
    _say(text)
    with contextlib.suppress(Exception):
        logs = root / "data" / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        with (logs / "startup_error.log").open("a", encoding="utf-8") as fh:
            fh.write(text + "\n")


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    command = args.command or "run"
    root = project_root()
    try:
        cfg = load_config(root)
    except Exception as exc:  # noqa: BLE001
        _startup_failure(root, f"Cannot read the configuration: {type(exc).__name__}: {exc}\n{traceback.format_exc()}")
        return 2
    if command == "migrate":
        logging.basicConfig(level=logging.WARNING)
        return cmd_migrate(cfg)
    if command == "coverage":
        logging.basicConfig(level=logging.WARNING)
        return cmd_coverage(cfg)
    return cmd_run(cfg, no_browser=bool(args.no_browser))


if __name__ == "__main__":
    raise SystemExit(main())
