#!/usr/bin/env python3
"""Offline static health check for VehicleCAD-Bench V5 task packages.

Python 3.10+ standard library only. This tool never imports or executes answer
CAD code and cannot certify geometry, physical ECO behavior, CAE or sandboxing.
Use --self-test for an isolated, synthetic end-to-end test of this validator.
"""

from __future__ import annotations

import argparse
import ast
from dataclasses import dataclass, field
import hashlib
import json
import math
from pathlib import Path, PurePosixPath
import py_compile
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Any, Iterable


SKILL_ROOT = Path(__file__).resolve().parents[1]
INIT_SCRIPT = Path(__file__).resolve().with_name("init_v5_task.py")
TEXT_SUFFIXES = {".md", ".txt", ".json", ".csv", ".yaml", ".yml", ".py"}
BRIEF_SUFFIXES = {".md", ".txt", ".json", ".csv", ".yaml", ".yml"}
TASK_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{2,127}$")
ECO_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
SEMANTIC_ID_RE = re.compile(r"^[a-z][a-z0-9_.-]{2,127}$")
METRIC_RE = re.compile(r"^[a-z][a-z0-9_]{2,127}$")
LEAK_RE = re.compile(r"score|pass|threshold|private", re.IGNORECASE)
DRAFT_RE = re.compile(
    r"\b(?:TODO|TBD|FIXME|XXX|DRAFT|PLACEHOLDER|REPLACE_ME)\b|待补|待定|草稿",
    re.IGNORECASE,
)
EQUATION_RE = re.compile(
    r"(?i)\b(?:p[xyz](?:_[a-z0-9_]+)?|(?:pin|bolt|hole|port|pad)[a-z0-9_]*[xyz]|"
    r"[xyz](?:_coord(?:inate)?|_mm)?)\s*=\s*"
    r"(?:[-+]?\d|[a-z_][a-z0-9_]*\s*(?:\+|-|\*|/))"
)
UNITS = {"mm", "mm2", "mm3", "deg", "kg", "N", "MPa", "count", "boolean"}
LAYERS = {f"H{i}" for i in range(6)}
STATES = ("nominal", "single_change", "joint_duty")
FAMILIES = {"V5_T1", "V5_T2", "V5_T3", "V5_T4"}
TOP_LEVEL_KEYS = {
    "spec_version",
    "task_id",
    "family",
    "tier",
    "track",
    "authoring_status",
    "lineage_id",
    "difficulty",
    "target",
    "eco_parameters",
    "hidden_states",
    "gauges",
}


@dataclass
class Issue:
    code: str
    path: str
    message: str

    def as_dict(self) -> dict[str, str]:
        return {"code": self.code, "path": self.path, "message": self.message}


