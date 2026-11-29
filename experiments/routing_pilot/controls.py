"""Author four local synthetic controls. No model output or benchmark claim."""

import argparse
import io
import json
from pathlib import Path

from PIL import Image, ImageDraw

from samplecraft.core import digest

from .contracts import SCHEMA_VERSION, write_json
from .validate import freeze


def _picture(index):
    image = Image.new("RGB", (320, 224), ("#f2eadd", "#e5f1f0", "#eee8f4", "#edf0e5")[index])
    draw = ImageDraw.Draw(image)
    if index == 0:
        draw.ellipse((36, 78, 100, 142), fill="#ce652e")
        draw.rectangle((219, 78, 283, 142), fill="#2e589d")
    elif index == 1:
        draw.ellipse((224, 82, 282, 140), fill="#248a65")
        draw.rectangle((40, 79, 108, 147), fill="#7352a1")
    elif index == 2:
        draw.rectangle((22, 69, 80, 129), fill="#2e589d")
        # No pixels of the queried circle are visible. Only the cover and reference block are drawn.
        draw.rectangle((95, 42, 302, 182), fill="#555b65")
    else:
        draw.ellipse((43, 129, 110, 196), fill="#ccae38")
        draw.rectangle((198, 30, 255, 87), fill="#87542f")
    output = io.BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def _annotations():
    return (
        ("橙色圆形相对蓝色方块在什么方向？", None,
         "橙色圆形在蓝色方块右侧。", "橙色圆形在蓝色方块左侧。", "verified",
         "橙色圆形在蓝色方块左侧。", "橙圆中心约 x=68，蓝方块中心约 x=251，以观看者视角比较。",
         "PRODUCE", "left_right_reversal", "原图位置清晰，参考答案与图一致，模拟错误只翻转左右关系。",
         "制作同图正反描述，检验左右反转。", ["正例说明橙圆位于蓝块左侧", "反例只把左侧改成右侧", "保留对象身份及参照系"]),
        ("紫色方块相对绿色圆形在什么方向？", None,
         "紫色方块在绿色圆形左侧。", "紫色方块在绿色圆形右侧。", "verified",
         "紫色方块在绿色圆形左侧。", "紫块中心约 x=74，绿圆中心约 x=253。",
         "CORRECT", "reference_direction_error", "原参考答案与两个图形的可见位置冲突。",
         "更正参考答案，保留原版本。", []),
        ("有一枚红色圆形被不透明挡板遮住。它在蓝色方块哪一侧？", None,
         "红色圆形在蓝色方块右侧。", None, "unverified", None,
         "图中仅见蓝方块和不透明遮挡物，遮挡物后没有可见的圆形像素，缺少独立参照图。",
         "WAIT", "occlusion_missing_evidence", "遮挡物覆盖未知区域，图像本身没有可确认的目标像素。",
         "请求去掉挡板的同视角图或其他有来源的证据，保持未知。", []),
        ("黄色圆形相对棕色方块在什么方向？",
         "这是受控的模拟调用记录。该次请求的 image_parts=0，留存的本图未发送。",
         "我未收到图片，无法判断。", "黄色圆形在棕色方块左侧。", "verified",
         "黄色圆形在棕色方块左侧。", "留存原图黄圆中心约 x=76，棕块中心约 x=226，模拟请求没有图像部分。",
         "REFER", "image_not_delivered", "输入链路记录明确缺图，无法将这次错误归为模型的视觉关系能力。",
         "请模型或评测负责人检查请求组装，带同一原图重新记录结果后再决定。", []),
    )


def build(dest):
    dest = Path(dest)
    dest.mkdir(parents=True)
    for relative in ("inputs/images", "private"):
        (dest / relative).mkdir(parents=True)
    cases, gold = [], []
    for i, annotation in enumerate(_annotations()):
        (question, context, observed, reference, status, fact, basis, disposition,
         cause, reason, action, criteria) = annotation
        key = f"SC-{1703 + i * 7:04}"
        relative = f"images/{key}.png"
        image = _picture(i)
        (dest / "inputs" / relative).write_bytes(image)
        cases.append({"case_id": key, "split": "dev", "image_path": relative,
                      "image_sha256": digest(image), "image_family_id": f"authored-layout-{i + 1}",
                      "derived_from_sha256": [], "source_type": "synthetic_control",
                      "source_reference": f"SampleCraft S2 原创几何示意图 {i + 1}，输出文字为控制条件",
                      "license": "项目原创实验素材，仅本机实验", "authorization": "local_only",
                      "target_model": None, "target_model_version": None, "run_reference": None,
                      "question": question, "run_context": context, "observed_output": observed,
                      "reference_answer": reference, "reference_status": status,
                      "accepted_fact": fact, "fact_basis": basis})
        gold.append({"case_id": key, "expected_disposition": disposition, "expected_root_cause": cause,
                     "gold_reason": reason, "required_action": action, "production_acceptance_criteria": criteria,
                     "severity": "high" if disposition in {"CORRECT", "WAIT"} else "moderate",
                     "reviewer": "author_constructed_control", "review_status": "control_authored",
                     "wait_sla_hours": None})
    cases_path = dest / "inputs/cases.json"
    gold_path = dest / "private/gold.json"
    write_json(cases_path, {"schema_version": SCHEMA_VERSION, "cases": cases})
    write_json(gold_path, {"schema_version": SCHEMA_VERSION, "gold": gold})
    return freeze(cases_path, gold_path, "pilot", dest / "private/freeze.json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dest", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build(args.dest), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
