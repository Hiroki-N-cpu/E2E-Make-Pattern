import sys
from typing import Any, Dict, List
import expander
import loader
import regex_parser
from model import LoopBlock, Scenario, Step


def _format_pattern_choice(seq: List[str]) -> str:
    return " -> ".join(seq) if seq else "(スキップ)"


def _format_step_plain(st: Step, override_target: Any = None, override_val: Any = None) -> str:
    target = override_target if override_target is not None else st.target
    val = override_val if override_val is not None else st.value

    if isinstance(target, list):
        target = target[0] if target else ""
    if isinstance(val, list):
        val = val[0] if val else ""

    if st.action == "click":
        return f"「{target}」をクリック"
    if st.action == "dblclick":
        return f"「{target}」をダブルクリック"
    if st.action == "input":
        return f"{target} に「{val}」を入力"
    if st.action == "select":
        return f"{target} で「{val}」を選択"
    if st.action == "wait":
        if st.second > 0:
            return f"{st.second}秒待機"
        return f"「{target}」が表示されるまで待機"
    if st.action == "save":
        return f"変数 ${{{st.save_spec.get('var', '')}}} を保存"
    if st.action == "checkpoint":
        return f"チェックポイント「{target}」"
    return f"{st.action} ({target})"


def _describe_pattern_seq(seq: List[str], scenario: Scenario) -> str:
    if not seq:
        return "スキップ（実行なし）"
    parts: List[str] = []
    for fn in seq:
        for st in scenario.functions.get(fn, []):
            if st.action == "call" and st.func:
                parts.append(_describe_pattern_seq([st.func], scenario))
            elif st.action != "assert":
                parts.append(_format_step_plain(st))
    return " → ".join(parts) if parts else " → ".join(seq)


def _format_choice_list(values: List[Any]) -> str:
    return " / ".join(f"`{v}`" for v in values)


def _format_step_md(st: Step) -> str:
    if st.action == "click":
        target = (
            _format_choice_list(st.target)
            if isinstance(st.target, list) and len(st.target) > 1
            else f"`{st.target[0] if isinstance(st.target, list) else st.target}`"
        )
        return f"{target} をクリック"
    if st.action == "dblclick":
        target = (
            _format_choice_list(st.target)
            if isinstance(st.target, list) and len(st.target) > 1
            else f"`{st.target[0] if isinstance(st.target, list) else st.target}`"
        )
        return f"{target} をダブルクリック"
    if st.action == "input":
        target = st.target[0] if isinstance(st.target, list) else st.target
        v = (
            _format_choice_list(st.value)
            if isinstance(st.value, list) and len(st.value) > 1
            else f"`{st.value[0] if isinstance(st.value, list) else st.value}`"
        )
        return f"`{target}` に {v} を入力"
    if st.action == "select":
        target = st.target[0] if isinstance(st.target, list) else st.target
        v = (
            _format_choice_list(st.value)
            if isinstance(st.value, list) and len(st.value) > 1
            else f"`{st.value[0] if isinstance(st.value, list) else st.value}`"
        )
        return f"`{target}` で {v} を選択"
    if st.action == "wait":
        if st.second > 0:
            return f"{st.second}秒待機"
        target = st.target[0] if isinstance(st.target, list) else st.target
        return f"`{target}` が表示されるまで待機"
    if st.action == "save":
        spec = st.save_spec
        src = spec.get("from", spec.get("field", spec.get("css", "")))
        return f"**変数保存（`save`）**：`${{{spec.get('var', '')}}}` ← `{src}`"
    if st.action == "assert":
        return _format_assert_md(st)
    if st.action == "checkpoint":
        return f"**チェックポイント**：`{st.target}`"
    return f"{st.action} ({st.target})"


def _format_assert_summary(spec: Dict[str, Any]) -> str:
    checks = []
    for key in ("url", "text", "not_text"):
        if key in spec:
            vals = spec[key] if isinstance(spec[key], list) else [spec[key]]
            checks.append(f"{key}: {', '.join(str(v) for v in vals)}")
    if "fields" in spec and isinstance(spec["fields"], dict):
        f_str = ", ".join(f"{k}={v}" for k, v in spec["fields"].items())
        checks.append(f"fields: {f_str}")
    return " / ".join(checks) if checks else "(条件なし)"


