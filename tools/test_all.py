"""Run automatic checks by layer and retain browser artifacts in .local/qa."""
import hashlib
import json
import os
import random
import subprocess
import sys
import tempfile
import threading
import unittest
import zipfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from samplecraft.core import Workspace
from samplecraft.admin import demo
from samplecraft import identity,experience
from samplecraft.batches import demo_records
from samplecraft.demo import draw_image, evaluation_fixtures
from samplecraft.store import CollaborativeWorkspace
from samplecraft.web import server_for
from experiments.routing_pilot import acquire, contracts, human_review


def review_fixture(directory):
    from PIL import Image

    sources = []
    for index in range(3):
        rng = random.Random(index)
        filename = f"review-image-{index}.png"
        Image.frombytes("RGB", (64, 64), rng.randbytes(64 * 64 * 3)).save(directory / filename)
        sources.append(dict(candidate_id=f"SC-{9201+index}", filename=filename, source_url=f"https://example.org/fixture/{index}",
            dataset="synthetic fixture", dataset_version="test", license="fixture permission", attribution="test generator",
            license_evidence="test creation", external_permission=None, scope="left_right", question_draft="待人工审核",
            family_hint=f"fixture-{index}"))
    sheet, root = directory / "review-sources.json", directory / "review-candidates"
    contracts.write_json(sheet, sources)
    acquire.import_images(sheet, root)
    acquire.partition(root, ["SC-9203"])
    return human_review.server(human_review.ReviewWorkspace(root, "dev"))


def fixtures(directory):
    draw_image(directory / "source.png")
    batch_records = []
    for image, record in demo_records():
        (directory / record["image_file"]).write_bytes(image)
        batch_records.append(record)
    (directory / "batch-records.json").write_bytes(json.dumps(batch_records, ensure_ascii=False).encode())
    evaluation_fixtures(directory)


def browser_check(directory):
    edge = os.getenv("SAMPLECRAFT_EDGE_PATH")
    if not edge:
        edge = str(Path(os.environ.get("ProgramFiles(x86)", "C:/Program Files (x86)"))
                   / "Microsoft/Edge/Application/msedge.exe")
    fixtures(directory)
    db = directory / "browser.sqlite3"
    team_db = directory / "team-browser.sqlite3"
    team_workspace = CollaborativeWorkspace(team_db)
    project, roster = demo(team_workspace)
    with team_workspace.write() as conn:
        manager=next(row for row in roster if row['role']=='project_admin')['id']
        other_project=identity.create_project(conn,manager,'导航隔离测试项目')
        identity.add_member(conn,manager,other_project,next(row for row in roster if row['role']=='operations')['id'],'operations')
    env = {**os.environ, "SAMPLECRAFT_LOCAL_MODEL": "", "SAMPLECRAFT_ENABLE_LIVE_MODEL": "0"}
    review, review_token = review_fixture(directory)
    experience_workspace=CollaborativeWorkspace(directory/'experience.sqlite3')
    experience_record,experience_roster=experience.seed(experience_workspace)
    with server_for(Workspace(db), 0) as app, server_for(team_workspace, 0, collaboration=True) as team, review, server_for(experience_workspace,0,collaboration=True) as experience_server:
        server = threading.Thread(target=app.serve_forever, daemon=True)
        team_server = threading.Thread(target=team.serve_forever, daemon=True)
        review_server = threading.Thread(target=review.serve_forever, daemon=True)
        server.start()
        team_server.start()
        review_server.start()
        experience_thread=threading.Thread(target=experience_server.serve_forever,daemon=True); experience_thread.start()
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
                         sys.executable, str(db), edge, f"http://127.0.0.1:{team.server_port}/", str(team_db),
                         f"http://127.0.0.1:{review.server_port}/#{review_token}",f"http://127.0.0.1:{experience_server.server_port}/"],
                        check=True, cwd=ROOT, env={**env, "SAMPLECRAFT_TEST_TEAM": json.dumps({"project": project, "roster": roster, "other_project":other_project}),
                            'SAMPLECRAFT_TEST_EXPERIENCE':json.dumps({'record':experience_record,'roster':experience_roster})},
                        capture_output=True, encoding="utf-8", timeout=220,
                    )
                finally:
                    worker.terminate()
                    worker.wait(timeout=5)
        finally:
            app.shutdown()
            server.join()
            team.shutdown()
            team_server.join()
            review.shutdown()
            review_server.join()
            experience_server.shutdown(); experience_thread.join()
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
