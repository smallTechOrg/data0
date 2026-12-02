#!/usr/bin/env python3
"""
agent.py — run the agent or check local setup

Usage:
  python agent.py        # verify all tools, .env, deps, and tests (default)
  python agent.py --run  # build frontend + apply migrations + start server
"""
import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent

# Windows attaches a non-UTF-8 codepage (e.g. cp1252) to stdout/stderr when
# they aren't a real console (piped, redirected to a file) — reconfigure so
# the ✓ / → / ✗ glyphs below don't crash the script in that case.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8")

# ── colours ──────────────────────────────────────────────────────────────────
GREEN  = "\033[32m"
RED    = "\033[31m"
YELLOW = "\033[33m"
CYAN   = "\033[36m"
RESET  = "\033[0m"
BOLD   = "\033[1m"

def ok(msg: str)     -> None: print(f"  {GREEN}✓{RESET}  {msg}")
def fail(msg: str)   -> None: print(f"  {RED}✗{RESET}  {msg}"); _failures.append(msg)
def warn(msg: str)   -> None: print(f"  {YELLOW}!{RESET}  {msg}")
def info(msg: str)   -> None: print(f"  {CYAN}→{RESET}  {msg}")
def header(msg: str) -> None: print(f"\n{BOLD}{msg}{RESET}")

_failures: list[str] = []


# ── helpers ───────────────────────────────────────────────────────────────────
def run(cmd: list[str], *, cwd: Path = ROOT, capture: bool = True) -> subprocess.CompletedProcess:
    # On Windows, tools installed via npm (pnpm, node, claude) are .cmd shims —
    # CreateProcess can't exec those directly without going through the shell.
    # All call sites below pass static argv lists (no untrusted input), so
    # shell=True here is safe.
    return subprocess.run(cmd, cwd=cwd, capture_output=capture, text=True, shell=(os.name == "nt"))

def which(name: str) -> bool:
    return shutil.which(name) is not None

def cmd_version(cmd: list[str]) -> str | None:
    r = run(cmd)
    return r.stdout.strip().splitlines()[0] if r.returncode == 0 else None

def env_key_set(path: Path, key: str) -> bool:
    if not path.exists():
        return False
    for line in path.read_text().splitlines():
        if line.startswith(f"{key}="):
            val = line.split("=", 1)[1].strip()
            return bool(val) and val != "#"
    return False


# ── checks ────────────────────────────────────────────────────────────────────
def check_tools() -> None:
    header("Tools")

    v = cmd_version(["git", "--version"])
    if v: ok(v)
    else: fail("git not found — install git")

    vi = sys.version_info
    if vi >= (3, 11):
        ok(f"Python {vi.major}.{vi.minor}.{vi.micro}")
    else:
        fail(f"Python {vi.major}.{vi.minor} found — need 3.11+")

    v = cmd_version(["uv", "--version"])
    if v: ok(v)
    else: fail("uv not found — install: curl -LsSf https://astral.sh/uv/install.sh | sh")

    v = cmd_version(["claude", "--version"])
    if v: ok(v)
    else: fail("claude CLI not found — install Claude Code")

    if which("node"):
        ok(f"node {cmd_version(['node', '--version'])}")
        v = cmd_version(["pnpm", "--version"])
        if v: ok(f"pnpm {v}")
        else: warn("pnpm not found — needed for frontend build: npm install -g pnpm")
    else:
        warn("node not found — needed for frontend build only; API works without it")


def check_env() -> None:
    header("Environment (.env)")

    env = ROOT / ".env"
    if not env.exists():
        fail(".env not found — run: cp .env.example .env  and fill in your API key")
        return
    ok(".env exists")

    providers = {
        "AGENT_ROUTER0_API_KEY":   "router0",
        "AGENT_ANTHROPIC_API_KEY": "Anthropic",
    }
    found = [name for key, name in providers.items() if env_key_set(env, key)]
    if found:
        ok(f"API key set: {', '.join(found)}")
    else:
        fail("No LLM key found in .env — set AGENT_ROUTER0_API_KEY (LLM features are disabled without it)")


