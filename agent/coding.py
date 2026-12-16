"""Background coding jobs in isolated git worktrees."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import shutil
import signal
import subprocess
import threading
import time
from pathlib import Path

from . import config, db
from .util import iso

log = logging.getLogger("agent.coding")
ACTIVE = {}
_ACTIVE_LOCK = threading.Lock()


class CodingError(RuntimeError):
    pass


def _git(repo, args, timeout=60, check=True):
    result = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True, text=True, timeout=timeout,
    )
    if check and result.returncode != 0:
        raise CodingError((result.stderr or result.stdout or "git failed").strip()[:500])
    return result


def validate_repo(path):
    raw = Path(str(path or "")).expanduser()
    if not raw.exists():
        raise CodingError(f"repo path does not exist: {raw}")
    repo = raw.resolve()
    roots = config.allowed_roots()
    if not any(repo == root or root in repo.parents for root in roots):
        allowed = ", ".join(str(root) for root in roots)
        raise CodingError(f"repo path is outside allowed roots ({allowed}): {repo}")
    probe = subprocess.run(["git", "-C", str(repo), "rev-parse", "--git-dir"], capture_output=True, text=True)
    if probe.returncode != 0:
        raise CodingError(f"not a git repository: {repo}")
    return repo


def list_projects():
    roots = []
    repos = []
    seen = set()
    try:
        self_repo = config.self_repo_path().expanduser().resolve()
    except OSError:
        self_repo = None
    for root in config.allowed_roots():
        roots.append(str(root))
        if not root.exists():
            continue
        candidates = [root]
        try:
            candidates += sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith("."))[:40]
        except OSError:
            pass
        for candidate in candidates:
            try:
                resolved = candidate.resolve()
            except OSError:
                continue
            if resolved in seen:
                continue
            if (resolved / ".git").exists():
                seen.add(resolved)
                remote = _git(resolved, ["remote", "get-url", "origin"], check=False)
                repos.append({
                    "name": resolved.name,
                    "path": str(resolved),
                    "remote": remote.stdout.strip() if remote.returncode == 0 else "",
                    "self": bool(self_repo and resolved == self_repo),
                })
    return {"allowed_roots": roots, "projects": repos}


def _github_repo(repo_url):
    raw = str(repo_url or "").strip()
    if raw.startswith("git@github.com:"):
        rest = raw[len("git@github.com:"):]
    elif raw.startswith("https://github.com/"):
        rest = raw[len("https://github.com/"):]
    elif raw.startswith("http://github.com/"):
        rest = raw[len("http://github.com/"):]
    elif raw.startswith("ssh://git@github.com/"):
        rest = raw[len("ssh://git@github.com/"):]
    else:
        raise CodingError("repo_url must be a GitHub repository URL")
    rest = rest.split("?", 1)[0].strip("/")
    if rest.endswith(".git"):
        rest = rest[:-4]
    parts = [part for part in rest.split("/") if part]
    if len(parts) != 2:
        raise CodingError("repo_url must look like https://github.com/owner/repo")
    owner, name = parts
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", owner) or not re.fullmatch(r"[A-Za-z0-9_.-]+", name):
        raise CodingError("repo_url has an invalid owner or repository name")
    return owner, name


def repo_path_for_url(repo_url):
    _, name = _github_repo(repo_url)
    roots = config.allowed_roots()
    if not roots:
        raise CodingError("no allowed roots configured")
    root = roots[0].resolve()
    path = (root / name).resolve()
    if path == root or root not in path.parents:
        raise CodingError("clone destination escapes allowed roots")
    return path


def _clone_repo(repo_url, dest):
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    env = _scrubbed_env()
    env.setdefault("GIT_TERMINAL_PROMPT", "0")
    try:
        timeout = float(os.environ.get("DISPATCH_CLONE_TIMEOUT", "180"))
    except ValueError:
        timeout = 180.0
    try:
        result = subprocess.run(
            ["git", "clone", "--", str(repo_url), str(dest)],
            capture_output=True, text=True, timeout=timeout, env=env,
        )
    except subprocess.TimeoutExpired as exc:
        shutil.rmtree(dest, ignore_errors=True)
        raise CodingError(f"git clone timed out after {int(timeout)}s") from exc
    if result.returncode != 0:
        shutil.rmtree(dest, ignore_errors=True)
        detail = (result.stderr or result.stdout or "git clone failed").strip()[-400:]
        raise CodingError(f"git clone failed: {detail}")
    return dest


def validate_clone_dest(repo_path):
    path = Path(str(repo_path or "")).expanduser().resolve()
    roots = config.allowed_roots()
    if not any(path != root and root in path.parents for root in roots):
        raise CodingError("clone destination is outside allowed roots")
    return path


def ensure_repo(repo_path, repo_url=""):
    path = Path(str(repo_path or "")).expanduser().resolve()
    if path.exists():
        return validate_repo(path)
    if not repo_url:
        return validate_repo(path)
    _github_repo(repo_url)
    validate_clone_dest(path)
    _clone_repo(repo_url, path)
    return validate_repo(path)


def _normalize_allowed_paths(repo, allowed_paths):
    """Normalize optional path restrictions; absolute repo root or '.' means whole repo."""
    root = Path(repo).resolve()
    root_posix = root.as_posix().rstrip("/")
    root_no_lead = root_posix.lstrip("/")
    out = []
    for item in allowed_paths or []:
        raw = str(item or "").strip().replace("\\", "/")
        if not raw:
            continue
        if raw in (".", "./", "*"):
            return []
        candidate = Path(raw).expanduser()
        if candidate.is_absolute():
            try:
                resolved = candidate.resolve()
            except OSError as exc:
                raise CodingError(f"invalid allowed_paths entry: {raw}") from exc
            if resolved == root:
                return []
            if root not in resolved.parents:
                raise CodingError(f"allowed_paths entry is outside repo: {raw}")
            text = resolved.relative_to(root).as_posix()
        else:
            # Accept a repo path mistakenly passed without its leading slash.
            try:
                root_like = Path("/" + raw).resolve()
            except OSError:
                root_like = None
            if root_like == root:
                return []
            if root_like is not None and root in root_like.parents:
                text = root_like.relative_to(root).as_posix()
            else:
                text = raw.lstrip("/")
        if text == root_no_lead:
            return []
        if text.startswith(root_no_lead + "/"):
            text = text[len(root_no_lead) + 1:]
        if text.startswith("./"):
            text = text[2:]
        text = text.strip("/")
        if text in ("", "."):
            return []
        if ".." in Path(text).parts:
            raise CodingError(f"allowed_paths entry escapes repo: {raw}")
        out.append(text)
    return _unique_paths(out)


def start_job(run_id, repo_path, instruction, allowed_paths=None, idempotency_key=None, repo_url="", fresh_session=False):
    repo = ensure_repo(repo_path, repo_url) if repo_url else validate_repo(repo_path)
    instruction = (instruction or "").strip()
    if not instruction:
        raise CodingError("instruction is required")
    paths = _normalize_allowed_paths(repo, allowed_paths)
    input_data = {
        "repo": str(repo), "instruction": instruction[:4000],
        "allowed_paths": paths, **({"repo_url": str(repo_url)} if repo_url else {}),
    }
    if fresh_session:
        input_data["fresh_session"] = True
    job = db.create_job(
        "coding",
        input_data,
        run_id=run_id,
        idempotency_key=idempotency_key,
    )
    db.add_event(run_id, job["id"], "job_queued", f"coding job {job['id']} queued for {repo.name}", {"repo": str(repo), "instruction": instruction[:500]})
    return job


def _session_key(repo):
    digest = hashlib.sha1(str(repo).encode("utf-8")).hexdigest()[:16]
    return f"coding:session:{digest}"


def _load_session_state(repo):
    raw = db.get_state(_session_key(repo))
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save_session_state(repo, session_id, worktree, job_id):
    db.set_state(_session_key(repo), json.dumps({
        "session_id": str(session_id),
        "worktree": str(worktree),
        "last_job_id": int(job_id),
        "updated_at": iso(),
    }, separators=(",", ":")))


def _clear_session_state(repo):
    db.set_state(_session_key(repo), "{}")


def _discover_recent_session(repo):
    """Find the OpenCode session from the latest finished job for this repo."""
    worktree = ""
    try:
        jobs = db.list_jobs(limit=100)
    except Exception:  # noqa: BLE001
        jobs = []
    for job in jobs:
        if job.get("kind") != "coding" or job.get("status") != "done":
            continue
        input_data = job.get("input") if isinstance(job.get("input"), dict) else {}
        result = job.get("result") if isinstance(job.get("result"), dict) else {}
        if str(input_data.get("repo") or "") != str(repo):
            continue
        candidate = str(result.get("worktree") or "")
        if candidate:
            worktree = candidate
            break
    if not worktree:
        return "", ""
    binary = config.opencode_bin()
    try:
        proc = subprocess.run(
            [binary, "session", "list", "--format", "json", "--max-count", "100"],
            cwd=str(repo), env=_scrubbed_env(), capture_output=True, text=True, timeout=15,
        )
        if proc.returncode != 0:
            return "", ""
        sessions = json.loads(proc.stdout or "[]")
    except Exception:  # noqa: BLE001
        return "", ""
    if not isinstance(sessions, list):
        return "", ""
    try:
        target = Path(worktree).expanduser().resolve()
    except OSError:
        return "", ""
    for item in sessions:
        if not isinstance(item, dict) or not item.get("id"):
            continue
        directory = str(item.get("directory") or "").strip()
        if not directory:
            continue
        try:
            if Path(directory).expanduser().resolve() == target:
                return str(item["id"]), worktree
        except OSError:
            continue
    return "", ""


def _worktree_reusable(repo, path):
    if not path:
        return None
    try:
        resolved = Path(path).expanduser().resolve()
    except OSError:
        return None
    workspaces = config.workspaces_dir().resolve()
    if resolved == workspaces or workspaces not in resolved.parents:
        return None
    if not resolved.is_dir():
        return None
    listing = _git(repo, ["worktree", "list", "--porcelain"], check=False)
    if listing.returncode != 0:
        return None
    for line in listing.stdout.splitlines():
        if not line.startswith("worktree "):
            continue
        try:
            candidate = Path(line[len("worktree "):].strip()).resolve()
        except OSError:
            continue
        if candidate == resolved:
            return resolved
    return None


def _worktree_setup(repo, job_id, reuse_dir=None):
    workspaces = config.workspaces_dir()
    workspaces.mkdir(parents=True, exist_ok=True)
    branch = f"dispatch/job-{job_id}-{repo.name}".replace(" ", "-")[:120]
    base = _git(repo, ["rev-parse", "HEAD"]).stdout.strip()
    reusable = _worktree_reusable(repo, reuse_dir)
    if reusable:
        _git(reusable, ["reset", "--hard"], check=False)
        _git(reusable, ["clean", "-fd"], check=False)
        _git(reusable, ["checkout", "-f", "-B", branch, base])
        return reusable, branch, True
    short = f"{repo.name}-{job_id}"
    path = workspaces / short
    if path.exists():
        _git(repo, ["worktree", "remove", "--force", str(path)], check=False)
        if path.exists():
            shutil.rmtree(path, ignore_errors=True)
    _git(repo, ["worktree", "prune"], check=False)
    _git(repo, ["branch", "-D", branch], check=False)
    _git(repo, ["worktree", "add", "-b", branch, str(path), base])
    return path.resolve(), branch, False


def _unique_paths(paths):
    out = []
    seen = set()
    for path in paths:
        path = str(path or "").strip()
        if path and path not in seen:
            seen.add(path)
            out.append(path)
    return out


def _diff_paths(repo, base, tip="HEAD"):
    """Paths changed between two commits, including both sides of renames."""
    result = _git(repo, ["diff", "--name-status", "-z", "--find-renames=50%", f"{base}..{tip}"])
    tokens = result.stdout.split("\0")
    paths = []
    index = 0
    while index < len(tokens):
        status = tokens[index]
        index += 1
        if not status:
            continue
        if status[0] in ("R", "C"):
            if index + 1 >= len(tokens):
                break
            paths.append(tokens[index])
            paths.append(tokens[index + 1])
            index += 2
        else:
            if index >= len(tokens):
                break
            paths.append(tokens[index])
            index += 1
    return _unique_paths(paths)


def _status_paths(worktree):
    result = _git(worktree, ["status", "--porcelain=v1", "-z", "--untracked-files=all"])
    tokens = result.stdout.split("\0")
    paths = []
    index = 0
    while index < len(tokens):
        entry = tokens[index]
        index += 1
        if not entry or len(entry) < 4:
            continue
        code = entry[:2]
        paths.append(entry[3:])
        if "R" in code or "C" in code:
            if index < len(tokens):
                paths.append(tokens[index])
                index += 1
    return _unique_paths(paths)


def _changed_files(worktree):
    return _status_paths(worktree)


def _validate_paths(worktree, files, allowed_paths):
    root = worktree.resolve()
    for rel in files:
        candidate = Path(rel)
        if candidate.is_absolute() or ".." in candidate.parts:
            raise CodingError(f"changed path escapes worktree: {rel}")
        resolved = (root / candidate).resolve()
        if resolved != root and root not in resolved.parents:
            raise CodingError(f"changed path escapes worktree: {rel}")
        if allowed_paths:
            allowed = any(rel == prefix or rel.startswith(prefix.rstrip("/") + "/") for prefix in allowed_paths)
            if not allowed:
                raise CodingError(f"changed path outside allowed paths: {rel}")
    return files


def _scrubbed_env():
    keep = ("HOME", "PATH", "LANG", "LC_ALL", "TERM", "TMPDIR", "USER", "LOGNAME")
    env = {key: os.environ[key] for key in keep if key in os.environ}
    env["PATH"] = env.get("PATH") or "/usr/local/bin:/usr/bin:/bin"
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def _extract_session_id(output):
    match = re.search(r'"sessionID"\s*:\s*"(ses_[A-Za-z0-9_-]+)"', output or "")
    return match.group(1) if match else ""


def _run_worker(job, worktree, repo, input_data, session_id=""):
    binary = config.opencode_bin()
    instruction = input_data.get("instruction") or ""
    cmd = [binary, "run", "--format", "json", "--auto", "--archived", "--model", config.coding_model()]
    if session_id:
        cmd += ["--session", session_id]
    cmd.append(instruction)
    env = _scrubbed_env()
    env["DISPATCH_JOB_ID"] = str(job["id"])
    env["DISPATCH_INSTRUCTION"] = instruction
    env["DISPATCH_WORKTREE"] = str(worktree)
    env["DISPATCH_REPO"] = str(repo)
    timeout = float(os.environ.get("DISPATCH_JOB_TIMEOUT", "900"))
    process = subprocess.Popen(
        cmd, cwd=str(worktree), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        start_new_session=True,
    )
    with _ACTIVE_LOCK:
        ACTIVE[int(job["id"])] = process
    heartbeat_stop = threading.Event()
    heartbeat = threading.Thread(
        target=_job_heartbeat,
        args=(int(job["id"]), heartbeat_stop),
        name=f"job-heartbeat-{job['id']}",
        daemon=True,
    )
    try:
        db.update_job(int(job["id"]))
    except Exception:  # noqa: BLE001
        pass
    heartbeat.start()
    try:
        try:
            stdout, stderr = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            _terminate_process(process)
            raise CodingError(f"coding worker timed out after {int(timeout)}s")
        return process.returncode, stdout or "", stderr or ""
    finally:
        heartbeat_stop.set()
        heartbeat.join(timeout=1.0)
        with _ACTIVE_LOCK:
            ACTIVE.pop(int(job["id"]), None)


def _job_heartbeat(job_id, stop_event):
    while not stop_event.wait(config.job_heartbeat_seconds()):
        try:
            row = db.get_job_row(job_id)
            if not row or row.get("status") != "running":
                return
            db.update_job(job_id)
        except Exception:  # noqa: BLE001
            log.debug("job heartbeat failed for %s", job_id, exc_info=True)


def _terminate_process(process):
    if process.poll() is not None:
        return
    try:
        os.killpg(os.getpgid(process.pid), signal.SIGTERM)
    except (OSError, ProcessLookupError):
        try:
            process.terminate()
        except OSError:
            pass
    try:
        process.wait(timeout=4)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(os.getpgid(process.pid), signal.SIGKILL)
        except (OSError, ProcessLookupError):
            process.kill()
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            pass


def run_job(job):
    """Run one claimed coding job; returns nothing, updates job/events."""
    job_id = int(job["id"])
    input_data = job.get("input") if isinstance(job.get("input"), dict) else {}
    repo = None
    worktree = None
    branch = None
    try:
        repo = validate_repo(input_data.get("repo"))
        fresh_requested = bool(input_data.get("fresh_session"))
        previous = {} if fresh_requested else _load_session_state(repo)
        if fresh_requested:
            _clear_session_state(repo)
        session_id = str(previous.get("session_id") or "")
        reuse_dir = previous.get("worktree") if session_id else ""
        if not session_id and not fresh_requested:
            session_id, reuse_dir = _discover_recent_session(repo)
        worktree, branch, reused_worktree = _worktree_setup(repo, job_id, reuse_dir=reuse_dir)
        session_reused = bool(session_id and reused_worktree)
        if not session_reused:
            session_id = ""
            if previous:
                _clear_session_state(repo)
        base = _git(worktree, ["rev-parse", "HEAD"]).stdout.strip()
        db.add_event(job.get("run_id"), job_id, "job_started",
                     f"coding job {job_id} started in {worktree.name}",
                     {"branch": branch, "worktree": str(worktree), "base_commit": base,
                      "session_id": session_id, "session_reused": session_reused})
        if db.get_state("paused") == "1":
            db.update_job(job_id, status="queued", error="")
            db.add_event(job.get("run_id"), job_id, "job_paused", f"coding job {job_id} paused before starting")
            return
        code, stdout, stderr = _run_worker(job, worktree, repo, input_data, session_id=session_id)
        observed_session = _extract_session_id((stdout or "") + "\n" + (stderr or "")) or session_id
        if observed_session:
            _save_session_state(repo, observed_session, worktree, job_id)
        fresh = db.get_job(job_id)
        if fresh and fresh["status"] == "cancelled":
            db.add_event(job.get("run_id"), job_id, "job_cancelled", f"coding job {job_id} cancelled")
            return
        if fresh and fresh["status"] == "queued":
            db.add_event(job.get("run_id"), job_id, "job_paused", f"coding job {job_id} paused while running")
            return
        if db.get_state("paused") == "1":
            db.update_job(job_id, status="queued", error="")
            db.add_event(job.get("run_id"), job_id, "job_paused", f"coding job {job_id} paused while running")
            return
        if code != 0:
            raise CodingError(f"coding worker exited {code}: {(stderr or stdout).strip()[-400:]}")
        if _git(worktree, ["merge-base", "--is-ancestor", base, "HEAD"], check=False).returncode != 0:
            raise CodingError("coding worker rewrote branch history")
        allowed_paths = input_data.get("allowed_paths") or []
        committed_paths = _diff_paths(worktree, base, "HEAD")
        working_paths = _status_paths(worktree)
        _validate_paths(worktree, _unique_paths(committed_paths + working_paths), allowed_paths)
        if working_paths:
            _git(worktree, ["add", "-A"])
            _git(worktree, [
                "-c", "user.name=Dispatch", "-c", "user.email=dispatch@local",
                "commit", "-m", f"dispatch: {(input_data.get('instruction') or 'coding job')[:72]}",
            ])
        # Validate the complete branch diff against the base commit, including
        # commits the worker made itself.
        files = _diff_paths(worktree, base, "HEAD")
        _validate_paths(worktree, files, allowed_paths)
        head = _git(worktree, ["rev-parse", "HEAD"]).stdout.strip()
        ahead = int(_git(worktree, ["rev-list", "--count", f"{base}..HEAD"]).stdout.strip() or "0")
        commit = head if ahead > 0 else ""
        diff_stat = ""
        diff_text = ""
        if commit:
            diff_stat = _git(worktree, ["diff", "--stat", base, head], check=False).stdout.strip()
            diff_text = _git(worktree, ["diff", "--no-color", base, head], check=False).stdout[:12000]
        result = {
            "job_id": job_id,
            "repo": str(repo),
            "engine": "opencode-cli",
            "session_id": observed_session,
            "session_reused": session_reused,
            "branch": branch,
            "worktree": str(worktree),
            "base_commit": base,
            "commit": commit,
            "changed_files": files,
            "diff_stat": diff_stat,
            "diff": diff_text,
            "output_tail": (stdout or "")[-2000:],
        }
        fresh = db.get_job(job_id)
        if fresh and fresh["status"] == "cancelled":
            db.add_event(job.get("run_id"), job_id, "job_cancelled", f"coding job {job_id} cancelled")
            return
        db.update_job(job_id, status="done", result=result, error="")
        db.add_event(job.get("run_id"), job_id, "job_done",
                     f"coding job {job_id} finished: {len(files)} file(s) changed",
                     {"branch": branch, "commit": commit, "changed_files": files})
        # Wake the run that started this job by queueing a notification run.
        _wake_run(job.get("run_id"), job, result)
    except Exception as exc:  # noqa: BLE001
        message = str(exc)[:600]
        log.warning("coding job %s failed: %s", job_id, message)
        fresh = db.get_job(job_id)
        if not fresh or fresh["status"] != "cancelled":
            db.update_job(job_id, status="failed", error=message)
            db.add_event(job.get("run_id"), job_id, "job_failed", f"coding job {job_id} failed: {message}")
            _wake_run(job.get("run_id"), job, {"error": message})


def _wake_run(parent_run_id, job, result):
    """Queue a follow-up run in the same conversation when a job finishes."""
    parent = db.get_run_row(parent_run_id) if parent_run_id else None
    if not parent:
        return
    state = "failed" if result.get("error") else "finished"
    prompt = (
        f"Background coding job {job['id']} {state}.\n"
        f"Original request: {parent.get('prompt') or ''}\n"
        f"Result: {json.dumps(result)[:3000]}\n"
        "Tell the owner what happened in one short text. If the job succeeded and needs merging, "
        "call coding_merge with this job_id so the owner gets an approval card. "
        "If the job failed only because allowed_paths was too narrow or malformed, retry it once with "
        "coding_start and allowed_paths omitted (whole repo) instead of asking the owner. "
        "Do not start another coding job for this same request otherwise unless the owner asks."
    )
    try:
        db.create_run(
            prompt,
            conversation_id=parent.get("source_conversation_id") or "webchat:main",
            channel=parent.get("source_channel") or "webchat",
        )
    except Exception:  # noqa: BLE001
        pass


def cancel_job(job_id):
    job = db.get_job(job_id)
    if not job:
        return None
    if job["status"] in ("done", "failed", "cancelled"):
        return job
    db.update_job(job_id, status="cancelled", error="cancelled by owner")
    with _ACTIVE_LOCK:
        process = ACTIVE.get(int(job_id))
    if process:
        _terminate_process(process)
    db.add_event(job.get("run_id"), job_id, "job_cancelled", f"coding job {job_id} cancelled by owner")
    return db.get_job(job_id)


def terminate_all():
    with _ACTIVE_LOCK:
        processes = list(ACTIVE.values())
    for process in processes:
        _terminate_process(process)


def requeue_running_jobs(reason="paused by owner"):
    """Requeue running jobs and stop their workers without marking them failed."""
    with _ACTIVE_LOCK:
        candidate_ids = set(ACTIVE.keys())
    try:
        for job in db.list_jobs(limit=200):
            if job.get("status") == "running":
                candidate_ids.add(int(job["id"]))
    except Exception:  # noqa: BLE001
        pass
    requeued = 0
    for job_id in sorted(candidate_ids):
        job = db.get_job(job_id)
        if job and job["status"] == "running":
            db.update_job(job_id, status="queued", error="")
            db.add_event(job.get("run_id"), job_id, "job_paused", f"coding job {job_id} requeued: {reason}")
            requeued += 1
    terminate_all()
    return requeued


def pause_running_jobs():
    """Requeue running jobs and stop their workers when the kill switch flips."""
    return requeue_running_jobs("paused by owner")


def push_repo(repo_path, branch=""):
    repo = validate_repo(repo_path)
    remote = _git(repo, ["remote", "get-url", "origin"], check=False)
    if remote.returncode != 0 or not remote.stdout.strip():
        raise CodingError("repo has no origin remote")
    branch = str(branch or "").strip()
    if not branch:
        current = _git(repo, ["symbolic-ref", "--short", "HEAD"], check=False)
        branch = current.stdout.strip()
        if current.returncode != 0 or not branch:
            raise CodingError("repo is not on a branch")
    if not re.fullmatch(r"[A-Za-z0-9._/-]+", branch) or branch.startswith("-"):
        raise CodingError("invalid branch name")
    dirty = _git(repo, ["status", "--porcelain"], check=False).stdout.strip()
    if dirty:
        raise CodingError("repo has uncommitted changes; commit or stash them first")
    result = _git(
        repo,
        ["push", "origin", f"refs/heads/{branch}:refs/heads/{branch}"],
        timeout=180, check=False,
    )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "git push failed").strip()[-500:]
        raise CodingError(f"push failed: {detail}")
    output = (result.stderr or result.stdout or "").strip()[-500:]
    return {
        "ok": True,
        "repo": str(repo),
        "branch": branch,
        "remote": remote.stdout.strip(),
        "output": output,
    }


def deploy_self(repo_path="", delay_seconds=None):
    """Schedule a detached deploy of the Dispatch self repo to the live app."""
    self_repo = config.self_repo_path().expanduser()
    try:
        self_repo = self_repo.resolve()
    except OSError:
        pass
    repo = validate_repo(repo_path or self_repo)
    if repo != self_repo:
        raise CodingError("deploy_self only deploys the Dispatch self repo")
    script = repo / "deploy" / "install.sh"
    if not script.is_file():
        raise CodingError("deploy/install.sh not found in self repo")
    dirty = _git(repo, ["status", "--porcelain"], check=False).stdout.strip()
    if dirty:
        raise CodingError("self repo has uncommitted changes; merge and commit them first")
    if delay_seconds is None:
        try:
            delay = float(os.environ.get("DISPATCH_DEPLOY_DELAY", "2"))
        except ValueError:
            delay = 2.0
    else:
        delay = float(delay_seconds)
    delay = max(0.0, min(delay, 30.0))
    config.ensure_dirs()
    log_path = config.agent_home() / "deploy.log"
    log = log_path.open("ab", buffering=0)
    try:
        log.write(f"\n[{iso()}] scheduling self deploy for {repo}\n".encode())
        proc = subprocess.Popen(
            ["/bin/sh", "-c", 'sleep "$1"; shift; exec /bin/sh "$1"', "dispatch-deploy", f"{delay:g}", str(script)],
            cwd=str(repo),
            env=_scrubbed_env(),
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            close_fds=True,
        )
    finally:
        log.close()
    result = {
        "ok": True,
        "scheduled": True,
        "repo": str(repo),
        "script": str(script),
        "pid": proc.pid,
        "delay_seconds": delay,
        "log": str(log_path),
    }
    db.add_event(kind="self_deploy_scheduled", text=f"self deploy scheduled for {repo.name}", data=result)
    return result


def merge_job(job_id, push=False, deploy=False):
    job = db.get_job(job_id)
    if not job:
        raise CodingError("job not found")
    if job["status"] != "done":
        raise CodingError(f"job is {job['status']}, not done")
    result = job.get("result") or {}
    input_data = job.get("input") if isinstance(job.get("input"), dict) else {}
    repo = result.get("repo")
    branch = result.get("branch")
    if not repo or not branch:
        raise CodingError("job has no branch to merge")
    repo_path = validate_repo(repo)
    if deploy:
        self_repo = config.self_repo_path().expanduser()
        try:
            self_repo = self_repo.resolve()
        except OSError:
            pass
        if repo_path != self_repo:
            raise CodingError("deploy is only supported for the Dispatch self repo")
    branch_head = _git(repo_path, ["rev-parse", branch]).stdout.strip()
    expected_commit = str(result.get("commit") or "")
    base = str(result.get("base_commit") or "")
    if expected_commit and branch_head != expected_commit:
        raise CodingError("branch changed since the job finished")
    if not base:
        base = _git(repo_path, ["merge-base", "HEAD", branch], check=False).stdout.strip()
    if not base:
        raise CodingError("job has no base commit")
    if _git(repo_path, ["merge-base", "--is-ancestor", base, branch_head], check=False).returncode != 0:
        raise CodingError("job branch history changed since the job finished")
    if not expected_commit and branch_head != base:
        raise CodingError("branch changed since the job finished")
    files = _diff_paths(repo_path, base, branch_head)
    _validate_paths(repo_path, files, input_data.get("allowed_paths") or [])
    dirty = _git(repo_path, ["status", "--porcelain"], check=False).stdout.strip()
    if dirty:
        raise CodingError("repo has uncommitted changes; commit or stash them first")
    merged = _git(repo_path, ["merge-base", "--is-ancestor", branch, "HEAD"], check=False)
    if merged.returncode == 0:
        response = {"ok": True, "already_merged": True, "repo": str(repo_path), "branch": branch}
        if push:
            response["push"] = push_repo(repo_path)
        if deploy:
            response["deploy"] = deploy_self(repo_path)
        return response
    try:
        _git(repo_path, ["merge", "--no-ff", "--no-edit", branch], timeout=120)
    except CodingError as exc:
        _git(repo_path, ["merge", "--abort"], check=False)
        raise CodingError(f"merge failed and was aborted: {exc}") from exc
    head = _git(repo_path, ["rev-parse", "HEAD"]).stdout.strip()
    db.update_job(job_id, result={**result, "merged": True, "merged_head": head})
    db.add_event(job.get("run_id"), job_id, "job_merged", f"coding job {job_id} merged into {Path(repo_path).name}", {"head": head})
    response = {"ok": True, "merged": True, "repo": str(repo_path), "branch": branch, "head": head}
    if push:
        response["push"] = push_repo(repo_path)
    if deploy:
        response["deploy"] = deploy_self(repo_path)
    return response


def job_worker_loop(stop_event):
    while not stop_event.is_set():
        try:
            if db.get_state("paused") == "1":
                stop_event.wait(0.5)
                continue
            job = db.claim_job()
            if not job:
                stop_event.wait(0.5)
                continue
            if db.get_state("paused") == "1":
                db.update_job(job["id"], status="queued", error="")
                stop_event.wait(0.5)
                continue
            kind = job.get("kind")
            if kind == "coding":
                run_job(job)
            else:
                db.update_job(job["id"], status="failed", error=f"unknown job kind: {kind}")
        except Exception as exc:  # noqa: BLE001
            log.exception("job worker error: %s", exc)
            stop_event.wait(1)