@dataclass
class Report:
    package: str
    errors: list[Issue] = field(default_factory=list)
    warnings: list[Issue] = field(default_factory=list)
    checks: list[dict[str, str]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors

    def error(self, code: str, path: str | Path, message: str) -> None:
        self.errors.append(Issue(code, str(path), message))

    def warn(self, code: str, path: str | Path, message: str) -> None:
        self.warnings.append(Issue(code, str(path), message))

    def passed(self, name: str, detail: str) -> None:
        self.checks.append({"name": name, "detail": detail})

    def as_dict(self) -> dict[str, Any]:
        return {
            "package": self.package,
            "static_only": True,
            "ok": self.ok,
            "errors": [item.as_dict() for item in self.errors],
            "warnings": [item.as_dict() for item in self.warnings],
            "checks": self.checks,
        }


def _is_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _is_nonempty_string(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _load_json(path: Path, report: Report) -> Any | None:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        report.error("E_JSON_READ", path.name, f"Cannot read UTF-8 JSON: {exc}")
        return None
    try:
        return json.loads(
            text,
            parse_constant=lambda value: (_ for _ in ()).throw(
                ValueError(f"non-finite JSON constant {value}")
            ),
        )
    except (json.JSONDecodeError, ValueError) as exc:
        report.error("E_JSON_SYNTAX", path.name, f"Invalid JSON: {exc}")
        return None


def _keys(
    obj: Any,
    required: Iterable[str],
    allowed: set[str],
    label: str,
    report: Report,
) -> bool:
    if not isinstance(obj, dict):
        report.error("E_TYPE", label, "Expected an object")
        return False
    valid = True
    for key in required:
        if key not in obj:
            report.error("E_REQUIRED", label, f"Missing required field: {key}")
            valid = False
    for key in sorted(set(obj) - allowed):
        report.error("E_UNKNOWN_FIELD", label, f"Unknown field: {key}")
        valid = False
    return valid


def _public_text_files(public: Path, report: Report) -> dict[str, str]:
    texts: dict[str, str] = {}
    for path in sorted(public.rglob("*")):
        if path.is_symlink():
            report.error("E_PUBLIC_SYMLINK", path.relative_to(public).as_posix(), "Public symlinks are rejected")
            continue
        if not path.is_file() or path.suffix.lower() not in TEXT_SUFFIXES:
            continue
        relative = path.relative_to(public).as_posix()
        try:
            texts[relative] = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            report.error("E_PUBLIC_ENCODING", relative, f"Expected readable UTF-8 text: {exc}")
    return texts


def _scan_public(public: Path, texts: dict[str, str], report: Report) -> None:
    for relative, text in texts.items():
        for line_number, line in enumerate(text.splitlines(), 1):
            leak = LEAK_RE.search(line)
            if leak:
                report.error(
                    "E_PUBLIC_LEAK_WORD",
                    f"{relative}:{line_number}",
                    f"Forbidden public-feedback term '{leak.group(0)}'; author notes about this ban also belong outside public/",
                )
            draft = DRAFT_RE.search(line)
            if draft:
                report.error(
                    "E_PUBLIC_DRAFT",
                    f"{relative}:{line_number}",
                    f"Unfinished authoring marker '{draft.group(0)}' remains in public material",
                )
            if relative.lower().endswith(tuple(BRIEF_SUFFIXES)):
                equation = EQUATION_RE.search(line)
                if equation:
                    report.error(
                        "E_PUBLIC_EQUATION",
                        f"{relative}:{line_number}",
                        f"Suspected derived coordinate equation '{equation.group(0)}'; provide raw dimensions instead",
                    )
    report.passed("public_scan", f"Scanned {len(texts)} public text files for leak words, draft residue and equations")


def _validate_difficulty(contract: dict[str, Any], report: Report) -> None:
    difficulty = contract.get("difficulty")
    allowed = {"D_struct", "D_tight", "D_deriv", "rationale"}
    if not _keys(difficulty, allowed, allowed, "contract.difficulty", report):
        return
    for axis in ("D_struct", "D_tight", "D_deriv"):
        value = difficulty[axis]
        if not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= 4:
            report.error("E_DIFFICULTY", f"contract.difficulty.{axis}", "Expected an integer from 1 to 4; no 0-100 scale")
    if not _is_nonempty_string(difficulty["rationale"]):
        report.error("E_DIFFICULTY", "contract.difficulty.rationale", "Write pre-outcome physical rationale")


def _validate_target(
    contract: dict[str, Any],
    family: str,
    report: Report,
) -> None:
    target = contract.get("target")
    allowed = {"return_kind", "part_ids", "watertight", "single_connected"}
    if not _keys(target, allowed, allowed, "contract.target", report):
        return
    expected_kind = "multipart" if family == "V5_T3" else "solid"
    expected_count = 2 if family == "V5_T3" else 1
    if target["return_kind"] != expected_kind:
        report.error("E_RETURN_KIND", "contract.target.return_kind", f"{family} expects {expected_kind}")
    if target["watertight"] is not True or target["single_connected"] is not True:
        report.error("E_WATERTIGHT", "contract.target", "V5 target must declare watertight and single_connected true")
    part_ids = target["part_ids"]
    if not isinstance(part_ids, list) or len(part_ids) != expected_count:
        report.error("E_PART_IDS", "contract.target.part_ids", f"Expected exactly {expected_count} unique part IDs")
        return
    if all(isinstance(value, str) for value in part_ids) and len(set(part_ids)) != len(part_ids):
        report.error("E_PART_IDS", "contract.target.part_ids", "Part IDs must be unique")
    for part_id in part_ids:
        if not isinstance(part_id, str) or not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,63}", part_id):
            report.error("E_PART_ID", "contract.target.part_ids", f"Invalid part ID: {part_id!r}")


def _validate_eco_and_states(contract: dict[str, Any], report: Report) -> None:
    eco_parameters = contract.get("eco_parameters")
    if not isinstance(eco_parameters, list) or len(eco_parameters) < 2:
        report.error("E_ECO_COUNT", "contract.eco_parameters", "At least two ECO scalars are needed for single and joint states")
        return
    definitions: dict[str, dict[str, Any]] = {}
    allowed = {"name", "unit", "nominal", "min", "max", "public_semantics"}
    for index, item in enumerate(eco_parameters):
        label = f"contract.eco_parameters[{index}]"
        if not _keys(item, allowed, allowed, label, report):
            continue
        name = item["name"]
        if not isinstance(name, str) or not ECO_NAME_RE.fullmatch(name):
            report.error("E_ECO_NAME", label, f"Invalid ECO name: {name!r}")
            continue
        if name in definitions:
            report.error("E_ECO_DUP", label, f"Duplicate ECO name: {name}")
            continue
        if not isinstance(item["unit"], str) or item["unit"] not in UNITS:
            report.error("E_UNIT", label, f"Unsupported or missing physical unit: {item['unit']!r}")
        for field_name in ("nominal", "min", "max"):
            if not _is_number(item[field_name]):
                report.error("E_NUMBER", f"{label}.{field_name}", "Expected a finite JSON number; booleans are not scalars")
        if all(_is_number(item[key]) for key in ("nominal", "min", "max")):
            if not item["min"] <= item["nominal"] <= item["max"]:
                report.error("E_ECO_RANGE", label, "Expected min <= nominal <= max")
        if not _is_nonempty_string(item["public_semantics"]):
            report.error("E_ECO_SEMANTICS", label, "Public ECO meaning must be stated")
        definitions[name] = item

    hidden_states = contract.get("hidden_states")
    if not isinstance(hidden_states, dict):
        report.error("E_STATE", "contract.hidden_states", "Expected nominal/single_change/joint_duty objects")
        return
    for state_name in STATES:
        if state_name not in hidden_states:
            report.error("E_STATE_MISSING", "contract.hidden_states", f"Missing required state: {state_name}")
    state_eco: dict[str, dict[str, Any]] = {}
    for state_name, state in hidden_states.items():
        label = f"contract.hidden_states.{state_name}.eco"
        if not isinstance(state, dict) or not isinstance(state.get("eco"), dict):
            report.error("E_STATE", label, "Every state must contain a non-null eco object")
            continue
        values = state["eco"]
        state_eco[state_name] = values
        if not values:
            report.error("E_STATE_EMPTY", label, "Explicitly list every ECO value, including nominal zeros")
        if definitions:
            unknown = sorted(set(values) - set(definitions))
            missing = sorted(set(definitions) - set(values))
            for name in unknown:
                report.error("E_STATE_KEY", label, f"State value is not declared in eco_parameters: {name}")
            for name in missing:
                report.error("E_STATE_KEY", label, f"Missing declared ECO value: {name}")
        for name, value in values.items():
            if not _is_number(value):
                report.error("E_NUMBER", f"{label}.{name}", "Expected a finite JSON number")
            elif name in definitions and all(
                _is_number(definitions[name][key]) for key in ("min", "max")
            ):
                if not definitions[name]["min"] <= value <= definitions[name]["max"]:
                    report.error("E_STATE_RANGE", f"{label}.{name}", "ECO value outside its declared range")

    if definitions and "nominal" in state_eco:
        nominal = state_eco["nominal"]
        for name, definition in definitions.items():
            if name not in nominal or not _is_number(nominal[name]) or not _is_number(definition["nominal"]):
                continue
            if nominal[name] != definition["nominal"]:
                report.error("E_NOMINAL", f"contract.hidden_states.nominal.eco.{name}", "Must equal the declared nominal value")
        for state_name, expected_changes in (("single_change", 1), ("joint_duty", 2)):
            if state_name not in state_eco:
                continue
            changed = [
                name
                for name, definition in definitions.items()
                if name in state_eco[state_name]
                and _is_number(state_eco[state_name][name])
                and state_eco[state_name][name] != definition["nominal"]
            ]
            if state_name == "single_change" and len(changed) != expected_changes:
                report.error("E_SINGLE_CHANGE", f"contract.hidden_states.{state_name}", f"Expected exactly one non-nominal value; got {changed}")
            if state_name == "joint_duty" and len(changed) < expected_changes:
                report.error("E_JOINT_CHANGE", f"contract.hidden_states.{state_name}", "Joint state must change at least two ECO values")


def _resolve_public_anchor(
    ref: str,
    public: Path,
    texts: dict[str, str],
    label: str,
    report: Report,
) -> None:
    if not isinstance(ref, str) or ref.count("#") != 1:
        report.error("E_TRACE_REF", label, "Expected relative-file#PUBLIC_ANCHOR, e.g. task.md#REQ-01")
        return
    relative, anchor = ref.split("#", 1)
    candidate = PurePosixPath(relative)
    if (
        not relative
        or "\\" in relative
        or candidate.is_absolute()
        or ".." in candidate.parts
        or re.match(r"^[A-Za-z]:", relative)
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", anchor)
    ):
        report.error("E_TRACE_PATH", label, f"Unsafe or malformed public requirement reference: {ref!r}")
        return
    if relative not in texts or not (public / candidate).is_file():
        report.error("E_TRACE_FILE", label, f"Public text file does not exist or is unreadable: {relative}")
        return
    if anchor not in texts[relative]:
        report.error("E_TRACE_ANCHOR", label, f"Anchor {anchor!r} does not actually occur in public/{relative}")


def _validate_gauges(
    contract: dict[str, Any],
    family: str,
    public: Path,
    public_texts: dict[str, str],
    report: Report,
) -> None:
    gauges = contract.get("gauges")
    if not isinstance(gauges, list) or not gauges:
        report.error("E_GAUGE_COUNT", "contract.gauges", "At least one fully specified gauge is required")
        return
    required = {
        "semantic_id",
        "metric",
        "unit",
        "admissible_interval",
        "physical_scale",
        "harness_layer",
        "public_requirement_ref",
        "applies_to",
        "measurement_note",
    }
    seen: set[str] = set()
    for index, gauge in enumerate(gauges):
        label = f"contract.gauges[{index}]"
        if not _keys(gauge, required, required, label, report):
            continue
        semantic_id = gauge["semantic_id"]
        if not isinstance(semantic_id, str) or not SEMANTIC_ID_RE.fullmatch(semantic_id):
            report.error("E_GAUGE_ID", label, f"Invalid semantic_id: {semantic_id!r}")
        elif semantic_id in seen:
            report.error("E_GAUGE_DUP", label, f"Duplicate semantic_id: {semantic_id}")
        else:
            seen.add(semantic_id)
        if not isinstance(gauge["metric"], str) or not METRIC_RE.fullmatch(gauge["metric"]):
            report.error("E_METRIC", label, "Metric must be a machine-readable snake_case identifier")
        if not isinstance(gauge["unit"], str) or gauge["unit"] not in UNITS:
            report.error("E_UNIT", label, f"Missing or unsupported unit: {gauge['unit']!r}")
        interval = gauge["admissible_interval"]
        if (
            not isinstance(interval, list)
            or len(interval) != 2
            or not all(_is_number(value) for value in interval)
        ):
            report.error("E_INTERVAL", label, "Expected finite numeric inclusive [minimum, maximum]")
        elif interval[0] > interval[1]:
            report.error("E_INTERVAL", label, "Interval minimum cannot be greater than maximum")
        scale = gauge["physical_scale"]
        if _keys(scale, {"reference_value", "comparison_tolerance"}, {"reference_value", "comparison_tolerance"}, f"{label}.physical_scale", report):
            if not _is_number(scale["reference_value"]) or scale["reference_value"] <= 0:
                report.error("E_PHYSICAL_SCALE", f"{label}.physical_scale.reference_value", "Expected a positive finite number in the gauge's unit")
            if not _is_number(scale["comparison_tolerance"]) or scale["comparison_tolerance"] < 0:
                report.error("E_PHYSICAL_SCALE", f"{label}.physical_scale.comparison_tolerance", "Expected a non-negative finite number in the gauge's unit")
        if not isinstance(gauge["harness_layer"], str) or gauge["harness_layer"] not in LAYERS:
            report.error("E_LAYER", label, "harness_layer must be one of H0, H1, H2, H3, H4, H5")
        applies = gauge["applies_to"]
        if not isinstance(applies, list) or not applies or any(state not in STATES for state in applies):
            report.error("E_GAUGE_STATES", label, "applies_to must name at least one of nominal/single_change/joint_duty")
        elif len(set(applies)) != len(applies):
            report.error("E_GAUGE_STATES", label, "applies_to cannot contain duplicates")
        if not _is_nonempty_string(gauge["measurement_note"]):
            report.error("E_MEASUREMENT", label, "Explain the physical measurement and its datum")
        _resolve_public_anchor(gauge["public_requirement_ref"], public, public_texts, f"{label}.public_requirement_ref", report)
    if family == "V5_T4" and not any(
        isinstance(gauge, dict) and gauge.get("harness_layer") == "H5" for gauge in gauges
    ):
        report.error("E_T4_H5", "contract.gauges", "T4 needs at least one H5 physical CAE gauge")
    report.passed("contract_and_traceability", f"Validated {len(gauges)} gauge records and public requirement anchors")


def _validate_contract(contract: Any, public: Path, public_texts: dict[str, str], report: Report) -> dict[str, Any]:
    shape_valid = _keys(contract, TOP_LEVEL_KEYS, TOP_LEVEL_KEYS, "contract", report)
    if not isinstance(contract, dict):
        return {}
    if not shape_valid and not TOP_LEVEL_KEYS.issubset(contract):
        # Missing keys are fatal already; do not turn them into a traceback.
        return contract
    if contract["spec_version"] != "5.1.0":
        report.error("E_SPEC_VERSION", "contract.spec_version", "Expected 5.1.0")
    task_id = contract["task_id"]
    if not isinstance(task_id, str) or not TASK_ID_RE.fullmatch(task_id):
        report.error("E_TASK_ID", "contract.task_id", "Invalid task ID")
    elif Path(report.package).name != task_id:
        report.error("E_TASK_ID_MISMATCH", "contract.task_id", "task_id must equal the task directory name")
    family = contract["family"]
    if not isinstance(family, str) or family not in FAMILIES:
        report.error("E_FAMILY", "contract.family", "Expected V5_T1, V5_T2, V5_T3 or V5_T4")
        family = ""
    if not isinstance(contract["tier"], str) or contract["tier"] not in {"L1", "L2", "L3", "L4"}:
        report.error("E_TIER", "contract.tier", "Expected L1, L2, L3 or L4")
    if not isinstance(contract["track"], str) or contract["track"] not in {"main", "advanced_hpdc"}:
        report.error("E_TRACK", "contract.track", "Expected main or advanced_hpdc")
    if contract["track"] == "advanced_hpdc" and family != "V5_T4":
        report.error("E_TRACK_FAMILY", "contract.track", "Only V5_T4 supports advanced_hpdc")
    if not isinstance(contract["authoring_status"], str) or contract["authoring_status"] not in {"scaffold", "ready"}:
        report.error("E_AUTHORING_STATUS", "contract.authoring_status", "Expected scaffold or ready")
    elif contract["authoring_status"] == "scaffold":
        report.warn("W_SCAFFOLD", "contract.authoring_status", "Structural scaffold only: replace stand-ins and run real H0-H5 before submitting")
    if not _is_nonempty_string(contract["lineage_id"]):
        report.error("E_LINEAGE", "contract.lineage_id", "A design lineage ID is required")
    elif contract["authoring_status"] == "ready" and contract["lineage_id"].startswith("UNASSIGNED"):
        report.error("E_LINEAGE", "contract.lineage_id", "A ready task requires an assigned design lineage ID")
    _validate_difficulty(contract, report)
    _validate_target(contract, family, report)
    _validate_eco_and_states(contract, report)
    _validate_gauges(contract, family, public, public_texts, report)
    return contract if isinstance(contract, dict) else {}


def _numeric_literal(node: ast.AST) -> bool:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return math.isfinite(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        return _numeric_literal(node.operand)
    return False


def _obvious_coordinate_table(tree: ast.AST) -> list[ast.AST]:
    findings: list[ast.AST] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.List, ast.Tuple)):
            continue
        if len(node.elts) >= 12 and all(_numeric_literal(item) for item in node.elts):
            findings.append(node)
        elif (
            len(node.elts) >= 3
            and all(
                isinstance(item, (ast.List, ast.Tuple))
                and len(item.elts) >= 2
                and all(_numeric_literal(value) for value in item.elts)
                for item in node.elts
            )
        ):
            findings.append(node)
    return findings


