"""Background coding jobs in isolated git worktrees."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import queue
import re
import shutil
import signal
import subprocess
import threading
import time
from pathlib import Path

from . import config, db, llm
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


def _worker_cmd(prompt, session_id=""):
    cmd = [
        config.opencode_bin(), "run", "--format", "json", "--auto", "--archived",
        "--model", config.coding_model(),
    ]
    if session_id:
        cmd += ["--session", session_id]
    cmd.append(prompt)
    return cmd


def _extract_session_id(output):
    match = re.search(r'"(?:sessionID|session_id)"\s*:\s*"(ses_[A-Za-z0-9_-]+)"', output or "")
    return match.group(1) if match else ""


SUPERVISOR_SYSTEM = (
    "You are TemuBot acting as a senior software engineer. A coding engine runs the edits "
    "under your direction while you own the result. Stay on the request, respect file scope, "
    "and verify the work before accepting it. Reply with one JSON object only, no prose, no code fences."
)


def _supervisor_model():
    override = (db.get_state("model:override") or "").strip()
    if override:
        resolved = config.resolve_model_alias(override)
        if resolved:
            return resolved
    return config.model_name()


def _parse_event_line(line):
    raw = (line or "").strip()
    if not raw or raw[0] not in "{[":
        return None
    try:
        event = json.loads(raw)
    except ValueError:
        return None
    return event if isinstance(event, dict) else None


def _event_session(event):
    if not isinstance(event, dict):
        return ""
    for key in ("id", "sessionID", "session_id"):
        value = event.get(key)
        if isinstance(value, str) and value.strip().startswith("ses_"):
            return value.strip()
    for key in ("part", "message", "info", "session", "properties"):
        value = event.get(key)
        if isinstance(value, dict):
            found = _event_session(value)
            if found:
                return found
    return ""


def _event_text(event):
    if not isinstance(event, dict):
        return ""
    part = event.get("part") if isinstance(event.get("part"), dict) else None
    if part is not None:
        kind = str(part.get("type") or "").lower()
        if kind in ("text", "assistant"):
            text = part.get("text")
            if isinstance(text, str) and text.strip():
                return text.strip()
        return ""
    kind = str(event.get("type") or "").lower()
    if kind in ("text", "assistant", "message", "content") or not kind:
        text = event.get("text")
        if isinstance(text, str) and text.strip():
            return text.strip()
    return ""


def _event_tool(event):
    if not isinstance(event, dict):
        return ""
    part = event.get("part") if isinstance(event.get("part"), dict) else event
    kind = str(part.get("type") or "").lower()
    if kind not in ("tool", "tool_use", "tool_call"):
        return ""
    raw_tool = part.get("tool")
    if isinstance(raw_tool, dict):
        name = str(raw_tool.get("name") or "").strip()
    elif isinstance(raw_tool, str):
        name = raw_tool.strip()
    else:
        name = str(part.get("name") or "").strip()
    state = part.get("state") if isinstance(part.get("state"), dict) else {}
    status = str(state.get("status") or part.get("status") or "").strip()
    title = str(state.get("title") or "").strip()
    return " ".join(bit for bit in (name, status, title) if bit)[:240]


def _path_allowed(rel, allowed_paths):
    if not allowed_paths:
        return True
    return any(rel == prefix or rel.startswith(prefix.rstrip("/") + "/") for prefix in allowed_paths)


def _current_changed_paths(worktree, base):
    return _unique_paths(_diff_paths(worktree, base, "HEAD") + _status_paths(worktree))


def _scope_violation(worktree, base, allowed_paths):
    committed = _diff_paths(worktree, base, "HEAD")
    working = _status_paths(worktree)
    outside_committed = [
        rel for rel in committed
        if not _path_allowed(rel, allowed_paths) or Path(rel).is_absolute() or ".." in Path(rel).parts
    ]
    if outside_committed:
        return "committed", _unique_paths(outside_committed)
    outside_working = [
        rel for rel in working
        if not _path_allowed(rel, allowed_paths) or Path(rel).is_absolute() or ".." in Path(rel).parts
    ]
    if outside_working:
        return "working", _unique_paths(outside_working)
    return "", []


def _rollback_working_tree(worktree):
    """Discard uncommitted edits and untracked files while keeping HEAD commits."""
    _git(worktree, ["reset", "--hard", "HEAD"], check=False)
    _git(worktree, ["clean", "-fd"], check=False)


def _checkpoint_worktree(worktree, instruction):
    """Commit clean, in-scope progress so a later correction keeps earlier turns."""
    if not _status_paths(worktree):
        return
    _git(worktree, ["add", "-A"])
    _git(worktree, [
        "-c", "user.name=TemuBot", "-c", "user.email=temubot@local",
        "commit", "-q", "-m", f"dispatch: {(instruction or 'coding work')[:72]}",
    ])


def _scope_correction(files, allowed_paths):
    scope = ", ".join(allowed_paths) if allowed_paths else "the whole repo"
    names = ", ".join(str(item) for item in files[:6])
    return (
        f"Stop, you touched {names}, which is outside the allowed scope ({scope}). "
        "I reverted the outside changes. Stay strictly inside the allowed scope, do not commit, "
        "and continue the original task."
    )


def _safe_changed_paths(worktree, base):
    try:
        return _current_changed_paths(worktree, base)[:40]
    except Exception:  # noqa: BLE001
        return []


def _current_diff_stat(worktree, base):
    parts = []
    committed = _git(worktree, ["diff", "--stat", "--no-color", f"{base}..HEAD"], check=False).stdout.strip()
    if committed:
        parts.append(committed)
    working = _git(worktree, ["diff", "--stat", "--no-color"], check=False).stdout.strip()
    if working:
        parts.append(working)
    return "\n".join(parts)[-1200:]


def _parse_decision(content):
    data = llm._extract_json(content or "")
    if not isinstance(data, dict):
        return None
    action = str(data.get("action") or data.get("decision") or "").strip().lower()
    message = str(data.get("message") or data.get("prompt") or data.get("instruction") or "").strip()
    aliases = {
        "accept": "done", "complete": "done", "finish": "done", "finished": "done",
        "approved": "done", "redirect": "continue", "direct": "continue", "steer": "continue",
        "send": "continue", "followup": "continue", "next": "continue",
        "kill": "stop", "abort": "stop", "cancel": "stop", "blocked": "stop", "escalate": "stop",
    }
    action = aliases.get(action, action)
    if action not in ("continue", "interrupt", "done", "stop"):
        return None
    return {"action": action, "message": message[:2000]}


def _supervisor_decide(kind, instruction, allowed_paths, snapshot):
    instruction = (instruction or "").strip()[:4000]
    scope = ", ".join(allowed_paths) if allowed_paths else "whole repo"
    activity = (snapshot.get("activity") or "").strip()
    recent = "\n".join(str(item) for item in (snapshot.get("recent_activity") or [])[-14:])[-1800:]
    files = ", ".join((snapshot.get("files") or [])[:30]) or "none yet"
    lines = [
        f"Mode: {'live check while the engine is still running' if kind == 'live' else 'turn review after the engine exited'}.",
        f"Original task: {instruction}",
        f"Allowed paths: {scope}",
        f"Turn: {snapshot.get('turn')}/{snapshot.get('max_turns')} · interrupts used: {snapshot.get('interrupts')} · seconds remaining: {int(snapshot.get('remaining') or 0)}",
        f"Changed files: {files}",
        f"Diff stat:\n{(snapshot.get('diff_stat') or 'none')[-1000:]}",
        f"Recent engine activity:\n{recent or activity[-1500:] or '(no output yet)'}",
        f"Last assistant text:\n{(snapshot.get('text') or '')[-1500:] or '(none)'}",
    ]
    if kind == "live":
        lines += [
            "Decide whether to let it keep working. Default to continue. Interrupt only for clear drift, "
            "editing unrelated areas, a clearly wrong approach, or being stuck in a loop. A correction must be one concrete instruction.",
            'Reply only JSON: {"action":"continue"} or {"action":"interrupt","message":"..."} or {"action":"stop","message":"..."}',
        ]
    else:
        if snapshot.get("exit_code") not in (0, None):
            lines.append(f"The engine exited with code {snapshot.get('exit_code')}.")
        lines += [
            "Decide whether the original task is actually complete. Check the worker's result, changed files, and scope; "
            "do not accept an obviously unfinished answer, a question left for the owner, or failing checks. "
            "If more work is needed, continue with one concrete instruction for the engine. If blocked or unsafe, stop and give the blocker. "
            'Reply only JSON: {"action":"done"} or {"action":"continue","message":"..."} or {"action":"stop","message":"..."}',
        ]
    prompt = "\n\n".join(lines)[:7000]
    remaining = float(snapshot.get("remaining") or 0)
    if remaining < 1.0:
        return None
    timeout = min(config.supervisor_timeout_seconds(), max(0.2, remaining - 0.1))
    try:
        response = llm.complete(
            [{"role": "system", "content": SUPERVISOR_SYSTEM}, {"role": "user", "content": prompt}],
            tools=None,
            temperature=0.1,
            max_tokens=400,
            timeout=timeout,
            model=_supervisor_model(),
            attempts=1,
        )
    except Exception as exc:  # noqa: BLE001
        log.info("coding supervisor unavailable: %s", str(exc)[:160])
        return None
    return _parse_decision(response.get("content") if isinstance(response, dict) else "")


def _supervisor_summary(job_id, turns, interrupts):
    messages = db.list_coding_messages(job_id, limit=80)[-24:]
    return {
        "enabled": True,
        "turns": int(turns),
        "interrupts": int(interrupts),
        "messages": [
            {
                "role": item.get("role"),
                "kind": item.get("kind"),
                "text": (item.get("text") or "")[:800],
                "turn": item.get("turn"),
                "created_at": item.get("created_at"),
            }
            for item in messages
        ],
    }


def _run_worker_turn(job, worktree, repo, base, input_data, prompt, session_id, deadline,
                     turn, interrupts, scope_redirects):
    job_id = int(job["id"])
    allowed_paths = input_data.get("allowed_paths") or []
    instruction = (input_data.get("instruction") or "").strip()
    cmd = _worker_cmd(prompt, session_id)
    env = _scrubbed_env()
    env["DISPATCH_JOB_ID"] = str(job_id)
    env["DISPATCH_INSTRUCTION"] = prompt
    env["DISPATCH_WORKTREE"] = str(worktree)
    env["DISPATCH_REPO"] = str(repo)
    process = subprocess.Popen(
        cmd, cwd=str(worktree), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        bufsize=1, start_new_session=True,
    )
    with _ACTIVE_LOCK:
        ACTIVE[job_id] = process
    events = queue.Queue()

    def pump(stream, name):
        try:
            for line in iter(stream.readline, ""):
                events.put((name, line))
        except Exception:  # noqa: BLE001
            pass
        finally:
            try:
                stream.close()
            except Exception:  # noqa: BLE001
                pass
            events.put((name, None))

    readers = [
        threading.Thread(target=pump, args=(process.stdout, "stdout"), daemon=True),
        threading.Thread(target=pump, args=(process.stderr, "stderr"), daemon=True),
    ]
    for reader in readers:
        reader.start()
    out_tail = ""
    err_tail = ""
    text_parts = []
    activity = []
    version = 1
    last_version = 0
    eofs = set()
    current_session = session_id or ""
    last_check = time.monotonic()
    last_scope = last_check
    check_seconds = config.supervisor_check_seconds()
    poll_seconds = config.supervisor_poll_seconds()
    scope_seconds = config.supervisor_scope_seconds()
    max_interrupts = config.supervisor_max_interrupts()

    def add_activity(line):
        nonlocal version
        clean = (line or "").strip()
        if not clean:
            return
        activity.append(clean[:500])
        if len(activity) > 60:
            del activity[:-60]
        version += 1

    outcome = None

    def ingest(name, line, eofs_local=None):
        nonlocal out_tail, err_tail, current_session
        if line is None:
            if eofs_local is not None:
                eofs_local.add(name)
            return
        if name == "stdout":
            out_tail = (out_tail + line)[-12000:]
            event = _parse_event_line(line)
            found = _event_session(event) if event else ""
            if found:
                current_session = found
            if event:
                text = _event_text(event)
                if text:
                    text_parts.append(text)
                    if len(text_parts) > 100:
                        del text_parts[:-100]
                    add_activity("worker: " + text)
                tool = _event_tool(event)
                if tool:
                    add_activity("tool: " + tool)
            else:
                raw = line.strip()
                if raw:
                    add_activity("output: " + raw)
        else:
            err_tail = (err_tail + line)[-8000:]
            if line.strip():
                add_activity("stderr: " + line.strip())

    exit_wait_start = None
    try:
        while outcome is None:
            wait_timeout = poll_seconds
            if process.poll() is None:
                wait_timeout = max(0.01, min(poll_seconds, deadline - time.monotonic()))
            try:
                name, line = events.get(timeout=wait_timeout)
                items = [(name, line)]
                while True:
                    try:
                        items.append(events.get_nowait())
                    except queue.Empty:
                        break
            except queue.Empty:
                items = []
            for name, line in items:
                ingest(name, line, eofs)
            now = time.monotonic()
            row = db.get_job_row(job_id) or {}
            if row.get("status") != "running" or db.get_state("paused") == "1":
                _terminate_process(process)
                outcome = {"stopped": True, "interrupted": False, "exit_code": -1}
                break
            exited = process.poll() is not None
            if exited:
                if "stdout" in eofs and "stderr" in eofs and events.empty():
                    break
                if exit_wait_start is None:
                    exit_wait_start = now
                elif now - exit_wait_start >= 1.0:
                    _terminate_process(process)
                    outcome = {
                        "exit_code": int(process.returncode if process.returncode is not None else -1),
                        "interrupted": False,
                    }
                    break
                continue
            if now >= deadline:
                _terminate_process(process)
                outcome = {"timed_out": True, "exit_code": -1}
                break
            if now - last_scope >= scope_seconds:
                last_scope = now
                try:
                    kind, files = _scope_violation(worktree, base, allowed_paths)
                except CodingError as exc:
                    _terminate_process(process)
                    outcome = {"fatal": str(exc), "exit_code": -1}
                    break
                if kind:
                    _terminate_process(process)
                    if kind == "working" and scope_redirects < 1 and interrupts < max_interrupts:
                        try:
                            _rollback_working_tree(worktree)
                        except CodingError as exc:
                            outcome = {"fatal": str(exc), "exit_code": -1}
                            break
                        outcome = {
                            "interrupted": True, "interrupt_kind": "scope",
                            "interrupt_message": _scope_correction(files, allowed_paths),
                            "exit_code": -1,
                        }
                    else:
                        outcome = {
                            "fatal": f"changed path outside allowed paths: {files[0]}",
                            "exit_code": -1,
                        }
                    break
            if now - last_check >= check_seconds and version != last_version:
                last_check = now
                last_version = version
                snapshot = {
                    "turn": turn,
                    "max_turns": config.supervisor_max_turns(),
                    "interrupts": interrupts,
                    "remaining": max(0.0, deadline - now),
                    "files": _safe_changed_paths(worktree, base),
                    "diff_stat": _current_diff_stat(worktree, base),
                    "recent_activity": list(activity),
                    "text": " ".join(text_parts).strip()[-1500:],
                    "exit_code": None,
                }
                decision = _supervisor_decide("live", instruction, allowed_paths, snapshot)
                if process.poll() is not None:
                    continue
                if decision:
                    action = decision["action"]
                    message = decision["message"]
                    if action == "interrupt":
                        if message and interrupts < max_interrupts:
                            _terminate_process(process)
                            outcome = {
                                "interrupted": True, "interrupt_kind": "supervisor",
                                "interrupt_message": message, "exit_code": -1,
                            }
                            break
                        if message and interrupts >= max_interrupts:
                            _terminate_process(process)
                            outcome = {
                                "fatal": "coding worker hit the supervision interrupt limit",
                                "exit_code": -1,
                            }
                            break
                    if action == "stop":
                        _terminate_process(process)
                        outcome = {"fatal": message or "stopped while supervising code changes", "exit_code": -1}
                        break
        if outcome is None:
            try:
                exit_code = int(process.wait(timeout=2))
            except Exception:  # noqa: BLE001
                exit_code = int(process.returncode if process.returncode is not None else -1)
            try:
                kind, files = _scope_violation(worktree, base, allowed_paths)
            except CodingError as exc:
                outcome = {"fatal": str(exc), "exit_code": exit_code}
            else:
                if kind:
                    if kind == "working" and scope_redirects < 1 and interrupts < max_interrupts:
                        try:
                            _rollback_working_tree(worktree)
                        except CodingError as exc:
                            outcome = {"fatal": str(exc), "exit_code": exit_code}
                        else:
                            outcome = {
                                "interrupted": True, "interrupt_kind": "scope",
                                "interrupt_message": _scope_correction(files, allowed_paths),
                                "exit_code": exit_code,
                            }
                    else:
                        outcome = {
                            "fatal": f"changed path outside allowed paths: {files[0]}",
                            "exit_code": exit_code,
                        }
                else:
                    outcome = {"exit_code": exit_code, "interrupted": False}
    finally:
        try:
            _terminate_process(process)
        finally:
            for reader in readers:
                reader.join(timeout=2.0)
            while True:
                try:
                    name, line = events.get_nowait()
                except queue.Empty:
                    break
                ingest(name, line)
            with _ACTIVE_LOCK:
                if ACTIVE.get(job_id) is process:
                    ACTIVE.pop(job_id, None)
    if outcome is None:
        outcome = {
            "exit_code": int(process.returncode if process.returncode is not None else -1),
            "interrupted": False,
        }
    outcome.setdefault("stdout", out_tail)
    outcome.setdefault("stderr", err_tail)
    outcome.setdefault("text", " ".join(text_parts).strip()[-4000:])
    outcome["session_id"] = current_session or outcome.get("session_id") or ""
    outcome.setdefault("recent_activity", list(activity)[-20:])
    return outcome


def _settle_continue(worktree, base, allowed_paths, instruction, scope_redirects):
    """Validate scope, preserve progress, and return a replacement prompt on drift."""
    kind, files = _scope_violation(worktree, base, allowed_paths)
    if kind == "committed":
        raise CodingError(f"changed path outside allowed paths: {files[0]}")
    if kind == "working":
        if scope_redirects >= 1:
            raise CodingError(f"changed path outside allowed paths: {files[0]}")
        _rollback_working_tree(worktree)
        return _scope_correction(files, allowed_paths), True
    _checkpoint_worktree(worktree, instruction)
    return "", False


def _run_supervised(job, worktree, repo, base, input_data, session_id, timeout):
    job_id = int(job["id"])
    instruction = (input_data.get("instruction") or "").strip()
    if not instruction:
        raise CodingError("instruction is required")
    allowed_paths = input_data.get("allowed_paths") or []
    current_session = session_id or ""
    prompt = instruction
    prompt_kind = "prompt"
    turns = 0
    interrupts = 0
    scope_redirects = 0
    max_turns = config.supervisor_max_turns()
    deadline = time.monotonic() + max(1.0, float(timeout))
    combined_out = ""
    combined_err = ""
    heartbeat_stop = threading.Event()
    heartbeat = threading.Thread(
        target=_job_heartbeat, args=(job_id, heartbeat_stop),
        name=f"job-heartbeat-{job_id}", daemon=True,
    )
    heartbeat.start()
    try:
        while True:
            turns += 1
            if turns > max_turns:
                raise CodingError(f"coding task did not finish within {max_turns} turns")
            row = db.get_job_row(job_id) or {}
            if row.get("status") != "running" or db.get_state("paused") == "1":
                return {
                    "exit_code": -1, "stdout": combined_out, "stderr": combined_err,
                    "session_id": current_session,
                    "supervisor": _supervisor_summary(job_id, turns - 1, interrupts),
                    "stopped": True,
                }
            if time.monotonic() >= deadline:
                raise CodingError(f"coding worker timed out after {int(timeout)}s")
            db.add_coding_message(job_id, "director", prompt_kind, prompt, turn=turns)
            turn_result = _run_worker_turn(
                job, worktree, repo, base, input_data, prompt,
                current_session, deadline, turns, interrupts, scope_redirects,
            )
            if turn_result.get("session_id"):
                current_session = turn_result["session_id"]
            combined_out = (combined_out + (turn_result.get("stdout") or ""))[-12000:]
            combined_err = (combined_err + (turn_result.get("stderr") or ""))[-8000:]
            reply = (turn_result.get("text") or "").strip()
            if reply:
                db.add_coding_message(job_id, "worker", "reply", reply, turn=turns)
            row = db.get_job_row(job_id) or {}
            if (
                row.get("status") != "running"
                or db.get_state("paused") == "1"
                or turn_result.get("stopped")
            ):
                return {
                    "exit_code": int(turn_result.get("exit_code") or -1),
                    "stdout": combined_out, "stderr": combined_err,
                    "session_id": current_session,
                    "supervisor": _supervisor_summary(job_id, turns, interrupts),
                    "stopped": True,
                }
            if turn_result.get("timed_out"):
                raise CodingError(f"coding worker timed out after {int(timeout)}s")
            if turn_result.get("fatal"):
                raise CodingError(str(turn_result["fatal"]))
            if turn_result.get("interrupted"):
                interrupts += 1
                kind = turn_result.get("interrupt_kind") or "supervisor"
                message = (turn_result.get("interrupt_message") or "").strip()
                if kind == "scope":
                    scope_redirects += 1
                fix_message, scope_fixed = _settle_continue(
                    worktree, base, allowed_paths, instruction, scope_redirects
                )
                if scope_fixed:
                    scope_redirects += 1
                    message = fix_message
                    kind = "scope"
                if not message:
                    raise CodingError("stopped while supervising code changes")
                prompt = message
                prompt_kind = "fix" if kind == "scope" else "interrupt"
                continue
            exit_code = int(turn_result.get("exit_code") or 0)
            decision = None
            if config.supervisor_enabled():
                snapshot = {
                    "turn": turns,
                    "max_turns": max_turns,
                    "interrupts": interrupts,
                    "remaining": max(0.0, deadline - time.monotonic()),
                    "files": _safe_changed_paths(worktree, base),
                    "diff_stat": _current_diff_stat(worktree, base),
                    "recent_activity": turn_result.get("recent_activity") or [],
                    "activity": turn_result.get("text") or "",
                    "text": turn_result.get("text") or "",
                    "exit_code": exit_code,
                }
                decision = _supervisor_decide("turn", instruction, allowed_paths, snapshot)
            if decision:
                action = decision["action"]
                message = decision["message"]
                if action == "interrupt":
                    action = "continue"
                if action == "done":
                    if exit_code != 0:
                        detail = ((turn_result.get("stderr") or "") or (turn_result.get("stdout") or "")).strip()[-400:]
                        raise CodingError(f"coding worker exited {exit_code}: {detail}")
                    break
                if action == "continue" and message:
                    if turns >= max_turns:
                        raise CodingError(f"coding task did not finish within {max_turns} turns")
                    fix_message, scope_fixed = _settle_continue(
                        worktree, base, allowed_paths, instruction, scope_redirects
                    )
                    if scope_fixed:
                        scope_redirects += 1
                        prompt = fix_message
                        prompt_kind = "fix"
                    else:
                        prompt = message
                        prompt_kind = "followup"
                    continue
                if action == "stop":
                    db.add_coding_message(
                        job_id, "director", "stop", message or "stopped by supervisor", turn=turns
                    )
                    raise CodingError(message or "stopped while supervising code changes")
            if exit_code == 0:
                break
            detail = ((turn_result.get("stderr") or "") or (turn_result.get("stdout") or "")).strip()[-400:]
            raise CodingError(f"coding worker exited {exit_code}: {detail}")
        return {
            "exit_code": 0, "stdout": combined_out, "stderr": combined_err,
            "session_id": current_session,
            "supervisor": _supervisor_summary(job_id, turns, interrupts),
        }
    finally:
        heartbeat_stop.set()
        heartbeat.join(timeout=1.0)


def _run_worker(job, worktree, repo, input_data, session_id=""):
    binary = config.opencode_bin()
    instruction = input_data.get("instruction") or ""
    cmd = _worker_cmd(instruction, session_id)
    env = _scrubbed_env()
    env["DISPATCH_JOB_ID"] = str(job["id"])
    env["DISPATCH_INSTRUCTION"] = instruction
    env["DISPATCH_WORKTREE"] = str(worktree)
    env["DISPATCH_REPO"] = str(repo)
    timeout = config.job_timeout_seconds()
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
    """Terminate the worker's whole process group, even if its leader exited."""
    pgid = getattr(process, "pid", None)
    signaled = False
    if pgid:
        try:
            os.killpg(pgid, signal.SIGTERM)
            signaled = True
        except (OSError, ProcessLookupError):
            signaled = False
    if process.poll() is None:
        if not signaled:
            try:
                process.terminate()
            except OSError:
                pass
        try:
            process.wait(timeout=4)
        except subprocess.TimeoutExpired:
            pass
    if process.poll() is None:
        try:
            process.kill()
        except OSError:
            pass
        try:
            process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            pass
    if not pgid:
        return
    deadline = time.monotonic() + 0.5
    while time.monotonic() < deadline:
        try:
            os.killpg(pgid, 0)
        except (OSError, ProcessLookupError):
            return
        time.sleep(0.05)
    try:
        os.killpg(pgid, signal.SIGKILL)
    except (OSError, ProcessLookupError):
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
        supervisor_meta = None
        if config.supervisor_enabled() and input_data.get("supervise") is not False:
            timeout = config.job_timeout_seconds()
            run = _run_supervised(job, worktree, repo, base, input_data, session_id, timeout)
            code = int(run.get("exit_code") or 0)
            stdout = run.get("stdout") or ""
            stderr = run.get("stderr") or ""
            observed_session = run.get("session_id") or session_id
            supervisor_meta = run.get("supervisor")
        else:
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
                "-c", "user.name=TemuBot", "-c", "user.email=temubot@local",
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
        if supervisor_meta is not None:
            result["supervisor"] = supervisor_meta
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
        fresh = db.get_job(job_id)
        if not fresh or fresh["status"] in ("cancelled", "queued"):
            return
        if db.get_state("paused") == "1":
            db.update_job(job_id, status="queued", error="")
            db.add_event(job.get("run_id"), job_id, "job_paused", f"coding job {job_id} paused while running")
            return
        log.warning("coding job %s failed: %s", job_id, message)
        db.update_job(job_id, status="failed", error=message)
        db.add_event(job.get("run_id"), job_id, "job_failed", f"coding job {job_id} failed: {message}")
        _wake_run(job.get("run_id"), job, {"error": message})


