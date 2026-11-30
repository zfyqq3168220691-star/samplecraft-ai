"""Run the workspace and a single local planning worker."""
import argparse
import subprocess
import sys
from pathlib import Path

from .core import Workspace
from .store import CollaborativeWorkspace
from .admin import legacy_allowed
from .web import server_for


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path)
    parser.add_argument("--port", type=int, default=8042)
    parser.add_argument("--legacy", action="store_true", help="仅可用于尚未升级的本机单人库")
    args = parser.parse_args()
    database = (args.db or Path(".local/workspace.sqlite3" if args.legacy else ".local/team/workspace.sqlite3")).resolve()
    if args.legacy and not legacy_allowed(database):
        parser.error("协作数据库不能通过无登录模式启动")
    workspace = Workspace(database) if args.legacy else CollaborativeWorkspace(database)
    with server_for(workspace, args.port, collaboration=not args.legacy) as app:
        worker = subprocess.Popen(
            [sys.executable, "-X", "utf8", "-m", "samplecraft.jobs", "--db", str(database)]
            + ([] if args.legacy else ["--templates-only"]),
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
