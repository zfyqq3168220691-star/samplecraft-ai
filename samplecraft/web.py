"""Local single-operator web application."""
import argparse
import base64
import binascii
import json
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from . import batches, evaluation, jobs
from .core import MAX_IMAGE_BYTES, Workspace, WorkflowError

STATIC = Path(__file__).with_name("static")
MAX_BODY = (MAX_IMAGE_BYTES * 4 // 3) + 128_000
ID = r"([0-9a-f]{32})"


class UnknownRoute(Exception):
    pass


def server_for(workspace, port=8042):
    class Handler(BaseHTTPRequestHandler):
        def send(self, status, content, content_type, **headers):
            self.send_response(status)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("Content-Type", content_type)
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; img-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'")
            for key, value in headers.items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(content)

        def json_response(self, status, data):
            self.send(status, json.dumps(data, ensure_ascii=False).encode("utf-8"),
                      "application/json; charset=utf-8")

        def local_host(self):
            return self.headers.get("Host") == f"127.0.0.1:{self.server.server_port}"

        def route(self):
            if not self.local_host():
                self.json_response(403, {"error": "请使用本机 127.0.0.1 地址"})
                return
            path = urlsplit(self.path).path
            try:
                if self.command == "POST":
                    if self.headers.get("X-SampleCraft") != "1" or self.headers.get("Origin") not in (
                        None, f"http://127.0.0.1:{self.server.server_port}"
                    ):
                        self.json_response(403, {"error": "请求来源不符"})
                        return
                    if self.headers.get_content_type() != "application/json":
                        raise WorkflowError("此接口需要 JSON")
                    size = int(self.headers.get("Content-Length", "0"))
                    if not 0 < size <= MAX_BODY:
                        raise WorkflowError("请求为空或超过上传上限")
                    data = json.loads(self.rfile.read(size))
                    if not isinstance(data, dict):
                        raise WorkflowError("请求必须为对象")
                    self.json_response(200, self.post(path, data))
                else:
                    self.get(path)
            except UnknownRoute:
                self.json_response(404, {"error": "找不到该页面"})
            except (ValueError, TypeError, KeyError, binascii.Error) as exc:
                msg = str(exc) if isinstance(exc, WorkflowError) else "请求字段或格式有误"
                self.json_response(400, {"error": msg})

        do_GET = route
        do_POST = route

        def get(self, path):
            if path == "/favicon.ico":
                self.send(204, b"", "image/x-icon")
                return
            static = {
                "/": ("batch.html", "text/html"), "/single": ("index.html", "text/html"),
                "/app.js": ("app.js", "text/javascript"), "/style.css": ("style.css", "text/css"),
                "/batch.js": ("batch.js", "text/javascript"), "/batch.css": ("batch.css", "text/css"),
            }
            if path in static:
                filename, content_type = static[path]
                self.send(200, (STATIC / filename).read_bytes(), content_type + "; charset=utf-8")
                return
            if path == "/api/issues":
                self.json_response(200, {"issues": workspace.list_issues(),
                    "local_model": bool(os.getenv("SAMPLECRAFT_LOCAL_MODEL", "").strip())})
                return
            if path == "/api/iterations":
                self.json_response(200, batches.overview(workspace))
                return
            if path == "/api/iteration-example":
                self.send(200, batches.example_bundle(), "application/zip",
                          **{"Content-Disposition": 'attachment; filename="samplecraft-import-example.zip"'})
                return
            match = re.fullmatch(f"/api/iterations/{ID}(?:/(zip))?", path)
            if match:
                iteration, action = match.groups()
                if action:
                    self.send(200, batches.bundle(workspace, iteration), "application/zip",
                              **{"Content-Disposition": f'attachment; filename="batch-{iteration[:8]}.zip"'})
                else:
                    self.json_response(200, batches.inspect(workspace, iteration))
                return
            match = re.fullmatch(f"/api/issues/{ID}(?:/(image))?", path)
            if match:
                issue_id, media = match.groups()
                if media:
                    ext, content = workspace.asset(issue_id)
                    self.send(200, content, "image/" + ("jpeg" if ext == "jpg" else ext))
                    return
                issue = workspace.inspect(issue_id)
                issue["jobs"] = jobs.history(workspace, issue_id)
                self.json_response(200, issue)
                return
            match = re.fullmatch(f"/api/releases/{ID}/(zip|evaluations)", path)
            if match:
                release, action = match.groups()
                if action == "zip":
                    self.send(200, workspace.bundle(release), "application/zip",
                              **{"Content-Disposition": f'attachment; filename="samplecraft-{release[:8]}.zip"'})
                else:
                    self.json_response(200, evaluation.inspect(workspace, release))
                return
            raise UnknownRoute

        def post(self, path, data):
            if path == "/api/issues":
                encoded = data["image"]
                if not isinstance(encoded, str):
                    raise WorkflowError("请选择图片")
                content = base64.b64decode(encoded, validate=True)
                return {"id": workspace.intake_bytes(content, data)}
            if path == "/api/iterations":
                return {"id": batches.create(workspace, data)}
            if path == "/api/iteration-demo":
                return {"id": batches.demo(workspace)}
            match = re.fullmatch(f"/api/iterations/{ID}/([a-z-]+)", path)
            if match:
                iteration, action = match.groups()
                if action == "import-item":
                    return batches.import_item(workspace, iteration,
                                               base64.b64decode(data["image"], validate=True), data)
                if action == "publish":
                    return {"id": batches.publish(workspace, iteration)}
                actions = {"declare-import": batches.declare_import, "diagnose": batches.diagnose, "correct": batches.correct,
                           "plan": batches.save_plan, "approve": batches.approve, "handoff": batches.handoff}
                if action not in actions:
                    raise UnknownRoute
                actions[action](workspace, iteration, data)
                return {"ok": True}
            match = re.fullmatch(f"/api/issues/{ID}/([a-z-]+)", path)
            if match:
                issue, action = match.groups()
                if action == "hold":
                    workspace.set_hold(issue, data["reason"])
                elif action == "supply":
                    workspace.supply_facts(issue, data)
                elif action == "job":
                    mode = data["mode"]
                    if mode == "local_model" and not os.getenv("SAMPLECRAFT_LOCAL_MODEL", "").strip():
                        raise WorkflowError("本机视觉模型尚未配置")
                    return {"id": jobs.enqueue(workspace, issue, mode)}
                elif action == "cancel-job":
                    jobs.cancel(workspace, issue, data["job_id"])
                elif action == "draft":
                    workspace.draft(issue, data)
                elif action == "approve":
                    workspace.approve(issue, data["actor"])
                elif action == "submit":
                    return {"version": workspace.submit(issue, data)}
                elif action == "review":
                    version = data["version"]
                    if type(version) is not int or not isinstance(data["fields"], list):
                        raise WorkflowError("版本或返工范围无效")
                    workspace.review(issue, version, data["decision"], data["actor"], data["reason"], data["fields"])
                elif action == "revise":
                    if type(data["version"]) is not int or not isinstance(data["changes"], dict):
                        raise WorkflowError("修改内容或版本无效")
                    return {"version": workspace.revise(issue, data["version"], data["changes"])}
                elif action == "publish":
                    return {"id": workspace.publish(issue)}
                else:
                    raise UnknownRoute
                return {"ok": True}
            match = re.fullmatch(f"/api/releases/{ID}/(evaluation|decision)", path)
            if match:
                release, action = match.groups()
                if action == "evaluation":
                    return {"id": evaluation.request(workspace, release, data)}
                evaluation.decide(workspace, data["run_id"], release, data["decision"],
                                  data["actor"], data["reason"])
                return {"ok": True}
            raise UnknownRoute

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main():
    parser = argparse.ArgumentParser(description="SampleCraft AI 工作台")
    parser.add_argument("--db", default=".local/workspace.sqlite3")
    parser.add_argument("--port", type=int, default=8042)
    args = parser.parse_args()
    with server_for(Workspace(args.db), args.port) as app:
        print(f"SampleCraft AI · http://127.0.0.1:{app.server_port}", flush=True)
        try:
            app.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
