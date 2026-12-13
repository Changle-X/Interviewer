"""从仓库目录启动本地应用，由应用读取 secret.toml。"""

import subprocess
import sys
from pathlib import Path


def main():
    return subprocess.call(
        [
            sys.executable,
            "-m",
            "streamlit",
            "run",
            "app.py",
            "--server.address=127.0.0.1",
        ],
        cwd=Path(__file__).resolve().parent,
    )


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(1)
