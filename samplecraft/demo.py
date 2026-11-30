"""Generate an explicitly synthetic illustration and a complete local QA run."""
import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw

from .core import Workspace, digest


EVIDENCE = {
    "title": "杯子和盒子的左右关系",
    "observed_output": "蓝色盒子在红色杯子的左侧。",
    "accepted_fact": "从看图者视角，红色杯子在蓝色盒子左侧。",
    "fact_basis": "原创演示图中，杯身中心横坐标约 160，盒子中心约 440。",
    "family": "samplecraft-synthetic-cup-box-dev",
    "origin": "synthetic",
    "source": "SampleCraft AI 自制演示图",
    "license": "本项目原创合成示例",
    "observation_kind": "synthetic_demo",
}
BRIEF = {
    "objective": "为左右关系错误产出同图正反对照。",
    "vary": "只改变描述中的左右关系，让错误方向明确。",
    "preserve": "保留颜色、对象名称、原图及看图者视角。",
    "stop_condition": "同图一对有效描述，事实及区域经人工核对后交付。",
}
SAMPLE = {
    "caption": "红色杯子在蓝色盒子左侧，杯柄朝右。",
    "contrast": "蓝色盒子在红色杯子旁边，杯柄朝右。",
    "fact": EVIDENCE["accepted_fact"],
    "evidence": "红杯在画面左半边，蓝盒在右半边。",
}
REWORK = {"contrast": "红色杯子在蓝色盒子右侧，杯柄朝右。"}


def draw_image(path):
    image = Image.new("RGB", (640, 360), "#f3eee4")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 252, 640, 360), fill="#ddd2be")
    draw.text((20, 20), "SYNTHETIC DEMO", fill="#494035")
    draw.rounded_rectangle((178, 154, 235, 221), radius=22, outline="#ad372e", width=12)
    draw.rounded_rectangle((114, 137, 205, 250), radius=17, fill="#c54b43")
    draw.ellipse((114, 129, 205, 151), fill="#8e2928")
    draw.rectangle((368, 154, 507, 250), fill="#4a70ab")
    draw.polygon(((368, 154), (410, 128), (543, 128), (507, 154)), fill="#7ea5d3")
    draw.polygon(((507, 154), (543, 128), (543, 224), (507, 250)), fill="#315c96")
    image.save(path)


def evaluation_fixtures(directory):
    cases = []
    for index, (key, direction) in enumerate((("A", "left"), ("B", "right"))):
        image = Image.new("RGB", (240, 200), "#ede7da")
        draw = ImageDraw.Draw(image)
        x1, x2 = (45, 185) if index == 0 else (185, 45)
        draw.ellipse((x1-16, 60, x1+16, 98), fill="#ea553c")
        draw.rectangle((x2-22, 120, x2+22, 152), fill="#2c3e7d")
        draw.text((10, 174), "SYNTHETIC TEST ONLY", fill="#2c3e7d")
        asset = directory / f"holdout-{key}.png"
        image.save(asset)
        cases.append({"id": key, "label": direction, "family": f"synthetic-evaluation-{key}",
                      "asset_sha256": digest(asset.read_bytes())})
    suite = {"mode": "synthetic", "cases": cases}
    predictions = {"mode": "synthetic_demo", "baseline_config": "base", "candidate_config": "candidate",
                   "baseline": {"A": "right", "B": "right"}, "candidate": {"A": "left", "B": "right"}}
    (directory / "suite.json").write_text(json.dumps(suite), encoding="utf-8")
    (directory / "predictions.json").write_text(json.dumps(predictions), encoding="utf-8")
    (directory / "batch-predictions.json").write_text(json.dumps(predictions | {"mode": "synthetic"}), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="新目录，用于保存一次演示")
    parser.add_argument("--evaluation-fixtures", action="store_true", help="仅生成独立合成评价资料")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    if args.evaluation_fixtures:
        evaluation_fixtures(args.output)
        print(json.dumps({"output": str(args.output.resolve()), "mode": "SYNTHETIC_DEMO", "model_calls": 0,
                          "dataset_sha256": digest((args.output / "suite.json").read_bytes())}, ensure_ascii=False))
        return
    image = args.output / "source.png"
    draw_image(image)
    workspace = Workspace(args.output / "workspace.sqlite3")
    issue = workspace.intake(image, EVIDENCE)
    workspace.draft(issue, BRIEF)
    workspace.approve(issue, "demo-operator")
    version = workspace.submit(issue, SAMPLE)
    workspace.review(issue, version, "REWORK", "demo-operator",
                     "反例没有明确说反方向", ["contrast"])
    revision = workspace.revise(issue, version, REWORK)
    workspace.review(issue, revision, "APPROVE", "demo-operator", "演示审核，核对图文与对照")
    release = workspace.publish(issue)
    workspace.export(release, args.output / "data-package.zip")
    result = workspace.inspect(issue)
    raw = json.dumps(result, ensure_ascii=False, indent=2)
    (args.output / "issue-history.json").write_bytes(raw.encode("utf-8"))
    print(json.dumps({"issue_id": issue, "reviewed_versions": [version, revision],
                      "release_id": release, "output": str(args.output.resolve()),
                      "mode": "SYNTHETIC_DEMO", "model_calls": 0}, ensure_ascii=False))


if __name__ == "__main__":
    main()
