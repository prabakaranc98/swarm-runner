"""Read-only, network-denied macOS process for an agent's private checks."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

# No shell, no inherited API credentials, no writable host paths. Allow only
# the selected executable. Unavailable platforms fail closed.
_PROFILE = """
(version 1)
(deny default)
(allow process-exec (literal (param "PROGRAM")))
(import "dyld-support.sb")
(allow file-map-executable (subpath (param "RUNTIME")) (literal (param "PROGRAM")))
(allow file-read* (literal (param "PROGRAM")) (subpath (param "WORK")) (subpath "/System/Library") (subpath "/usr/lib")
 (subpath "/usr/share") (subpath "/private/var/db/dyld") (subpath "/Library/Apple") (literal "/dev/null") (literal "/dev/urandom") (literal "/dev/random")
 (subpath (param "RUNTIME")) (subpath (param "PREFIX")))
(allow sysctl-read)
"""
_COMMANDS = {"ls", "cat", "head", "tail", "wc", "pwd", "grep", "echo"}
_LIMITS = """import resource,runpy,sys
resource.setrlimit(resource.RLIMIT_CPU,(3,3))
resource.setrlimit(resource.RLIMIT_FSIZE,(0,0))
resource.setrlimit(resource.RLIMIT_NOFILE,(32,32))
sys.argv=sys.argv[1:]
runpy.run_path(sys.argv[0],run_name="__main__")
"""


def checked_command(root: Path, argv: list[str], *, python: bool = False) -> dict:
    if sys.platform != "darwin" or not Path("/usr/bin/sandbox-exec").exists():
        raise ValueError("Private code execution requires the macOS sandbox on this host")
    runtime = Path(sys.base_prefix).resolve()
    if python:
        program = runtime / "Resources/Python.app/Contents/MacOS/Python"
        if not program.is_file():
            program = Path(sys.executable).resolve()
        args = ["-I", "-B", "-S", "-c", _LIMITS, *argv]
    else:
        if not argv or argv[0] not in _COMMANDS:
            raise ValueError("Use one of ls, cat, head, tail, wc, pwd, grep or echo")
        program = next(path for path in (Path("/bin") / argv[0], Path("/usr/bin") / argv[0]) if path.is_file())
        args = argv[1:]
    command = ["/usr/bin/sandbox-exec", "-D", f"WORK={root.resolve()}", "-D", f"PROGRAM={program}",
               "-D", f"RUNTIME={runtime}", "-D", f"PREFIX={sys.base_prefix}", "-p", _PROFILE, str(program), *args]
    with subprocess.Popen(command, cwd=root, env={"LANG": "C.UTF-8", "PATH": "/usr/bin:/bin"},
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as process:
        import selectors
        import os
        import time

        deadline = time.monotonic() + 5
        output = bytearray()
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(process.stdout, selectors.EVENT_READ)
                while selector.select(max(0, deadline - time.monotonic())):
                    part = os.read(process.stdout.fileno(), 4096)
                    if not part:
                        break
                    output.extend(part)
                    if len(output) > 65536:
                        raise ValueError("Private check exceeded output limit")
                    if time.monotonic() >= deadline:
                        raise ValueError("Private check timed out")
                process.wait(timeout=max(0, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            raise ValueError("Private check timed out") from None
        finally:
            if process.poll() is None:
                process.kill()
        text = output.decode("utf-8", "replace").replace(str(root), ".")
        if process.returncode and text.startswith("sandbox-exec:"):
            raise ValueError("Private execution sandbox could not start: " + text[:240].strip())
        return {"exit_code": process.returncode, "stdout": text[:4000], "stderr": "",
                "isolation": "macOS read-only private workspace"}
