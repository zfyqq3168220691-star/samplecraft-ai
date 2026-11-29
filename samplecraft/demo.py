"""Generate an explicitly synthetic illustration and a complete local QA run."""
import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw

from .core import Workspace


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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="新目录，用于保存一次演示")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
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
