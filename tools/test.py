"""Runs all tests in five processes beside each other. Fails if any of them fails.

Usage: uv run tools/test.py
"""

import subprocess
import sys
import tempfile

APP, BASS = "tests/test_app.py", "tests/test_bass.py"
EXTENSION = "tests/test_extension.py"
# Together these are every test, each once. tests/test_app.py must stay in one process, because its
# tests would hear each other's made-up MiniLab.
PARTS = [
    [APP],
    [BASS],
    ["tests", f"--ignore={APP}", f"--ignore={BASS}", f"--ignore={EXTENSION}"],
    [EXTENSION, "-k", "push_to_talk"],
    [EXTENSION, "-k", "not push_to_talk"],
]

running = []
for part in PARTS:
    output = tempfile.TemporaryFile("w+")  # noqa: SIM115 - closed when the script ends
    command = [sys.executable, "-m", "pytest", "-q", "-rs", *part]
    running.append((part, output, subprocess.Popen(command, stdout=output, stderr=output)))

failed = False
for part, output, process in running:
    failed |= process.wait() != 0
    output.seek(0)
    print("==", *part, flush=True)
    print(output.read(), flush=True)
sys.exit("Some tests failed." if failed else 0)