def _params_dataclass(tree: ast.Module, eco_names: set[str], label: str, report: Report) -> None:
    params = [node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "Params"]
    if len(params) != 1:
        report.error("E_PARAMS", label, "Expected exactly one top-level class Params")
        return
    cls = params[0]
    if not any(
        isinstance(decorator, ast.Name) and decorator.id == "dataclass"
        or isinstance(decorator, ast.Attribute) and decorator.attr == "dataclass"
        for decorator in cls.decorator_list
    ):
        report.error("E_DATACLASS", label, "Params must be decorated with @dataclass")
    scalar_count = 0
    for node in cls.body:
        if isinstance(node, ast.AnnAssign):
            if not isinstance(node.target, ast.Name):
                report.error("E_PARAMS_TYPE", label, "Params fields must be simple annotated names")
                continue
            if not isinstance(node.annotation, ast.Name) or node.annotation.id not in {"float", "int", "bool", "str"}:
                report.error("E_PARAMS_TYPE", label, f"Field {node.target.id} must have an explicit scalar type; arrays/tables are forbidden")
                continue
            if node.annotation.id in {"float", "int", "bool"} and node.target.id not in eco_names:
                scalar_count += 1
        elif isinstance(node, ast.Assign):
            report.error("E_PARAMS_TYPE", label, "Every Params field must have a strong explicit scalar annotation")
    if scalar_count > 24:
        report.error("E_PARAMS_CAP", label, f"Non-ECO scalar count {scalar_count} exceeds 24")


