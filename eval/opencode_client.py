#!/usr/bin/env python3
"""Thin client for the local OpenCode service.

Uses the desktop app's authenticated HTTP API, so no provider key is needed.
The password lives in ~/.config/opencode/service.json and is sent with basic
auth as user "opencode".

The session is created with a custom "voice" agent defined in
eval/.opencode/opencode.json. That agent has a 20-word system prompt and every
tool denied, but OpenCode still adds its own base prompt and global writing
rules (roughly 1,100 tokens), so baseline calls are not free of that overhead.
"""

import base64
import json
import os
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVAL = ROOT / "eval"
MODEL_PROVIDER = "opencode-go"


def load_env(path=ROOT / ".env"):
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip("'\""))


def discover_cli():
    explicit = os.environ.get("OPENCODE_CLI")
    if explicit and Path(explicit).exists():
        return explicit
    found = shutil.which("opencode")
    if found:
        return found
    base = Path.home() / "Library/Application Support/ai.opencode.desktop/cli"
    if base.exists():
        for candidate in sorted(base.glob("*/opencode-cli"), reverse=True):
            if candidate.exists():
                return str(candidate)
    raise RuntimeError("opencode-cli not found. Set OPENCODE_CLI in .env.")


def service_url():
    explicit = os.environ.get("OPENCODE_SERVER")
    if explicit:
        return explicit.rstrip("/")
    cli = discover_cli()
    out = subprocess.run([cli, "service", "status"], capture_output=True, text=True, timeout=20)
    for token in out.stdout.split():
        if token.startswith("http://") or token.startswith("https://"):
            return token.rstrip("/")
    raise RuntimeError("OpenCode service is not running. Open the desktop app or run `opencode-cli serve`.")


def service_password():
    explicit = os.environ.get("OPENCODE_PASSWORD")
    if explicit:
        return explicit
    path = Path.home() / ".config/opencode/service.json"
    if not path.exists():
        raise RuntimeError("No service password. Set OPENCODE_PASSWORD in .env.")
    return json.loads(path.read_text())["password"]


class OpenCode:
    def __init__(self, model=None, agent=None):
        load_env()
        self.base = service_url()
        self.password = service_password()
        self.model = model or os.environ.get("OPENCODE_MODEL", "opencode-go/deepseek-v4.1-flash")
        self.agent = agent or os.environ.get("OPENCODE_AGENT", "voice")
        if "/" not in self.model:
            raise ValueError("OPENCODE_MODEL must look like provider/model")
        self.provider, self.model_id = self.model.split("/", 1)
        self.auth = "Basic " + base64.b64encode(f"opencode:{self.password}".encode()).decode()

    def _request(self, method, path, body=None, timeout=240, retries=3):
        url = self.base + path
        data = None if body is None else json.dumps(body).encode()
        headers = {"Authorization": self.auth, "Content-Type": "application/json"}
        last = None
        for attempt in range(retries):
            req = urllib.request.Request(url, data=data, method=method, headers=headers)
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    raw = resp.read()
                    return json.loads(raw) if raw else None
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode(errors="replace")[:500]
                if exc.code in (429, 500, 502, 503, 504) and attempt + 1 < retries:
                    time.sleep(1.5 ** (attempt + 1))
                    last = f"{exc.code}: {detail}"
                    continue
                raise RuntimeError(f"{method} {path} failed: {exc.code} {detail}") from exc
            except (urllib.error.URLError, TimeoutError) as exc:
                if attempt + 1 < retries:
                    time.sleep(1.5 ** (attempt + 1))
                    last = str(exc)
                    continue
                raise RuntimeError(f"{method} {path} failed: {last or exc}") from exc
        raise RuntimeError(f"{method} {path} failed: {last}")

    def create_session(self, title):
        body = {
            "title": title,
            "agent": self.agent,
            "model": {"providerID": self.provider, "id": self.model_id},
            "location": {"directory": str(EVAL)},
        }
        data = self._request("POST", "/api/session", body)["data"]
        return data["id"]

    def generate(self, session, prompt, timeout=240):
        started = time.time()
        data = self._request("POST", f"/api/session/{session}/generate", {"prompt": prompt}, timeout=timeout)["data"]
        return {
            "text": data.get("text") or "",
            "tokens": data.get("tokens") or {},
            "elapsed_ms": round((time.time() - started) * 1000),
        }

    def archive(self, session):
        try:
            self._request("PATCH", f"/api/session/{session}", {"archived": True})
        except RuntimeError:
            pass

    def warmup(self):
        session = self.create_session("voice-warmup")
        result = self.generate(session, "Reply with exactly: ok", timeout=60)
        self.archive(session)
        text = result["text"].strip().lower()
        return {
            "ok": "ok" in text,
            "text": result["text"],
            "input_tokens": (result["tokens"] or {}).get("input"),
        }


if __name__ == "__main__":
    client = OpenCode()
    print(f"service {client.base}")
    print(f"model   {client.model}")
    print(f"agent   {client.agent}")
    print(client.warmup())
