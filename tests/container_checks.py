"""Run inside the final image as its configured user, without network access."""

import ast
import importlib
import io
import os
from pathlib import Path
import subprocess
import sys
import tempfile


# Run as the image's default user so root cannot hide permission problems.
if os.geteuid() == 0:
    raise RuntimeError("The image must run as a non-root user")

for name in ("hass.py", "predbat.py", "download.py", "startup.py", "apps.yaml", "run.standalone.sh"):
    path = Path("/addon") / name
    if not path.is_file() or not os.access(path, os.R_OK):
        raise RuntimeError(f"Missing or unreadable application file: {path}")

if not os.access("/addon/run.standalone.sh", os.X_OK):
    raise RuntimeError("The entrypoint script must be executable")

# Check bundled application syntax without starting Home Assistant integration.
for path in Path("/addon").glob("*.py"):
    ast.parse(path.read_text(), filename=str(path))

# A real write catches ownership issues that file-mode inspection would miss.
with tempfile.TemporaryDirectory(dir="/config") as directory:
    (Path(directory) / "write-test").write_text("configuration is writable")

# Metadata consistency and actual imports catch different packaging failures.
subprocess.run([sys.executable, "-m", "pip", "check"], check=True)
for module in ("aiofiles", "aiohttp", "aiomqtt", "numpy", "matplotlib", "requests", "ruamel.yaml"):
    importlib.import_module(module)

# Load installed Pillow codec and font extensions, including optional ones.
# Feature detection can silently disable an extension whose library is missing.
pillow = importlib.import_module("PIL")
for extension in Path(pillow.__file__).parent.glob("*.so"):
    name = extension.name.split(".", 1)[0]
    # Predbat renders with Agg and does not use desktop Tk GUI bindings.
    if name != "_imagingtk":
        importlib.import_module(f"PIL.{name}")

import numpy as np
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

# Exercise native numerical, font, and image libraries, rather than imports alone.
np.linalg.solve(np.array([[2.0, 1.0], [1.0, 3.0]]), np.array([1.0, 2.0]))
figure, axes = plt.subplots()
axes.plot([0, 1], [0, 1])
axes.set_title("Predbat container smoke test")
output = io.BytesIO()
figure.savefig(output, format="png")
plt.close(figure)
if not output.getvalue().startswith(b"\x89PNG\r\n\x1a\n"):
    raise RuntimeError("Matplotlib did not render a PNG")

print("Final image dependencies, native libraries, files, and permissions passed")