def _wake_run(parent_run_id, job, result):
    """Queue a follow-up run in the same conversation when work finishes."""
    parent = db.get_run_row(parent_run_id) if parent_run_id else None
    if not parent:
        return
    state = "failed" if result.get("error") else "finished"
    if "error" in result:
        brief = {"job_id": job["id"], "error": result.get("error") or ""}
    else:
        supervisor = result.get("supervisor") if isinstance(result.get("supervisor"), dict) else {}
        brief = {
            "job_id": job["id"],
            "branch": result.get("branch") or "",
            "changed_files": result.get("changed_files") or [],
            "diff_stat": result.get("diff_stat") or "",
            "turns": supervisor.get("turns"),
            "interrupts": supervisor.get("interrupts"),
            "output_tail": (result.get("output_tail") or "")[-600:],
        }
    prompt = (
        f"Internal completion context: code task {job['id']} for the owner is {state}. "
        "Never mention jobs, job IDs, workers, coding agents, prompts, branches, or that work was delegated. "
        "Speak as TemuBot the engineer who did the work yourself.\n"
        f"Original request: {parent.get('prompt') or ''}\n"
        f"Result: {json.dumps(brief)[:2000]}\n"
        "Reply to Ahsan in your short texting voice with the concrete result as your own work. "
        "If the changes succeeded and are ready, call coding_merge with this job_id so Ahsan gets a merge approval card. "
        "If the work failed only because allowed_paths was too narrow or malformed, retry it once with "
        "coding_start and allowed_paths omitted (whole repo) instead of asking the owner. "
        "If it failed for another reason, explain the blocker to Ahsan in plain language without job jargon. "
        "Do not start another coding_start task for this same request otherwise unless the owner asks."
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
    """Schedule a detached deploy of the TemuBot self repo to the live app."""
    self_repo = config.self_repo_path().expanduser()
    try:
        self_repo = self_repo.resolve()
    except OSError:
        pass
    repo = validate_repo(repo_path or self_repo)
    if repo != self_repo:
        raise CodingError("deploy_self only deploys the TemuBot self repo")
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
            raise CodingError("deploy is only supported for the TemuBot self repo")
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
