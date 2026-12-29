"""Local shell commands and background processes for TemuBot."""

from __future__ import annotations

import math
import os
import signal
import subprocess
import tempfile
import threading
import time
import uuid
from pathlib import Path

from . import config, db

MAX_COMMAND_CHARS = 4000
DEFAULT_TIMEOUT = 30.0
MAX_TIMEOUT = 600.0
MAX_OUTPUT_CHARS = 12000
MAX_LOG_BYTES = 64000


class ShellError(RuntimeError):
    pass


def _shell_bin():
    raw = os.environ.get("DISPATCH_SHELL") or "/bin/zsh"
    if os.path.isfile(raw) and os.access(raw, os.X_OK):
        return raw
    return "/bin/sh"


def _shell_env():
    env = dict(os.environ)
    home = Path.home()
    extras = [
        str(home / ".local" / "bin"),
        str(config.dispatch_home() / "bin"),
        "/opt/homebrew/bin",
        "/usr/local/bin",
    ]
    current = env.get("PATH") or "/usr/bin:/bin:/usr/sbin:/sbin"
    parts = [path for path in extras if path] + [part for part in current.split(":") if part]
    deduped = []
    for part in parts:
        if part not in deduped:
            deduped.append(part)
    env["PATH"] = ":".join(deduped)
    env.setdefault("HOME", str(home))
    env.setdefault("TERM", "dumb")
    env.setdefault("PAGER", "cat")
    env.setdefault("GIT_PAGER", "cat")
    return env


def _argv(command):
    return [_shell_bin(), "-lc", command]


def default_cwd():
    raw = os.environ.get("DISPATCH_SHELL_CWD")
    if raw and str(raw).strip():
        path = Path(str(raw).strip()).expanduser()
        try:
            if path.is_dir():
                return path.resolve()
        except OSError:
            pass
    return Path.home()


def resolve_cwd(raw):
    text = str(raw or "").strip()
    path = Path(text).expanduser() if text else default_cwd()
    if not path.is_absolute():
        path = default_cwd() / path
    try:
        resolved = path.resolve()
    except OSError as exc:
        raise ShellError(f"invalid working directory: {text}") from exc
    if not resolved.exists():
        raise ShellError(f"working directory does not exist: {resolved}")
    if not resolved.is_dir():
        raise ShellError(f"working directory is not a directory: {resolved}")
    return str(resolved)


def check_command(command):
    text = str(command or "").strip()
    if not text:
        raise ShellError("command is required")
    if len(text) > MAX_COMMAND_CHARS:
        raise ShellError(f"command is too long (max {MAX_COMMAND_CHARS} chars)")
    return text


def check_timeout(value):
    if value is None or str(value).strip() == "":
        return DEFAULT_TIMEOUT
    try:
        seconds = float(value)
    except (TypeError, ValueError) as exc:
        raise ShellError("timeout_seconds must be a number") from exc
    if not math.isfinite(seconds):
        raise ShellError("timeout_seconds must be finite")
    return max(0.5, min(MAX_TIMEOUT, seconds))