def _build_interface(tree: ast.Module, family: str, label: str, report: Report) -> None:
    builds = [node for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == "build"]
    if len(builds) != 1:
        report.error("E_BUILD", label, "Expected exactly one top-level def build(params: Params = Params())")
        return
    build = builds[0]
    if isinstance(build, ast.AsyncFunctionDef):
        report.error("E_BUILD", label, "build must be synchronous")
    if len(build.args.posonlyargs) != 0 or len(build.args.args) != 1 or build.args.vararg or build.args.kwarg or build.args.kwonlyargs:
        report.error("E_BUILD_SIGNATURE", label, "build must take exactly one positional params argument")
        return
    param = build.args.args[0]
    if param.arg != "params" or not isinstance(param.annotation, ast.Name) or param.annotation.id != "Params":
        report.error("E_BUILD_SIGNATURE", label, "Expected parameter annotation params: Params")
    if len(build.args.defaults) != 1:
        report.error("E_BUILD_DEFAULT", label, "Expected default params=Params()")
    else:
        default = build.args.defaults[0]
        if not isinstance(default, ast.Call) or not isinstance(default.func, ast.Name) or default.func.id != "Params" or default.args or default.keywords:
            report.error("E_BUILD_DEFAULT", label, "Expected a fresh, argument-free Params() default")
    expected = "dict[str,Solid]" if family == "V5_T3" else "Solid"
    if build.returns is None:
        report.error("E_RETURN_ANNOTATION", label, f"Expected explicit return annotation {expected}")
    else:
        actual = re.sub(r"\s+", "", ast.unparse(build.returns))
        if actual != expected:
            report.error("E_RETURN_ANNOTATION", label, f"Expected {expected}, got {actual}")