def _format_assert_md(st: Step) -> str:
    spec = st.assert_spec or {}
    checks = []
    for key in ("url", "text", "not_text"):
        if key in spec:
            vals = spec[key] if isinstance(spec[key], list) else [spec[key]]
            checks.append(f"{key}: {', '.join(f'`{v}`' for v in vals)}")
    if "fields" in spec and isinstance(spec["fields"], dict):
        f_str = ", ".join(f"`{k}`=`{v}`" for k, v in spec["fields"].items())
        checks.append(f"fields: {f_str}")
    when_prefix = ""
    if st.when:
        w_str = ", ".join(f"`{k}`=`{v}`" for k, v in st.when.items())
        when_prefix = f"[when: {w_str}] "
    return f"**期待結果を検証（`expect`）**：{when_prefix}{' / '.join(checks)}"


def _format_expectations_cell(expectations: List[Dict[str, Any]]) -> str:
    if not expectations:
        return "(なし)"
    return " ; ".join(_format_assert_summary(spec) for spec in expectations).replace("|", "\\|")


def _render_steps_md(items: List[Any], scenario: Scenario, indent: str = "") -> List[str]:
    lines: List[str] = []
    step_no = 1
    for item in items:
        if isinstance(item, LoopBlock):
            lbl = f" `{item.label}`" if item.label else ""
            lines.append(f"{indent}{step_no}. **以下の手順を全パターン分繰り返す（`loop`{lbl}）**")
            lines.extend(_render_steps_md(item.steps, scenario, indent=indent + "   "))
            step_no += 1
            continue

        st: Step = item
        if st.action == "call":
            if st.func:
                lines.append(f"{indent}{step_no}. **関数 `{st.func}` を実行**")
                sub_steps = scenario.functions.get(st.func, [])
                if sub_steps:
                    lines.extend(_render_steps_md(sub_steps, scenario, indent=indent + "   "))
            elif st.pattern:
                seqs, _ = regex_parser.parse_pattern(scenario.patterns[st.pattern])
                lbl_note = f" [label: `{st.label}`]" if st.label else ""
                lines.append(f"{indent}{step_no}. **パターン `{st.pattern}`{lbl_note} を実行**（全 {len(seqs)} 通り）")
                for p_idx, seq in enumerate(seqs, start=1):
                    lines.append(f"{indent}   - パターン{p_idx}: `{_format_pattern_choice(seq)}`")
                    if seq:
                        combined: List[Step] = []
                        for fn in seq:
                            combined.extend(scenario.functions.get(fn, []))
                        if combined:
                            lines.extend(_render_steps_md(combined, scenario, indent=indent + "     "))
            step_no += 1
            continue

        lbl_suffix = f" `[label: {st.label}]`" if st.label else ""
        lines.append(f"{indent}{step_no}. {_format_step_md(st)}{lbl_suffix}")
        step_no += 1
    return lines


def _build_display_value_map(loop_block: LoopBlock, scenario: Scenario, factors: List[Any]) -> Dict[str, Dict[str, str]]:
    """因子名と生値 -> 表示用の具体操作説明へのマップを作る。"""
    expanded_steps = expander._expand_func_calls(loop_block.steps, scenario)
    display_map: Dict[str, Dict[str, str]] = {}

    used_names = set()
    for st in expanded_steps:
        if st.action == "call" and st.pattern:
            fname = expander._assign_unique_name(st.label or st.pattern, used_names)
            seqs, _ = regex_parser.parse_pattern(scenario.patterns[st.pattern])
            display_map[fname] = {
                _format_pattern_choice(seq): _describe_pattern_seq(seq, scenario)
                for seq in seqs
            }

    # 配列因子についてステップから日本語表現を作る
    def _scan_steps_for_arrays(steps: List[Step], reserved: set) -> None:
        for fname, choices in factors:
            if fname in display_map:
                continue
            # 対応するステップを探す
            for st in steps:
                if isinstance(st.target, list) and len(st.target) > 1:
                    if st.label == fname or (not st.label and fname.startswith(f"{st.action}_target")):
                        display_map[fname] = {
                            str(v): _format_step_plain(st, override_target=v) for v in choices
                        }
                        break
                if isinstance(st.value, list) and len(st.value) > 1:
                    t_name = st.target[0] if isinstance(st.target, list) and st.target else st.target
                    if st.label == fname or (not st.label and (fname == str(t_name) or fname.startswith(f"{st.action}_value"))):
                        display_map[fname] = {
                            str(v): _format_step_plain(st, override_target=t_name, override_val=v)
                            for v in choices
                        }
                        break

    all_candidate_steps = list(expanded_steps)
    for fn_steps in scenario.functions.values():
        all_candidate_steps.extend(fn_steps)
    _scan_steps_for_arrays(all_candidate_steps, used_names)
    return display_map


