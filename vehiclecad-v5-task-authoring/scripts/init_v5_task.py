#!/usr/bin/env python3
"""Create a VehicleCAD-Bench V5 four-part authoring scaffold.

Python 3.10+ standard library only. The generated files are structural examples,
not engineering-ready positive controls or validated physical task assets.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
from typing import Any


SKILL_ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = SKILL_ROOT / "templates"
TASK_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,127}$")
FAMILIES = ("T1", "T2", "T3", "T4")
TIERS = ("L1", "L2", "L3", "L4")
TRACKS = ("main", "advanced_hpdc")


def _write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")


def _write_json(path: Path, payload: Any) -> None:
    _write_text(path, json.dumps(payload, ensure_ascii=False, indent=2) + "\n")


def _public_family_section(family: str) -> str:
    sections = {
        "T1": (
            "## 工程图输入结构\n\n"
            "正式资产应包含全标注正交视图、剖视图和辅助斜视图，至少一处非正交基准或辅助视图斜孔，"
            "并用结构化尺寸转录说明全部受控尺寸、公差与 ECO 原始范围。图纸只表达几何要求，不给出解答的派生过程。\n"
        ),
        "T2": (
            "## 子总成输入结构\n\n"
            "正式资产应包含真实弯曲、非平行邻件及禁入包络，并说明曲面贴合、标准紧固件、扳手操作和避让职责。"
            "公开几何探测量测按精确边界表面进行，邻件的开放壳属性要明示。\n"
        ),
        "T3": (
            "## 双父件输入结构\n\n"
            "`parent_a.py` 与 `parent_b.py` 为可编辑原生单件父件，分别返回 `Solid`。最终联建接口另须返回包含 `PARENT_A` 和 `PARENT_B` 的字典。"
            "两份父件对后续变更通知单盲写；骨架演示料厚分别为 0.7 mm 和 1.0 mm，正式项目按真实工艺重设。"
            "至少两处非共享锁定基准须逐件编号、注明 owner，不能用同一个全局平移代替双件联动。"
            "周边开放壳邻件需独立标记其避让职责。\n"
        ),
        "T4": (
            "## 结构力学输入结构\n\n"
            "正式资产应包括真实包装与安装边界、材料本构、MassCap、最小壁厚、非零有效面积固定区与加载区，"
            "以及至少两组非共线载荷。候选目标件必须是水密单连通实体；最多开放四次公开名义 FEA 量测。"
            "本骨架没有虚构求解结果，正式项目必须附真实多工况物理报告。\n"
        ),
    }
    return sections[family]


def _asset_rows(family: str) -> str:
    rows = {
        "T1": (
            "| `drawings/` | 工程图 | 正式项目加入多视图、剖视和辅助斜视图；骨架不虚构图纸 |\n"
            "| `dimensions.json` | 标注转录 | 正式项目加入原始尺寸、公差与基准，不含派生解答 |"
        ),
        "T2": (
            "| `neighbors/` | 真实邻件 | 正式项目加入清洗后的弯曲非平行邻件和明确的壳/实体类别 |\n"
            "| `keepouts/` | 禁入边界 | 正式项目加入避让包络与语义级操作方向 |"
        ),
        "T3": (
            "| `parent_a.py` | 公开父件 A | 原生单件返回；料厚与非共享锁区由正式项目校准 |\n"
            "| `parent_b.py` | 公开父件 B | 原生单件返回；独立锚点不得由 A 代持 |\n"
            "| `neighbors/` | 周边邻件 | 正式项目加入周边开放壳及清洗清单 |"
        ),
        "T4": (
            "| `packaging/` | 包装环境 | 正式项目加入真实包络、安装和避让边界 |\n"
            "| `loads.json` | 载荷与边界条件 | 正式项目加入材料、非共线载荷、非零面积 ROI 与名义 FEA 接口 |"
        ),
    }
    return rows[family]


def _t4_public_section() -> str:
    return (
        "### REQ-07 — 多工况力学与质量\n"
        '<a id="REQ-07"></a>\n\n'
        "在全部公开及变更状态下满足两组非共线载荷的最大位移、P99 应力、MassCap、最小壁厚和维修走廊职责。"
        "固定与施加载荷面须为非零有效面积；Main 与 advanced_hpdc 独立成题。"
    )


def _render_public_task(task_id: str, family: str, tier: str, track: str) -> str:
    text = (TEMPLATES / "public_task_template.md").read_text(encoding="utf-8")
    text = re.sub(
        r"<!-- AUTHOR-ONLY-START.*?AUTHOR-ONLY-END -->\s*",
        "",
        text,
        flags=re.DOTALL,
    )
    if family == "T3":
        text = text.replace(
            "骨架演示的名义包络为 `60 × 40 × 6 mm`，通用最小壁厚为 `3.0 mm`；作者必须用真实标注替换这些演示值。",
            "骨架演示的两份父件料厚为 `0.7 mm` 和 `1.0 mm`；作者须按真实实体化工艺替换演示料厚和名义尺寸。",
        )
    replacements = {
        "{{TASK_ID}}": task_id,
        "{{FAMILY}}": f"V5_{family}",
        "{{TIER}}": tier,
        "{{TRACK}}": track,
        "{{TARGET_RETURN}}": "dict[str, Solid]" if family == "T3" else "Solid",
        "{{PART_IDS}}": "PARENT_A, PARENT_B" if family == "T3" else "TARGET",
        "{{PUBLIC_ASSET_ROWS}}": _asset_rows(family),
        "{{FAMILY_PUBLIC_SECTION}}": _public_family_section(family),
        "{{T4_PUBLIC_SECTION}}": _t4_public_section() if family == "T4" else "",
    }
    for token, value in replacements.items():
        text = text.replace(token, value)
    if "{{" in text or "AUTHOR-ONLY" in text:
        raise RuntimeError("Unrendered public task template token")
    return text


def _contract(task_id: str, family: str, tier: str, track: str) -> dict[str, Any]:
    contract = json.loads(
        (TEMPLATES / "private_contract_template.json").read_text(encoding="utf-8")
    )
    contract["task_id"] = task_id
    contract["family"] = f"V5_{family}"
    contract["tier"] = tier
    contract["track"] = track
    contract["difficulty"].update(
        {
            "D_struct": 3 if family in ("T3", "T4") else 1,
            "D_tight": 3 if family == "T4" else (2 if family == "T2" else 1),
            "D_deriv": 3 if family in ("T2", "T3") else 2,
        }
    )
    if family == "T3":
        contract["target"] = {
            "return_kind": "multipart",
            "part_ids": ["PARENT_A", "PARENT_B"],
            "watertight": True,
            "single_connected": True,
        }
        gauges = contract["gauges"]
        gauges[0].update(
            {
                "semantic_id": "multipart.body.required_part_count",
                "metric": "required_part_id_count",
                "admissible_interval": [2, 2],
                "physical_scale": {
                    "reference_value": 2.0,
                    "comparison_tolerance": 0.0,
                },
                "measurement_note": "核对两个声明 part ID 且各自返回水密单连通实体，拒绝空字典。",
            }
        )
        gauges[1].update(
            {
                "semantic_id": "multipart.parent_a.gauge_thickness",
                "metric": "parent_a_sheet_gauge_thickness",
                "admissible_interval": [0.65, 0.75],
                "physical_scale": {
                    "reference_value": 0.7,
                    "comparison_tolerance": 0.005,
                },
                "measurement_note": "骨架父件 A 料厚演示；正式项目按盲写父件与 ECN 明确料厚。",
            }
        )
        gauges[3].update(
            {
                "semantic_id": "multipart.lap.projected_area",
                "metric": "projected_lap_contact_area",
                "unit": "mm2",
                "admissible_interval": [100.0, 5000.0],
                "physical_scale": {
                    "reference_value": 240.0,
                    "comparison_tolerance": 0.5,
                },
                "measurement_note": "仅演示面分割不变的搭接量规；正式项目须按真实 ECN 搭接区重设。",
            }
        )
    if family == "T4":
        contract["gauges"].append(
            {
                "semantic_id": "solid.cae.loadcase_p99_stress",
                "metric": "maximum_case_p99_von_mises_stress",
                "unit": "MPa",
                "admissible_interval": [0.0, 165.0],
                "physical_scale": {
                    "reference_value": 165.0,
                    "comparison_tolerance": 0.5,
                },
                "harness_layer": "H5",
                "public_requirement_ref": "task.md#REQ-07",
                "applies_to": ["nominal", "single_change", "joint_duty"],
                "measurement_note": "结构演示；正式题逐工况并补位移、质量、壁厚、走廊和端口响应量规。",
            }
        )
    return contract


def _eco_parameters() -> dict[str, Any]:
    return {
        "coordinate_frame": "AUTHOR_REPLACE_WITH_PUBLIC_DATUM_FRAME",
        "length_unit": "mm",
        "parameters": [
            {
                "name": "slot_a_delta_mm",
                "unit": "mm",
                "nominal": 0.0,
                "min": -5.0,
                "max": 5.0,
                "meaning": "公开接口 A 的增量；真实基准与方向由作者补充。",
            },
            {
                "name": "port_b_delta_mm",
                "unit": "mm",
                "nominal": 0.0,
                "min": -3.0,
                "max": 3.0,
                "meaning": "公开接口 B 的增量；真实联动职责由作者补充。",
            },
        ],
    }


def _alternate_single() -> str:
    return '''"""Heterogeneous structural stand-in; replace with an independent real witness."""

from dataclasses import dataclass
from build123d import Solid


@dataclass
class Params:
    slot_a_delta_mm: float = 0.0
    port_b_delta_mm: float = 0.0
    wall_mm: float = 6.0


def build(params: Params = Params()) -> Solid:
    """Use a different topology and feature tree, not merely renamed variables."""
    outer = Solid.make_cylinder(24.0 + params.port_b_delta_mm, params.wall_mm)
    service_opening = Solid.make_cylinder(
        5.1 + params.slot_a_delta_mm * 0.01, params.wall_mm
    )
    return outer - service_opening
'''


def _alternate_multipart() -> str:
    return '''"""Heterogeneous T3 structural stand-in; author real independent solids."""

from dataclasses import dataclass
from build123d import Solid


@dataclass
class Params:
    slot_a_delta_mm: float = 0.0
    port_b_delta_mm: float = 0.0
    parent_a_thickness_mm: float = 0.7
    parent_b_thickness_mm: float = 1.0


def build(params: Params = Params()) -> dict[str, Solid]:
    """The real witness must preserve two distinct non-shared locked datums."""
    parent_a = Solid.make_cylinder(
        20.0 + params.slot_a_delta_mm, params.parent_a_thickness_mm
    )
    parent_b = Solid.make_cylinder(
        12.0 + params.port_b_delta_mm, params.parent_b_thickness_mm
    )
    return {"PARENT_A": parent_a, "PARENT_B": parent_b}
'''


def _negative_demonstration(defect_id: str, expected_layer: str, multipart: bool) -> str:
    interface = "dict[str, Solid]" if multipart else "Solid"
    extra_params = (
        "    parent_a_thickness_mm: float = 0.7\n"
        "    parent_b_thickness_mm: float = 1.0\n"
        if multipart
        else "    wall_mm: float = 6.0\n"
    )
    if multipart:
        body = (
            "    parent_a = Solid.make_box(60.0, 40.0, params.parent_a_thickness_mm)\n"
            "    parent_b = Solid.make_box(40.0, 24.0, params.parent_b_thickness_mm)\n"
            '    return {"PARENT_A": parent_a, "PARENT_B": parent_b}\n'
        )
    else:
        body = "    return Solid.make_box(60.0, 40.0, params.wall_mm)\n"
    return (
        f'"""Description-only scaffold for {defect_id}; expected layer {expected_layer}.\n\n'
        "This valid-syntax placeholder intentionally does NOT claim to realize the defect.\n"
        "Replace its body with exactly one calibrated physical defect and keep all other\n"
        'engineering conditions identical to the passing reference before submission.\n'
        '"""\n\n'
        "from dataclasses import dataclass\n"
        "from build123d import Solid\n\n\n"
        "@dataclass\n"
        "class Params:\n"
        "    slot_a_delta_mm: float = 0.0\n"
        "    port_b_delta_mm: float = 0.0\n"
        f"{extra_params}\n\n"
        f"def build(params: Params = Params()) -> {interface}:\n"
        f"{body}"
    )


