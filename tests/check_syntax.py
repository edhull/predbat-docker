"""Check Python and shipped shell scripts without executing application code."""

import ast
from pathlib import Path
import subprocess


# Parsing avoids the downloads and process launches in startup modules.
for directory in (Path("predbat/rootfs"), Path("scripts"), Path("tests")):
    for path in directory.rglob("*.py"):
        ast.parse(path.read_text(), filename=str(path))

# Check POSIX wrappers using their real shell, then lint the Bash-only s6 script.
for path in Path("predbat/rootfs").rglob("*.sh"):
    subprocess.run(["sh", "-n", str(path)], check=True)
    subprocess.run(["shellcheck", "--shell=sh", str(path)], check=True)
subprocess.run(["shellcheck", "--shell=bash", "predbat/rootfs/etc/s6-overlay/s6-rc.d/init-predbat/run"], check=True)
# The legacy C-shell wrapper needs a separate syntax checker.
subprocess.run(["tcsh", "-n", "predbat/rootfs/run.csh"], check=True)