def _render_combination_tree_text(loop_idx: int, factors: List[Any], display_map: Dict[str, Dict[str, str]], cases: List[Any]) -> List[str]:
    total = len(cases)
    lines = ["```text", f"loop#{loop_idx} (全 {total} 通り)"]
    if not factors:
        lines.append(f"└── 固定手順  --> [#1]")
        lines.append("```")
        return lines

    # 実ケースに存在するツリー構造を階層順に構築
    def _walk(depth: int, prefix: str, subset: List[Any]) -> None:
        fname, ordered_vals = factors[depth]
        is_last_level = depth == len(factors) - 1
        present_vals = [v for v in ordered_vals if any(c.params.get(fname) == v for c in subset)]

        # {0,1} のような「スキップ / 実行」2択の判定
        if len(present_vals) == 2 and present_vals[0] == "(スキップ)":
            action_desc = display_map.get(fname, {}).get(present_vals[1], present_vals[1])
            question = f"{action_desc}する？"
            lines.append(f"{prefix}└── {question}")
            sub_prefix = prefix + "    "
            choices = [("しない(スキップ)", present_vals[0]), ("する", present_vals[1])]
            for i, (label, raw_val) in enumerate(choices):
                is_last = i == len(choices) - 1
                branch = "└── " if is_last else "├── "
                next_subset = [c for c in subset if c.params.get(fname) == raw_val]
                if is_last_level:
                    for c in next_subset:
                        lines.append(f"{sub_prefix}{branch}{label}  --> [#{c.index}]")
                else:
                    lines.append(f"{sub_prefix}{branch}{label}")
                    _walk(depth + 1, sub_prefix + ("    " if is_last else "│   "), next_subset)
            return

        for i, raw_val in enumerate(present_vals):
            is_last = i == len(present_vals) - 1
            branch = "└── " if is_last else "├── "
            disp = display_map.get(fname, {}).get(raw_val, raw_val)
            next_subset = [c for c in subset if c.params.get(fname) == raw_val]
            if is_last_level:
                for c in next_subset:
                    lines.append(f"{prefix}{branch}{disp}  --> [#{c.index}]")
            else:
                lines.append(f"{prefix}{branch}{disp}")
                _walk(depth + 1, prefix + ("    " if is_last else "│   "), next_subset)

    _walk(0, "", cases)
    lines.append("```")
    return lines


def _render_combination_tree_mermaid(loop_idx: int, factors: List[Any], display_map: Dict[str, Dict[str, str]], cases: List[Any]) -> List[str]:
    total = len(cases)
    lines = ["```mermaid", "graph LR", f'    ROOT(["loop#{loop_idx}<br/>全 {total} 通り"])']
    seq = [0]

    def _new_id() -> str:
        seq[0] += 1
        return f"T{seq[0]}"

    def _esc(text: Any) -> str:
        return str(text).replace('"', "'")

    def _walk(parent_id: str, depth: int, subset: List[Any]) -> None:
        if depth >= len(factors):
            return
        fname, ordered_vals = factors[depth]
        is_last_level = depth == len(factors) - 1
        present_vals = [v for v in ordered_vals if any(c.params.get(fname) == v for c in subset)]
        for raw_val in present_vals:
            disp = display_map.get(fname, {}).get(raw_val, raw_val)
            next_subset = [c for c in subset if c.params.get(fname) == raw_val]
            nid = _new_id()
            if is_last_level:
                c = next_subset[0]
                lines.append(f'    {nid}["{_esc(disp)}<br/>(#{c.index})"]')
                lines.append(f'    {parent_id} -->|"{_esc(fname)}"| {nid}')
            else:
                lines.append(f'    {nid}["{_esc(disp)}"]')
                lines.append(f'    {parent_id} -->|"{_esc(fname)}"| {nid}')
                _walk(nid, depth + 1, next_subset)

    _walk("ROOT", 0, cases)
    lines.append("```")
    return lines