def _audit_ast(
    path: Path,
    family: str,
    eco_names: set[str],
    report: Report,
    require_interface: bool = True,
) -> ast.Module | None:
    label = path.as_posix()
    try:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=str(path))
    except (OSError, UnicodeError, SyntaxError) as exc:
        report.error("E_PY_SYNTAX", label, f"Cannot parse Python: {exc}")
        return None
    forbidden_modules = {"OCP", "os", "pathlib", "shutil", "io", "tempfile", "pickle", "socket", "subprocess", "importlib", "builtins"}
    forbidden_calls = {"open", "eval", "exec", "compile", "__import__", "input", "import_step"}
    forbidden_attributes = {"wrapped", "import_step", "read_text", "read_bytes", "write_text", "write_bytes", "unlink", "remove", "mkdir"}
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [alias.name for alias in node.names]
            if isinstance(node, ast.ImportFrom) and node.module:
                names.append(node.module)
            for name in names:
                root = name.split(".", 1)[0]
                if root in forbidden_modules or name.split(".")[-1] == "import_step":
                    report.error("E_FORBIDDEN_IMPORT", label, f"Forbidden CAD/file/dynamic import: {name}")
        if isinstance(node, ast.Name) and node.id == "import_step":
            report.error("E_FORBIDDEN_CALL", label, "Existing STEP import is forbidden in V5 native answers")
        if isinstance(node, ast.Attribute) and node.attr in forbidden_attributes:
            report.error("E_FORBIDDEN_ATTRIBUTE", label, f"Forbidden low-level or file I/O attribute: .{node.attr}")
        if isinstance(node, ast.Call):
            function = node.func
            if isinstance(function, ast.Name) and function.id in forbidden_calls:
                report.error("E_FORBIDDEN_CALL", label, f"Forbidden call: {function.id}")
            if isinstance(function, ast.Attribute) and function.attr in {"open", "system", "popen"}:
                report.error("E_FORBIDDEN_CALL", label, f"Forbidden file/process call: .{function.attr}")
    if require_interface:
        _params_dataclass(tree, eco_names, label, report)
        _build_interface(tree, family, label, report)
    for node in _obvious_coordinate_table(tree):
        report.error("E_COORD_TABLE", label, f"Obvious numeric coordinate/terrace table at source line {node.lineno}; replace with meaningful features")
    return tree


