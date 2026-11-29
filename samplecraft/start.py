"""Run the workspace and a single local planning worker."""
import argparse
import subprocess
import sys
from pathlib import Path

from .core import Workspace
from .web import server_for


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path(".local/workspace.sqlite3"))
    parser.add_argument("--port", type=int, default=8042)
    args = parser.parse_args()
    database = args.db.resolve()
    with server_for(Workspace(database), args.port) as app:
        worker = subprocess.Popen(
            [sys.executable, "-X", "utf8", "-m", "samplecraft.jobs", "--db", str(database)],
            stdout=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        print(f"SampleCraft AI · http://127.0.0.1:{app.server_port}/", flush=True)
        try:
            app.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            if worker.poll() is None:
                worker.terminate()
                worker.wait(timeout=5)


if __name__ == "__main__":
    main()
