import sys
from typing import Any, Dict, List
import expander
import loader
from model import LoopBlock, Step


def _format_assert_cell(expectations: List[Dict[str, Any]]) -> str:
    if not expectations:
        return "(なし)"
    parts = []
    for spec in expectations:
        checks = []
        for key in ("url", "text", "not_text"):
            if key in spec:
                vals = spec[key] if isinstance(spec[key], list) else [spec[key]]
                checks.append(f"{key}: {', '.join(str(v) for v in vals)}")
        if "fields" in spec and isinstance(spec["fields"], dict):
            f_str = ", ".join(f"{k}={v}" for k, v in spec["fields"].items())
            checks.append(f"fields: {f_str}")
        parts.append(" / ".join(checks) if checks else "(条件なし)")
    return " ; ".join(parts).replace("\t", " ")


def _collect_template_steps(items: List[Any], scope: str, steps: List[List[str]]) -> None:
    for item in items:
        if isinstance(item, LoopBlock):
            _collect_template_steps(item.steps, item.label or "loop", steps)
            continue

        st: Step = item
        candidates: List[str] = []
        target_display = ""
        value_display = ""

        if st.action == "call":
            if st.pattern:
                target_display = f"Pattern:{st.pattern}"
            elif st.func:
                target_display = f"Function:{st.func}"
        elif st.action == "assert":
            target_display = f"when:{st.when}" if st.when else "(常時)"
            value_display = _format_assert_cell([st.assert_spec])
        elif st.action == "save":
            target_display = st.save_spec.get("var", "")
            value_display = str(st.save_spec.get("from", st.save_spec.get("field", st.save_spec.get("css", ""))))
        elif st.action == "checkpoint":
            target_display = str(st.target)
        else:
            if isinstance(st.target, list):
                target_display = " / ".join(str(x) for x in st.target) if len(st.target) > 1 else (str(st.target[0]) if st.target else "")
                if len(st.target) > 1:
                    candidates.extend(str(x) for x in st.target)
            else:
                target_display = str(st.target)

            if isinstance(st.value, list):
                value_display = " / ".join(str(x) for x in st.value) if len(st.value) > 1 else (str(st.value[0]) if st.value else "")
                if len(st.value) > 1:
                    candidates.extend(str(x) for x in st.value)
            elif st.value != "":
                value_display = str(st.value)
            elif st.second > 0:
                value_display = f"{st.second}s"

        steps.append([
            str(len(steps) + 1),
            scope,
            st.action,
            target_display.replace("\t", " "),
            value_display.replace("\t", " "),
            " / ".join(candidates).replace("\t", " "),
            st.label,
        ])


def convert_to_tsv(yml: str) -> str:
    """YAML文字列を受け取り、定型手順と期待結果付き組み合わせ表のTSV文字列を返す。"""
    scenario = loader.load_scenario_from_text(yml)
    plan = expander.expand(scenario)

    steps: List[List[str]] = []
    if scenario.setup_steps:
        _collect_template_steps(scenario.setup_steps, "Setup", steps)
    _collect_template_steps(scenario.main_items, "Main", steps)
    if scenario.teardown_steps:
        _collect_template_steps(scenario.teardown_steps, "Teardown", steps)

    lines: List[str] = []
    lines.append("# [1] 定型手順")
    lines.append("\t".join(["seq", "scope", "action", "target", "value", "repeat_candidates", "label"]))
    for row in steps:
        lines.append("\t".join(row))

    for idx, meta in enumerate(plan.factor_metadata, start=1):
        factors = meta["factors"]
        cases = meta["cases"]
        if not cases:
            continue
        factor_names = [fname for fname, _ in factors]
        headers = ["pattern_no"] + factor_names + ["期待結果"]

        lines.append("")
        lines.append(f"# [2] {meta['loop_label']} 組み合わせ表 ({len(cases)}通り)")
        lines.append("\t".join(headers))
        for case in cases:
            row = [str(case.index)] + [
                str(case.params.get(fname, "-")).replace("\t", " ")
                for fname in factor_names
            ] + [_format_assert_cell(case.expectations)]
            lines.append("\t".join(row))

    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python yml_tsv_converter.py <input.yml> [output.tsv]")
        sys.exit(1)

    input_path = sys.argv[1]
    with open(input_path, encoding="utf-8") as f:
        tsv_text = convert_to_tsv(f.read())

    if len(sys.argv) >= 3:
        output_path = sys.argv[2]
        with open(output_path, "w", encoding="utf-8", newline="\n") as out:
            out.write(tsv_text)
        print(f"Saved: {output_path}")
    else:
        print(tsv_text)
