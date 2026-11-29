"""Command line entry point. All commands run locally."""
import argparse
import json
import sys
from pathlib import Path

from .core import Workspace, WorkflowError


def read_object(path):
    value = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise WorkflowError("输入必须为 JSON 对象")
    return value


def parser():
    app = argparse.ArgumentParser(prog="samplecraft", description="SampleCraft AI 图文数据生产")
    app.add_argument("--db", default=".local/workspace.sqlite3", help="SQLite 工作区文件")
    commands = app.add_subparsers(dest="command", required=True)

    command = commands.add_parser("intake", help="导入静态图与问题记录")
    command.add_argument("image")
    command.add_argument("json")

    for name in ("draft", "submit"):
        command = commands.add_parser(name)
        command.add_argument("issue")
        command.add_argument("json")

    command = commands.add_parser("approve")
    command.add_argument("issue")
    command.add_argument("--actor", required=True)

    command = commands.add_parser("review")
    command.add_argument("issue")
    command.add_argument("version", type=int)
    command.add_argument("decision", choices=["APPROVE", "REWORK"])
    command.add_argument("--actor", required=True)
    command.add_argument("--reason", required=True)
    command.add_argument("--field", action="append", default=[])

    command = commands.add_parser("revise")
    command.add_argument("issue")
    command.add_argument("version", type=int)
    command.add_argument("json")

    for name in ("inspect", "publish"):
        commands.add_parser(name).add_argument("issue")

    command = commands.add_parser("export")
    command.add_argument("release")
    command.add_argument("output")
    return app


def main():
    args = parser().parse_args()
    try:
        workspace = Workspace(args.db)
        match args.command:
            case "intake":
                result = {"issue_id": workspace.intake(args.image, read_object(args.json))}
            case "draft":
                workspace.draft(args.issue, read_object(args.json))
                result = {"state": "DRAFT"}
            case "approve":
                workspace.approve(args.issue, args.actor)
                result = {"state": "APPROVED"}
            case "submit":
                result = {"version": workspace.submit(args.issue, read_object(args.json))}
            case "review":
                workspace.review(args.issue, args.version, args.decision, args.actor, args.reason, args.field)
                result = {"version": args.version, "decision": args.decision}
            case "revise":
                result = {"version": workspace.revise(args.issue, args.version, read_object(args.json))}
            case "inspect":
                result = workspace.inspect(args.issue)
            case "publish":
                result = {"release_id": workspace.publish(args.issue)}
            case "export":
                workspace.export(args.release, args.output)
                result = {"path": str(Path(args.output).resolve())}
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (WorkflowError, OSError, ValueError) as err:
        print(f"无法完成：{err}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
