"""Background coding jobs in isolated git worktrees."""

from __future__ import annotations

import json
import logging
import os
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
                repos.append({"name": resolved.name, "path": str(resolved)})
    return {"allowed_roots": roots, "projects": repos}


def start_job(run_id, repo_path, instruction, allowed_paths=None, idempotency_key=None):
    repo = validate_repo(repo_path)
    instruction = (instruction or "").strip()
    if not instruction:
        raise CodingError("instruction is required")
    paths = [str(p).strip().strip("/") for p in (allowed_paths or []) if str(p).strip()]
    job = db.create_job(
        "coding",
        {"repo": str(repo), "instruction": instruction[:4000], "allowed_paths": paths},
        run_id=run_id,
        idempotency_key=idempotency_key,
    )
    db.add_event(run_id, job["id"], "job_queued", f"coding job {job['id']} queued for {repo.name}", {"repo": str(repo), "instruction": instruction[:500]})
    return job


def _worktree_setup(repo, job_id):
    workspaces = config.workspaces_dir()
    workspaces.mkdir(parents=True, exist_ok=True)
    short = f"{repo.name}-{job_id}"
    path = workspaces / short
    branch = f"dispatch/job-{job_id}-{repo.name}".replace(" ", "-")[:120]
    if path.exists():
        _git(repo, ["worktree", "remove", "--force", str(path)], check=False)
        if path.exists():
            shutil.rmtree(path, ignore_errors=True)
    _git(repo, ["worktree", "prune"], check=False)
    _git(repo, ["branch", "-D", branch], check=False)
    _git(repo, ["worktree", "add", "-b", branch, str(path), "HEAD"])
    return path, branch


def _changed_files(worktree):
    status = _git(worktree, ["status", "--porcelain", "--untracked-files=all"])
    files = []
    for line in status.stdout.splitlines():
        if not line.strip():
            continue
        path = line[3:].strip()
        if " -> " in path:
            path = path.split(" -> ", 1)[1]
        if path:
            files.append(path.strip('"'))
    return files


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


def _run_worker(job, worktree, repo, input_data):
    binary = config.opencode_bin()
    instruction = input_data.get("instruction") or ""
    cmd = [binary, "run", "--format", "json", "--auto", "--archived", instruction]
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
    try:
        try:
            stdout, stderr = process.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            _terminate_process(process)
            raise CodingError(f"coding worker timed out after {int(timeout)}s")
        return process.returncode, stdout or "", stderr or ""
    finally:
        with _ACTIVE_LOCK:
            ACTIVE.pop(int(job["id"]), None)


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
        worktree, branch = _worktree_setup(repo, job_id)
        db.add_event(job.get("run_id"), job_id, "job_started",
                     f"coding job {job_id} started in {worktree.name}",
                     {"branch": branch, "worktree": str(worktree)})
        code, stdout, stderr = _run_worker(job, worktree, repo, input_data)
        fresh = db.get_job(job_id)
        if fresh and fresh["status"] == "cancelled":
            db.add_event(job.get("run_id"), job_id, "job_cancelled", f"coding job {job_id} cancelled")
            return
        if code != 0:
            raise CodingError(f"coding worker exited {code}: {(stderr or stdout).strip()[-400:]}")
        files = _changed_files(worktree)
        _validate_paths(worktree, files, input_data.get("allowed_paths") or [])
        commit = ""
        if files:
            _git(worktree, ["add", "-A"])
            _git(worktree, [
                "-c", "user.name=Dispatch", "-c", "user.email=dispatch@local",
                "commit", "-m", f"dispatch: {(input_data.get('instruction') or 'coding job')[:72]}",
            ])
            commit = _git(worktree, ["rev-parse", "HEAD"]).stdout.strip()
        diff_stat = _git(worktree, ["diff", "--stat", "HEAD~1", "HEAD"], check=False).stdout.strip() if commit else ""
        diff_text = ""
        if commit:
            diff_text = _git(worktree, ["diff", "--no-color", "HEAD~1", "HEAD"], check=False).stdout[:12000]
        result = {
            "job_id": job_id,
            "repo": str(repo),
            "branch": branch,
            "worktree": str(worktree),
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
        "Do not start another coding job for this same request unless the owner asks."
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


def merge_job(job_id):
    job = db.get_job(job_id)
    if not job:
        raise CodingError("job not found")
    if job["status"] != "done":
        raise CodingError(f"job is {job['status']}, not done")
    result = job.get("result") or {}
    repo = result.get("repo")
    branch = result.get("branch")
    if not repo or not branch:
        raise CodingError("job has no branch to merge")
    repo_path = validate_repo(repo)
    dirty = _git(repo_path, ["status", "--porcelain"], check=False).stdout.strip()
    if dirty:
        raise CodingError("repo has uncommitted changes; commit or stash them first")
    merged = _git(repo_path, ["merge-base", "--is-ancestor", branch, "HEAD"], check=False)
    if merged.returncode == 0:
        return {"ok": True, "already_merged": True, "repo": str(repo_path), "branch": branch}
    try:
        _git(repo_path, ["merge", "--no-ff", "--no-edit", branch], timeout=120)
    except CodingError as exc:
        _git(repo_path, ["merge", "--abort"], check=False)
        raise CodingError(f"merge failed and was aborted: {exc}") from exc
    head = _git(repo_path, ["rev-parse", "HEAD"]).stdout.strip()
    db.update_job(job_id, result={**result, "merged": True, "merged_head": head})
    db.add_event(job.get("run_id"), job_id, "job_merged", f"coding job {job_id} merged into {Path(repo_path).name}", {"head": head})
    return {"ok": True, "merged": True, "repo": str(repo_path), "branch": branch, "head": head}


def job_worker_loop(stop_event):
    while not stop_event.is_set():
        try:
            job = db.claim_job()
            if not job:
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
