"""Run commands in a site folder: timeout, minimal environment (no secrets), captured output."""
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

# Enough for node/npm on Windows and POSIX; nothing else (API keys, tokens) is passed through.
KEEP_ENV = ("PATH", "PATHEXT", "SYSTEMROOT", "SYSTEMDRIVE", "COMSPEC", "WINDIR", "TEMP", "TMP",
            "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "PROGRAMFILES", "LANG")


@dataclass
class RunResult:
    cmd: list[str]
    code: int | None  # None = timed out
    output: str

    @property
    def ok(self) -> bool:
        return self.code == 0


def run(cmd: list[str], cwd: Path, timeout: float = 300, extra_env: dict[str, str] | None = None) -> RunResult:
    env = {k: v for k, v in os.environ.items() if k.upper() in KEEP_ENV}
    env.update(CI="1", ASTRO_TELEMETRY_DISABLED="1", NO_COLOR="1", **(extra_env or {}))
    exe = shutil.which(cmd[0], path=env.get("PATH")) or cmd[0]  # resolves npm -> npm.cmd on Windows
    try:
        p = subprocess.run([exe, *cmd[1:]], check=False, cwd=cwd, env=env, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout)
        return RunResult(cmd, p.returncode, p.stdout + p.stderr)
    except subprocess.TimeoutExpired as e:
        out = (e.stdout or b"").decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
        return RunResult(cmd, None, out + f"\n[timed out after {timeout}s]")