def convert_to_markdown(yml: str, title: str = "テストシナリオ概要") -> str:
    """YAML文字列を読み込み、手順サマリー＋期待結果付き組み合わせ表＋ツリーのMarkdownを返す。"""
    scenario = loader.load_scenario_from_text(yml)
    plan = expander.expand(scenario)

    md_lines = [f"# {title}", "", "## 1. 操作手順の全体フロー", ""]
    if scenario.setup_steps:
        md_lines.append("### Setup（前処理）")
        md_lines.extend(_render_steps_md(scenario.setup_steps, scenario))
        md_lines.append("")
    md_lines.extend(_render_steps_md(scenario.main_items, scenario))
    if scenario.teardown_steps:
        md_lines.append("")
        md_lines.append("### Teardown（後片付け）")
        md_lines.extend(_render_steps_md(scenario.teardown_steps, scenario))

    if scenario.expectations:
        md_lines.append("")
        md_lines.append("### Expectations（期待結果ルール）")
        for r_idx, rule in enumerate(scenario.expectations, start=1):
            at_label = f"`{rule.at}`" if rule.at else "`(loop末尾)`"
            when_label = (
                " / ".join(f"`{k}`=`{v}`" for k, v in rule.when.items())
                if rule.when
                else "`(全ケース)`"
            )
            summary = _format_assert_summary(rule.assert_spec)
            md_lines.append(f"{r_idx}. at: {at_label} / when: {when_label} → {summary}")

    loop_blocks = [item for item in scenario.main_items if isinstance(item, LoopBlock)]

    for idx, meta in enumerate(plan.factor_metadata, start=1):
        factors = meta["factors"]
        cases = meta["cases"]
        if not factors and not cases:
            continue
        display_map = _build_display_value_map(loop_blocks[idx - 1], scenario, factors)

        headers = ["No"] + [fname for fname, _ in factors] + ["期待結果"]
        md_lines.extend([
            "",
            f"## 2.{idx}. `{meta['loop_label']}` テストケース組み合わせ表（全 {len(cases)} 通り）",
            "",
            "| " + " | ".join(headers) + " |",
            "| " + " | ".join(["---"] * len(headers)) + " |",
        ])

        for case in cases:
            param_cells = []
            for fname, _ in factors:
                raw_val = case.params.get(fname, "-")
                disp = display_map.get(fname, {}).get(raw_val, raw_val)
                param_cells.append(str(disp).replace("|", "\\|"))
            exp_cell = _format_expectations_cell(case.expectations)
            cells = [str(case.index)] + param_cells + [exp_cell]
            md_lines.append("| " + " | ".join(cells) + " |")

        md_lines.extend([
            "",
            f"### 2.{idx}.1. 組み合わせツリー（テキスト形式）",
            "",
        ])
        md_lines.extend(_render_combination_tree_text(idx, factors, display_map, cases))

        md_lines.extend([
            "",
            f"### 2.{idx}.2. 組み合わせツリー（Mermaid形式）",
            "",
        ])
        md_lines.extend(_render_combination_tree_mermaid(idx, factors, display_map, cases))

    if plan.warnings:
        md_lines.extend(["", "## 3. 検証上の警告", ""])
        for w in plan.warnings:
            md_lines.append(f"- {w}")

    return "\n".join(md_lines) + "\n"


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python yml_md_converter.py <input.yml> [output.md]")
        sys.exit(1)

    input_path = sys.argv[1]
    with open(input_path, encoding="utf-8") as f:
        md_text = convert_to_markdown(f.read(), title=f"テストシナリオ: {input_path}")

    if len(sys.argv) >= 3:
        output_path = sys.argv[2]
        with open(output_path, "w", encoding="utf-8", newline="\n") as out:
            out.write(md_text)
        print(f"Saved: {output_path}")
    else:
        print(md_text)