def check_python_env() -> None:
    header("Python environment")

    if not (ROOT / ".venv").exists():
        fail(".venv not found — run: uv sync")
        return
    ok(".venv present")

    r = run(["uv", "run", "python", "-c", "import fastapi, sqlalchemy, langgraph, anthropic"])
    if r.returncode == 0:
        ok("core packages importable (fastapi, sqlalchemy, langgraph, anthropic)")
    else:
        fail("missing packages — run: uv sync")


def check_db() -> None:
    header("Database")

    (ROOT / "data").mkdir(exist_ok=True)
    ok("data/ directory ready")

    r = run(["uv", "run", "alembic", "current"])
    if r.returncode == 0 and r.stdout.strip():
        ok(f"alembic migration applied: {r.stdout.strip().splitlines()[0]}")
    elif r.returncode == 0:
        warn("no migration applied yet — will apply on next run")
    else:
        warn("alembic check failed — will attempt on next run")


def check_tests() -> None:
    header("Unit tests")

    r = run(["uv", "run", "pytest", "tests/unit/", "-q", "--tb=short"])
    if r.returncode == 0:
        lines = [l for l in r.stdout.splitlines() if l.strip()]
        ok(lines[-1] if lines else "tests passed")
    else:
        fail("unit tests failed:\n" + r.stdout[-800:])


def check_frontend() -> None:
    header("Frontend")

    fe = ROOT / "frontend"
    if not fe.exists():
        warn("frontend/ not found — skipping")
        return

    if not (fe / "node_modules").exists():
        warn("node_modules missing — run: cd frontend && pnpm install")
        return
    ok("node_modules present")

    if (fe / "out").exists():
        ok("frontend/out/ built — will serve UI at /app/")
    else:
        warn("frontend not built — will build on next run")


# ── run ───────────────────────────────────────────────────────────────────────
def do_run() -> None:
    # migrations
    info("applying migrations...")
    r = run(["uv", "run", "alembic", "upgrade", "head"], capture=False)
    if r.returncode != 0:
        print(f"\n{RED}alembic upgrade failed — fix before running.{RESET}")
        sys.exit(1)

    # frontend build
    fe = ROOT / "frontend"
    if which("pnpm") and fe.exists():
        info("building frontend...")
        r = run(["pnpm", "build"], cwd=fe, capture=False)
        if r.returncode != 0:
            print(f"\n{RED}frontend build failed.{RESET}")
            sys.exit(1)

    # start
    print(f"\n{GREEN}{BOLD}Starting…{RESET}")
    print(f"  {CYAN}http://localhost:8001{RESET}       (API)")
    if (ROOT / "frontend" / "out").exists():
        print(f"  {CYAN}http://localhost:8001/app/{RESET}  (UI)")
    print()
    env = os.environ.copy()
    env["PYTHONPATH"] = str(ROOT / "src")
    # subprocess.run (not os.execvpe): process-replacement via execvpe segfaults
    # on this Windows/uv setup once the venv grows a native C-extension dep
    # (reproduced with psycopg2-binary, Phase 9) — uv's own process handoff
    # doesn't survive being exec'd into. A normal child process avoids it and
    # behaves identically for this foreground, single-server use case.
    r = subprocess.run(
        ["uv", "run", "uvicorn", "api:app", "--host", "0.0.0.0", "--port", "8001"],
        cwd=ROOT,
        env=env,
    )
    sys.exit(r.returncode)


# ── main ──────────────────────────────────────────────────────────────────────
def main() -> None:
    parser = argparse.ArgumentParser(description="Check local setup (default) or run the agent")
    parser.add_argument("--run", action="store_true", help="build frontend + apply migrations + start server")
    args = parser.parse_args()

    if args.run:
        do_run()
        return

    print(f"\n{BOLD}=== Setup Check ==={RESET}")
    check_tools()
    check_env()
    check_python_env()
    check_db()
    check_tests()
    check_frontend()
    print()
    if _failures:
        print(f"{RED}{BOLD}{len(_failures)} issue(s) found — fix before running.{RESET}")
        for f in _failures:
            print(f"  {RED}✗{RESET}  {f}")
        sys.exit(1)
    else:
        print(f"{GREEN}{BOLD}All checks passed. Run: python agent.py --run{RESET}\n")


if __name__ == "__main__":
    main()