def _without_docstrings(tree: ast.Module) -> ast.Module:
    import copy

    normalized = copy.deepcopy(tree)
    for node in ast.walk(normalized):
        body = getattr(node, "body", None)
        if (
            isinstance(body, list)
            and body
            and isinstance(body[0], ast.Expr)
            and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)
        ):
            body.pop(0)
    for node in ast.walk(normalized):
        if isinstance(node, ast.Name):
            node.id = "_"
        elif isinstance(node, ast.arg):
            node.arg = "_"
        elif isinstance(node, ast.FunctionDef) and node.name != "build":
            node.name = "_"
        elif isinstance(node, ast.ClassDef) and node.name != "Params":
            node.name = "_"
        elif isinstance(node, ast.keyword):
            node.arg = None if node.arg is None else "_"
        elif isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            node.value = 0
    return normalized


def _witness_fingerprint(tree: ast.Module) -> str:
    normalized = _without_docstrings(tree)
    return hashlib.sha256(ast.dump(normalized, include_attributes=False).encode("utf-8")).hexdigest()


def _audit_code(package: Path, contract: dict[str, Any], report: Report) -> None:
    family = contract.get("family", "")
    eco_raw = contract.get("eco_parameters", [])
    if not isinstance(eco_raw, list):
        eco_raw = []
    eco_names = {
        item.get("name")
        for item in eco_raw
        if isinstance(item, dict) and isinstance(item.get("name"), str)
    }
    fingerprints: dict[str, str] = {}
    for witness_name in ("witness_1", "witness_2"):
        witness_dir = package / "private" / witness_name
        witness = witness_dir / "answer.py"
        if not witness.is_file():
            report.error("E_WITNESS_FILE", f"private/{witness_name}/answer.py", "Missing native build123d positive control entrypoint")
        scripts = sorted(witness_dir.rglob("*.py")) if witness_dir.is_dir() else []
        for script in scripts:
            is_entrypoint = script == witness
            tree = _audit_ast(
                script,
                family,
                eco_names,
                report,
                require_interface=is_entrypoint,
            )
            if tree is not None and is_entrypoint:
                fingerprints[witness_name] = _witness_fingerprint(tree)
    if len(fingerprints) == 2 and len(set(fingerprints.values())) != 2:
        report.error("E_WITNESS_HOMOGENEOUS", "private/witness_*", "AST fingerprints match; renamed identifiers/comments/constants do not make heterogeneous witnesses")
    public = package / "public"
    if public.is_dir():
        public_parents = sorted(
            path for path in public.rglob("*.py") if "parent" in path.stem.lower()
        )
        for parent in public_parents:
            _audit_ast(parent, "V5_T1", eco_names, report)
        report.passed("public_parent_ast", f"Audited {len(public_parents)} public parent*.py files; inspection utilities are not treated as parent builds")
    report.passed("witness_ast", "Static AST checks completed; no CAD code was executed")


def validate_package(package: str | Path) -> Report:
    package = Path(package).expanduser()
    report = Report(str(package))
    if not package.is_dir():
        report.error("E_PACKAGE", str(package), "Task package directory does not exist")
        return report
    required_dirs = [
        package / "public",
        package / "private",
        package / "private" / "witness_1",
        package / "private" / "witness_2",
        package / "private" / "negative",
    ]
    for directory in required_dirs:
        if not directory.is_dir():
            report.error("E_DIRECTORY", directory.relative_to(package).as_posix(), "Required four-part directory missing")
    public = package / "public"
    public_texts: dict[str, str] = {}
    if public.is_dir():
        public_texts = _public_text_files(public, report)
        _scan_public(public, public_texts, report)
        if not (public / "task.md").is_file():
            report.error("E_PUBLIC_TASK", "public/task.md", "Missing public brief")
    contract_path = package / "private" / "contract.json"
    contract: dict[str, Any] = {}
    if not contract_path.is_file():
        report.error("E_CONTRACT", "private/contract.json", "Missing private contract")
    else:
        loaded = _load_json(contract_path, report)
        if loaded is not None:
            contract = _validate_contract(loaded, public, public_texts, report)
    negative = package / "private" / "negative"
    if negative.is_dir():
        scripts = sorted(negative.rglob("*.py"))
        if len(scripts) < 4:
            report.error("E_NEGATIVE_COUNT", "private/negative", f"At least 4 single-defect negatives required; found {len(scripts)}")
        elif len(scripts) < 6:
            report.warn("W_NEGATIVE_COUNT", "private/negative", f"Recommended standard is 6; found {len(scripts)}")
        for script in scripts:
            try:
                ast.parse(script.read_text(encoding="utf-8"), filename=str(script))
            except (OSError, UnicodeError, SyntaxError) as exc:
                report.error("E_NEGATIVE_SYNTAX", script.relative_to(package).as_posix(), f"Negative must be a parseable, single-defect Python fixture: {exc}")
        report.passed("negative_inventory", f"Found {len(scripts)} negative scripts; physical single-defect capture still needs Harness proof")
    if contract:
        _audit_code(package, contract, report)
    report.passed("static_scope", "Offline structure/static policy only; geometry, CAE and runtime isolation are not certified")
    return report


