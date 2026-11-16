"""Build/install Core Py in isolation, then check pure contracts with pytest."""

import os
import subprocess
import sys
import venv
from pathlib import Path


def main():
    root = Path(__file__).resolve().parents[1]
    build = Path(sys.argv[1]).resolve()
    environment = build / "python-env"
    if not (environment / "pyvenv.cfg").exists():
        venv.EnvBuilder(with_pip=True).create(environment)
    python = environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    env.pop("PYTHONHOME", None)

    def run(*args):
        subprocess.run([str(x) for x in args], env=env, cwd=build, check=True)

    run(python, "-m", "pip", "install", "--force-reinstall", root, "pytest>=8")
    run(python, "-m", "pip", "check")
    run(
        python,
        "-I",
        "-c",
        "import gyldan_core, sys; assert 'pytest' not in sys.modules",
    )
    run(
        python,
        "-m",
        "pytest",
        "-q",
        "--import-mode=importlib",
        "-p",
        "no:cacheprovider",
        root / "tests",
    )


if __name__ == "__main__":
    main()