def processes_dir():
    path = config.agent_home() / "processes"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _pid_alive(pid):
    try:
        number = int(pid)
    except (TypeError, ValueError):
        return False
    if number <= 0:
        return False
    try:
        os.kill(number, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _terminate_group(pid, grace=1.0):
    try:
        os.killpg(int(pid), signal.SIGTERM)
    except ProcessLookupError:
        return
    except OSError:
        return
    deadline = time.monotonic() + max(0.0, grace)
    while time.monotonic() < deadline:
        if not _pid_alive(pid):
            return
        time.sleep(0.05)
    try:
        os.killpg(int(pid), signal.SIGKILL)
    except ProcessLookupError:
        return
    except OSError:
        return


def _read_stream_tail(handle, max_chars=MAX_OUTPUT_CHARS):
    try:
        handle.seek(0, os.SEEK_END)
        size = handle.tell()
        limit = max_chars * 4
        start = max(0, size - limit)
        handle.seek(start)
        raw = handle.read(limit)
    except OSError:
        return "", False
    text = raw.decode("utf-8", errors="replace")
    truncated = start > 0
    if len(text) > max_chars:
        text = text[-max_chars:]
        truncated = True
    return text, truncated


def _read_log_tail(path, lines=60, max_chars=MAX_OUTPUT_CHARS):
    path = Path(path or "")
    if not path.is_file():
        return "", False
    try:
        size = path.stat().st_size
        max_bytes = max(MAX_LOG_BYTES, int(lines or 0) * 400)
        with path.open("rb") as handle:
            start = max(0, size - max_bytes)
            handle.seek(start)
            raw = handle.read()
    except OSError:
        return "", False
    text = raw.decode("utf-8", errors="replace")
    truncated = start > 0
    if lines:
        text = "\n".join(text.splitlines()[-int(lines):])
    if len(text) > max_chars:
        text = text[-max_chars:]
        truncated = True
    return text, truncated


def run_foreground(command, cwd="", timeout_seconds=None):
    command = check_command(command)
    cwd = resolve_cwd(cwd)
    timeout = check_timeout(timeout_seconds)
    started = time.monotonic()
    try:
        with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
            proc = subprocess.Popen(
                _argv(command),
                cwd=cwd,
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=err,
                start_new_session=True,
                env=_shell_env(),
            )
            timed_out = False
            try:
                exit_code = proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                timed_out = True
                _terminate_group(proc.pid, grace=0.5)
                try:
                    exit_code = proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    exit_code = proc.wait(timeout=2)
            stdout, out_truncated = _read_stream_tail(out)
            stderr, err_truncated = _read_stream_tail(err)
    except OSError as exc:
        raise ShellError(f"could not run command: {str(exc)[:300]}") from exc
    return {
        "ok": exit_code == 0 and not timed_out,
        "command": command,
        "cwd": cwd,
        "exit_code": exit_code,
        "timed_out": timed_out,
        "stdout": stdout,
        "stderr": stderr,
        "truncated": bool(out_truncated or err_truncated),
        "duration_ms": int((time.monotonic() - started) * 1000),
    }


def _watch_process(proc, process_id):
    try:
        code = proc.wait()
    except Exception:  # noqa: BLE001
        code = None
    try:
        db.finish_process(process_id, code, status="exited")
    except Exception:  # noqa: BLE001
        pass


def start_background(command, cwd=""):
    command = check_command(command)
    cwd = resolve_cwd(cwd)
    log_path = processes_dir() / f"{time.time_ns()}-{uuid.uuid4().hex[:8]}.log"
    try:
        log_handle = log_path.open("ab")
    except OSError as exc:
        raise ShellError(f"could not open process log: {exc}") from exc
    try:
        proc = subprocess.Popen(
            _argv(command),
            cwd=cwd,
            stdin=subprocess.DEVNULL,
            stdout=log_handle,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            env=_shell_env(),
        )
    except OSError as exc:
        log_handle.close()
        raise ShellError(f"could not start command: {str(exc)[:300]}") from exc
    finally:
        try:
            log_handle.close()
        except OSError:
            pass
    try:
        item = db.add_process(command, cwd, proc.pid, str(log_path))
    except Exception:
        _terminate_group(proc.pid, grace=0.2)
        raise
    threading.Thread(target=_watch_process, args=(proc, item["id"]), daemon=True).start()
    db.add_event(
        kind="shell_process_started",
        text=f"process {item['id']}: {command[:160]}",
        data={"process_id": item["id"], "pid": proc.pid, "cwd": cwd},
    )
    return {"ok": True, **item}


def _refresh_process(row):
    if not row:
        return row
    if row.get("status") == "running":
        if not _pid_alive(row.get("pid")):
            updated = db.finish_process(row["id"], None, status="exited")
            if updated:
                return updated
    return row


def list_processes(limit=20):
    items = db.list_processes(limit)
    return [_refresh_process(item) for item in items]


def process_output(process_id, wait_seconds=2.0, lines=60):
    row = db.get_process(process_id)
    if not row:
        raise ShellError(f"process not found: {process_id}")
    row = _refresh_process(row)
    log_path = Path(row.get("log_path") or "")
    try:
        start_size = log_path.stat().st_size if log_path.is_file() else 0
    except OSError:
        start_size = 0
    try:
        wait = max(0.0, min(30.0, float(wait_seconds)))
    except (TypeError, ValueError):
        wait = 2.0
    if start_size == 0 and row.get("status") == "running" and wait > 0:
        deadline = time.monotonic() + wait
        while time.monotonic() < deadline:
            time.sleep(0.1)
            row = _refresh_process(db.get_process(process_id) or row)
            try:
                size = log_path.stat().st_size if log_path.is_file() else 0
            except OSError:
                size = 0
            if size > 0 or row.get("status") != "running":
                break
    try:
        line_count = max(1, min(500, int(lines or 60)))
    except (TypeError, ValueError):
        line_count = 60
    output, truncated = _read_log_tail(log_path, lines=line_count)
    return {
        "ok": True,
        **row,
        "output": output,
        "truncated": truncated,
    }


def stop_process(process_id):
    row = db.get_process(process_id)
    if not row:
        raise ShellError(f"process not found: {process_id}")
    row = _refresh_process(row)
    if row.get("status") == "running":
        _terminate_group(row.get("pid"), grace=1.5)
        updated = db.finish_process(row["id"], None, status="stopped")
        row = updated or (db.get_process(row["id"]) or row)
        db.add_event(
            kind="shell_process_stopped",
            text=f"stopped process {row['id']}: {row.get('command', '')[:160]}",
            data={"process_id": row["id"], "pid": row.get("pid")},
        )
    return {"ok": True, **row}
