"""Run automatic checks by layer and retain browser artifacts in .local/qa."""
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
import zipfile
from collections import Counter
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from samplecraft.core import Workspace
from samplecraft.batches import demo_records
from samplecraft.demo import draw_image
from samplecraft.web import server_for


def fixtures(directory):
    draw_image(directory / "source.png")
    batch_records = []
    for image, record in demo_records():
        (directory / record["image_file"]).write_bytes(image)
        batch_records.append(record)
    (directory / "batch-records.json").write_bytes(json.dumps(batch_records, ensure_ascii=False).encode())
    cases = []
    for i, (name, label) in enumerate((("A", "left"), ("B", "right"))):
        image = Image.new("RGB", (240, 200), "#ede7da")
        draw = ImageDraw.Draw(image)
        x1, x2 = (45, 185) if i == 0 else (185, 45)
        draw.ellipse((x1-16, 60, x1+16, 98), fill="#ea553c")
        draw.rectangle((x2-22, 120, x2+22, 152), fill="#2c3e7d")
        buf = io.BytesIO()
        image.save(buf, format="PNG")
        content = buf.getvalue()
        (directory / f"holdout-{name}.png").write_bytes(content)
        cases.append({"id": name, "label": label, "family": f"qa-family-{name}",
                      "asset_sha256": hashlib.sha256(content).hexdigest()})
    (directory / "suite.json").write_text(json.dumps({"cases": cases}), encoding="utf-8")
    (directory / "predictions.json").write_text(json.dumps({
        "mode": "synthetic_demo", "baseline_config": "base", "candidate_config": "candidate",
        "baseline": {"A": "right", "B": "right"}, "candidate": {"A": "left", "B": "right"},
    }), encoding="utf-8")


def browser_check(directory):
    edge = os.getenv("SAMPLECRAFT_EDGE_PATH")
    if not edge:
        edge = str(Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)"))
                   / "Microsoft/Edge/Application/msedge.exe")
    fixtures(directory)
    db = directory / "browser.sqlite3"
    env = {**os.environ, "SAMPLECRAFT_LOCAL_MODEL": ""}
    with server_for(Workspace(db), 0) as app:
        server = threading.Thread(target=app.serve_forever, daemon=True)
        server.start()
        try:
            with (directory / "worker.log").open("wb") as worker_log:
                worker = subprocess.Popen(
                    [sys.executable, "-X", "utf8", "-m", "samplecraft.jobs", "--db", str(db)],
                    cwd=ROOT, env=env, stdout=worker_log, stderr=worker_log,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                try:
                    output = subprocess.run(
                        ["node", str(ROOT / "tests/browser.mjs"),
                         f"http://127.0.0.1:{app.server_port}/", str(directory),
                         sys.executable, str(db), edge],
                        check=True, cwd=ROOT, env=env, capture_output=True, encoding="utf-8",
                        timeout=90,
                    )
                finally:
                    worker.terminate()
                    worker.wait(timeout=5)
        finally:
            app.shutdown()
            server.join()
    result = json.loads(output.stdout.strip())
    with zipfile.ZipFile(directory / "browser-delivery.zip") as artifact:
        manifest = json.loads(artifact.read("manifest.json"))
        image = artifact.read(manifest["asset_path"])
        assert image == (directory / "source.png").read_bytes()
        assert hashlib.sha256(image).hexdigest() == manifest["asset_sha256"]
        assert manifest["sample_version"] == 2
        assert manifest["source"]["observation_kind"] == "synthetic_demo"
    result["zip_asset_and_version_verified"] = True
    with zipfile.ZipFile(directory / "browser-batch.zip") as artifact:
        manifest = json.loads(artifact.read("manifest.json"))
        assert [member["version"] for member in manifest["members"]] == [2, 1]
        for index, item in enumerate(manifest["members"], 1):
            content = artifact.read(item["asset_path"])
            assert content == (directory / f"evidence-{index}.png").read_bytes()
            assert hashlib.sha256(content).hexdigest() == item["asset_sha256"]
    result["batch"]["zip_assets_and_versions_verified"] = True
    return result


def cases_of(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from cases_of(item)
        else:
            yield item


def main():
    qa = ROOT / ".local" / "qa"
    qa.mkdir(parents=True, exist_ok=True)
    directory = Path(tempfile.mkdtemp(prefix="run-", dir=qa))
    print(f"Report files: {directory}", flush=True)
    suite = unittest.TestSuite([
        unittest.TestLoader().discover(str(ROOT / "tests")),
        unittest.TestLoader().discover(str(ROOT / "experiments/routing_pilot/tests")),
    ])
    layers = Counter(type(test).__name__ for test in cases_of(suite))
    if not layers:
        raise RuntimeError("No tests were discovered")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    report = {"layers": dict(layers), "tests_run": result.testsRun,
              "test_failures": len(result.failures), "test_errors": len(result.errors),
              "browser": None, "paid_model_requests": 0, "real_model_effect": "NOT_RUN"}
    try:
        if result.wasSuccessful():
            report["browser"] = browser_check(directory)
    except subprocess.CalledProcessError as exc:
        report["browser"] = {"status": "FAIL", "stderr": exc.stderr, "stdout": exc.stdout}
        print(exc.stderr, file=sys.stderr)
    except Exception as exc:
        report["browser"] = {"status": "FAIL", "error": str(exc)}
        print(str(exc), file=sys.stderr)
    report["status"] = "PASS" if (
        result.wasSuccessful() and report["browser"] and report["browser"]["status"] == "PASS"
    ) else "FAIL"
    (directory / "report.json").write_bytes(json.dumps(report, ensure_ascii=False, indent=2).encode())
    print(json.dumps(report, ensure_ascii=False), flush=True)
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