def create_task(
    task_id: str,
    family: str,
    tier: str,
    track: str,
    out_dir: str | Path,
    force: bool = False,
) -> Path:
    """Create a deterministic scaffold and return its directory.

    The output directory itself is the new task directory. Existing directories
    are rejected by default. force overwrites only known scaffold files and never
    deletes additional assets; a symlink task root is always rejected.
    """
    if not TASK_ID_RE.fullmatch(task_id):
        raise ValueError("task_id must be 3-128 letters/digits/underscores/hyphens")
    if family not in FAMILIES:
        raise ValueError("family must be T1, T2, T3 or T4")
    if tier not in TIERS:
        raise ValueError("tier must be L1, L2, L3 or L4")
    if track not in TRACKS:
        raise ValueError("track must be main or advanced_hpdc")
    if track == "advanced_hpdc" and family != "T4":
        raise ValueError("advanced_hpdc is available only for T4")

    task_root = Path(out_dir).expanduser() / task_id
    if task_root.is_symlink():
        raise FileExistsError(f"Refusing symlink task root: {task_root}")
    if task_root.exists() and not task_root.is_dir():
        raise FileExistsError(f"Task target exists and is not a directory: {task_root}")
    if task_root.is_dir() and any(task_root.iterdir()) and not force:
        raise FileExistsError(
            f"Refusing non-empty existing task directory: {task_root}; use --force only for your own scaffold"
        )

    (task_root / "public").mkdir(parents=True, exist_ok=True)
    (task_root / "private" / "witness_1").mkdir(parents=True, exist_ok=True)
    (task_root / "private" / "witness_2").mkdir(parents=True, exist_ok=True)
    (task_root / "private" / "negative").mkdir(parents=True, exist_ok=True)

    _write_text(
        task_root / "public" / "task.md",
        _render_public_task(task_id, family, tier, track),
    )
    _write_json(task_root / "public" / "eco_parameters.json", _eco_parameters())
    _write_json(
        task_root / "private" / "contract.json",
        _contract(task_id, family, tier, track),
    )

    is_multipart = family == "T3"
    authoring_template = TEMPLATES / (
        "answer_multipart_template.py" if is_multipart else "answer_single_template.py"
    )
    primary = authoring_template.read_text(encoding="utf-8")
    _write_text(task_root / "private" / "witness_1" / "answer.py", primary)
    alternate = _alternate_multipart() if is_multipart else _alternate_single()
    _write_text(task_root / "private" / "witness_2" / "answer.py", alternate)

    if is_multipart:
        parent = (TEMPLATES / "answer_single_template.py").read_text(encoding="utf-8")
        for parent_name in ("parent_a.py", "parent_b.py"):
            _write_text(task_root / "public" / parent_name, parent)

    defects = [
        ("N1", "H1", "non_watertight_extra_island_or_missing_part"),
        ("N2", "H2", "datum_drift_or_brep_clearance"),
        ("N3", "H3", "single_contact_or_tool_space_defect"),
        ("N4", "H4", "non_edited_zone_or_cross_part_retention"),
        ("N5", "H4", "single_parameter_signed_motion_failure"),
        ("N6", "H4", "joint_only_duty_failure"),
    ]
    manifest = {
        "recommended_count": 6,
        "fixture_status": "description_only_scaffold",
        "instructions": "Each real negative must contain exactly one calibrated defect and cite its expected earliest gauge. Replace every placeholder before authoring_status becomes ready.",
        "negatives": [],
    }
    for short_id, layer, defect in defects:
        filename = f"{short_id.lower()}_{defect}.py"
        _write_text(
            task_root / "private" / "negative" / filename,
            _negative_demonstration(defect, layer, is_multipart),
        )
        manifest["negatives"].append(
            {
                "defect_id": short_id,
                "file": filename,
                "expected_harness_layer": layer,
                "single_defect": defect,
                "physical_fixture_ready": False,
            }
        )
    _write_json(task_root / "private" / "negative" / "manifest.json", manifest)
    return task_root


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate a V5 four-part task authoring scaffold (standard library only)."
    )
    parser.add_argument("--task-id", required=True, help="New task directory name")
    parser.add_argument("--family", required=True, choices=FAMILIES)
    parser.add_argument("--tier", required=True, choices=TIERS)
    parser.add_argument("--track", required=True, choices=TRACKS)
    parser.add_argument("--out-dir", required=True, help="Parent output directory")
    parser.add_argument(
        "--force",
        action="store_true",
        help="Overwrite known scaffold files only; never removes added assets",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        task_root = create_task(
            task_id=args.task_id,
            family=args.family,
            tier=args.tier,
            track=args.track,
            out_dir=args.out_dir,
            force=args.force,
        )
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(f"Created authoring scaffold: {task_root}")
    print("Next: replace structural stand-ins with real assets/witnesses/negatives.")
    print(f"Then run: python scripts/validate_v5_task_package.py \"{task_root}\"")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