def _markdown_link_errors(markdown: Path) -> list[str]:
    text = markdown.read_text(encoding="utf-8")
    failures: list[str] = []
    for match in re.finditer(r"(?<!!)\[[^\]]+\]\(([^)]+)\)", text):
        destination = match.group(1).strip().split(maxsplit=1)[0].strip("<>")
        if not destination or destination.startswith(("#", "http://", "https://", "mailto:")):
            continue
        relative = destination.split("#", 1)[0]
        if relative and not (markdown.parent / relative).exists():
            failures.append(f"{markdown.relative_to(SKILL_ROOT).as_posix()}: missing {relative}")
    return failures


def _compile_tree(root: Path, cfile_root: Path) -> list[str]:
    failures: list[str] = []
    for index, source in enumerate(sorted(root.rglob("*.py"))):
        try:
            py_compile.compile(
                str(source),
                cfile=str(cfile_root / f"check_{index:03d}.pyc"),
                doraise=True,
            )
        except (py_compile.PyCompileError, OSError) as exc:
            failures.append(f"{source}: {exc}")
    return failures


def _set_ready(package: Path) -> None:
    contract_path = package / "private" / "contract.json"
    contract = json.loads(contract_path.read_text(encoding="utf-8"))
    contract["authoring_status"] = "ready"
    contract["lineage_id"] = "SYNTHETIC_OFFLINE_STATIC_TEST"
    contract_path.write_text(json.dumps(contract, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _self_test() -> dict[str, Any]:
    tests: list[dict[str, Any]] = []

    def record(name: str, expected: str, report: Report | None = None, setup_error: str | None = None) -> None:
        actual = "SETUP_ERROR" if setup_error else ("PASS" if report and report.ok else "FAIL")
        tests.append(
            {
                "name": name,
                "expected": expected,
                "actual": actual,
                "ok": actual == expected,
                "error_codes": [issue.code for issue in report.errors] if report else [],
                "setup_error": setup_error,
            }
        )

    with tempfile.TemporaryDirectory(prefix="vehiclecad_v5_skill_selftest_") as temp_string:
        temp = Path(temp_string)
        failures = _compile_tree(SKILL_ROOT / "scripts", temp / "compiled")
        failures += _compile_tree(SKILL_ROOT / "templates", temp / "compiled")
        tests.append(
            {
                "name": "bundled_python_py_compile",
                "expected": "PASS",
                "actual": "PASS" if not failures else "FAIL",
                "ok": not failures,
                "error_codes": failures,
                "setup_error": None,
            }
        )
        json_failures: list[str] = []
        for source in sorted((SKILL_ROOT / "templates").glob("*.json")):
            try:
                json.loads(source.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, json.JSONDecodeError) as exc:
                json_failures.append(f"{source.name}: {exc}")
        link_failures: list[str] = []
        for markdown in sorted(SKILL_ROOT.rglob("*.md")):
            try:
                link_failures += _markdown_link_errors(markdown)
            except OSError as exc:
                link_failures.append(f"{markdown}: {exc}")
        bundle_failures = json_failures + link_failures
        tests.append(
            {
                "name": "bundled_json_and_relative_markdown_links",
                "expected": "PASS",
                "actual": "PASS" if not bundle_failures else "FAIL",
                "ok": not bundle_failures,
                "error_codes": bundle_failures,
                "setup_error": None,
            }
        )

        for family, label in (("T1", "valid_synthetic_t1"), ("T3", "valid_synthetic_t3")):
            task_id = f"V5_{family}_L1_SYNTHETIC"
            try:
                init = subprocess.run(
                    [
                        sys.executable,
                        str(INIT_SCRIPT),
                        "--task-id",
                        task_id,
                        "--family",
                        family,
                        "--tier",
                        "L1",
                        "--track",
                        "main",
                        "--out-dir",
                        str(temp),
                    ],
                    check=False,
                    capture_output=True,
                    text=True,
                    timeout=60,
                )
                if init.returncode != 0:
                    record(label, "PASS", setup_error=(init.stdout + init.stderr).strip())
                    continue
                package = temp / task_id
                _set_ready(package)
                compile_failures = _compile_tree(package, temp / "compiled")
                report = validate_package(package)
                if compile_failures:
                    report.error("E_TEST_COMPILE", package.name, "; ".join(compile_failures))
                record(label, "PASS", report)
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                record(label, "PASS", setup_error=str(exc))

        base = temp / "V5_T1_L1_SYNTHETIC"
        if base.is_dir():
            def bad_copy(name: str) -> Path:
                path = temp / name
                shutil.copytree(base, path)
                contract_path = path / "private" / "contract.json"
                contract = json.loads(contract_path.read_text(encoding="utf-8"))
                contract["task_id"] = name
                contract_path.write_text(json.dumps(contract, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                return path

            try:
                leaked = bad_copy("bad_public_leak")
                with (leaked / "public" / "task.md").open("a", encoding="utf-8") as handle:
                    handle.write("\nscore = 100\n")
                record("bad_public_leak_must_fail", "FAIL", validate_package(leaked))

                broken_ref = bad_copy("bad_broken_requirement_anchor")
                contract_path = broken_ref / "private" / "contract.json"
                contract = json.loads(contract_path.read_text(encoding="utf-8"))
                contract["gauges"][0]["public_requirement_ref"] = "task.md#REQ_NOT_PRESENT"
                contract_path.write_text(json.dumps(contract, ensure_ascii=False), encoding="utf-8")
                record("bad_broken_requirement_anchor_must_fail", "FAIL", validate_package(broken_ref))

                forbidden = bad_copy("bad_forbidden_step_import")
                with (forbidden / "private" / "witness_1" / "answer.py").open("a", encoding="utf-8") as handle:
                    handle.write('\nimport_step("smuggled.step")\n')
                record("bad_forbidden_step_import_must_fail", "FAIL", validate_package(forbidden))

                helper_ocp = bad_copy("bad_helper_ocp_import")
                (helper_ocp / "private" / "witness_1" / "helper.py").write_text(
                    "from OCP.gp import gp_Pnt\n", encoding="utf-8"
                )
                record("bad_helper_ocp_import_must_fail", "FAIL", validate_package(helper_ocp))

                smuggled = bad_copy("bad_params_scalar_smuggling")
                witness_path = smuggled / "private" / "witness_1" / "answer.py"
                source = witness_path.read_text(encoding="utf-8")
                illegal_fields = "\n".join(
                    f"    extra_coordinate_{index}: float = 0.0" for index in range(25)
                )
                source = source.replace("    wall_mm: float = 6.0", illegal_fields)
                witness_path.write_text(source, encoding="utf-8")
                record("bad_params_scalar_smuggling_must_fail", "FAIL", validate_package(smuggled))

                clones = bad_copy("bad_cloned_witnesses")
                shutil.copyfile(
                    clones / "private" / "witness_1" / "answer.py",
                    clones / "private" / "witness_2" / "answer.py",
                )
                record("bad_cloned_witnesses_must_fail", "FAIL", validate_package(clones))

                malformed = bad_copy("bad_malformed_contract")
                (malformed / "private" / "contract.json").write_text("{ not json", encoding="utf-8")
                record("bad_malformed_contract_must_fail", "FAIL", validate_package(malformed))

                incomplete = bad_copy("bad_incomplete_contract")
                (incomplete / "private" / "contract.json").write_text("{}\n", encoding="utf-8")
                record("bad_incomplete_contract_must_fail", "FAIL", validate_package(incomplete))

                drift = bad_copy("bad_missing_joint_eco")
                contract_path = drift / "private" / "contract.json"
                contract = json.loads(contract_path.read_text(encoding="utf-8"))
                contract["hidden_states"]["joint_duty"]["eco"]["port_b_delta_mm"] = 0.0
                contract_path.write_text(json.dumps(contract, ensure_ascii=False), encoding="utf-8")
                record("bad_missing_joint_eco_must_fail", "FAIL", validate_package(drift))
            except (OSError, ValueError, json.JSONDecodeError) as exc:
                tests.append(
                    {
                        "name": "bad_fixture_setup",
                        "expected": "PASS",
                        "actual": "SETUP_ERROR",
                        "ok": False,
                        "error_codes": [],
                        "setup_error": str(exc),
                    }
                )
        else:
            tests.append(
                {
                    "name": "bad_fixture_setup",
                    "expected": "at_least_6_fail_tests",
                    "actual": "SETUP_ERROR",
                    "ok": False,
                    "error_codes": [],
                    "setup_error": "Base T1 synthetic package was not initialized",
                }
            )
    return {
        "mode": "self-test",
        "static_only": True,
        "ok": all(test["ok"] for test in tests),
        "summary": f"{sum(test['ok'] for test in tests)}/{len(tests)} tests passed",
        "tests": tests,
    }


def _print_report(report: Report) -> None:
    for check in report.checks:
        print(f"INFO  {check['name']}: {check['detail']}")
    for warning in report.warnings:
        print(f"WARN  [{warning.code}] {warning.path}: {warning.message}")
    for error in report.errors:
        print(f"FAIL  [{error.code}] {error.path}: {error.message}")
    print(
        f"{'PASS' if report.ok else 'FAIL'}  {report.package}: "
        f"{len(report.errors)} error(s), {len(report.warnings)} warning(s). Static checks only."
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Validate V5 four-part task package statically; no CAD or third-party dependencies."
    )
    parser.add_argument("package", nargs="?", help="Task root containing public/ and private/")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON")
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="Run bundle checks and isolated valid/invalid synthetic package tests",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.self_test and args.package:
        parser.error("Provide either a package path or --self-test, not both")
    if not args.self_test and not args.package:
        parser.error("Provide a task package path, or use --self-test")
    if args.self_test:
        result = _self_test()
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            for test in result["tests"]:
                print(f"INFO  {test['name']}: expected={test['expected']} actual={test['actual']}")
                if test["error_codes"]:
                    for detail in test["error_codes"]:
                        print(f"      {detail}")
                if test["setup_error"]:
                    print(f"      setup: {test['setup_error']}")
            print(f"{'PASS' if result['ok'] else 'FAIL'}  self-test: {result['summary']}")
        return 0 if result["ok"] else 1
    report = validate_package(args.package)
    if args.json:
        print(json.dumps(report.as_dict(), ensure_ascii=False, indent=2))
    else:
        _print_report(report)
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
