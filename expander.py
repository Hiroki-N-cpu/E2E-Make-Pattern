from copy import deepcopy
import itertools
import re
from typing import Any, Dict, List, Optional, Set, Tuple
import regex_parser
from model import ExpandedPlan, LoopBlock, Scenario, Step, TestCase


_VAR_PATTERN = re.compile(r"\$\{([a-zA-Z0-9_]+)\}")


def resolve_variables(obj: Any, variables: Optional[Dict[str, str]]) -> Any:
    """文字列・リスト・辞書内の ${var} を再帰的に置換する。未定義変数はそのまま残す。"""
    if not variables:
        return obj
    if isinstance(obj, str):
        return _VAR_PATTERN.sub(
            lambda m: str(variables[m.group(1)]) if m.group(1) in variables else m.group(0),
            obj,
        )
    if isinstance(obj, list):
        return [resolve_variables(item, variables) for item in obj]
    if isinstance(obj, dict):
        return {k: resolve_variables(v, variables) for k, v in obj.items()}
    return obj


def _dedupe_preserve_order(items: List[str]) -> List[str]:
    return list(dict.fromkeys(items))


def _expand_func_calls_with_trace(
    steps: List[Step], scenario: Scenario
) -> Tuple[List[Step], List[str]]:
    """通常関数呼び出し(call func)を再帰的に展開し、呼び出した関数名一覧も返す。"""
    result: List[Step] = []
    called: List[str] = []
    for st in steps:
        if st.action == "call" and st.func:
            called.append(st.func)
            sub_steps, sub_called = _expand_func_calls_with_trace(
                scenario.functions[st.func], scenario
            )
            result.extend(sub_steps)
            called.extend(sub_called)
        else:
            result.append(deepcopy(st))
    return result, _dedupe_preserve_order(called)


def _expand_func_calls(steps: List[Step], scenario: Scenario) -> List[Step]:
    """通常関数呼び出し(call func)を再帰的に展開する。call pattern はそのまま残す。"""
    expanded, _ = _expand_func_calls_with_trace(steps, scenario)
    return expanded


def _assign_unique_name(base: str, used: Set[str]) -> str:
    if base not in used:
        used.add(base)
        return base
    idx = 2
    while f"{base}_{idx}" in used:
        idx += 1
    name = f"{base}_{idx}"
    used.add(name)
    return name


def _format_seq(seq: List[str]) -> str:
    return " -> ".join(seq) if seq else "(スキップ)"


def _when_matches(when: Dict[str, Any], params: Dict[str, str]) -> bool:
    for key, expected in when.items():
        if key not in params:
            return False
        choices = [str(v) for v in expected] if isinstance(expected, list) else [str(expected)]
        if params[key] not in choices:
            return False
    return True


def _extract_array_factors(
    steps: List[Step],
    reserved_names: Set[str],
) -> List[Tuple[int, str, str, List[str]]]:
    """
    確定したステップ列から2要素以上の配列因子を抽出する。
    戻り値: [(step_idx, attr_name['target'|'value'], factor_name, choices), ...]
    """
    used = set(reserved_names)
    factors: List[Tuple[int, str, str, List[str]]] = []

    for idx, st in enumerate(steps):
        has_target_arr = isinstance(st.target, list) and len(st.target) > 1
        has_value_arr = isinstance(st.value, list) and len(st.value) > 1

        if has_target_arr:
            base = st.label if (st.label and not has_value_arr) else (
                f"{st.label}_target" if st.label else f"{st.action}_target"
            )
            fname = _assign_unique_name(base, used)
            factors.append((idx, "target", fname, [str(x) for x in st.target]))

        if has_value_arr:
            if st.label and not has_target_arr:
                base = st.label
            elif st.label:
                base = f"{st.label}_value"
            else:
                t_name = st.target[0] if isinstance(st.target, list) and st.target else st.target
                base = str(t_name) if t_name else f"{st.action}_value"
            fname = _assign_unique_name(base, used)
            factors.append((idx, "value", fname, [str(x) for x in st.value]))

    return factors


def _expand_loop_block(
    loop_block: LoopBlock,
    loop_num: int,
    scenario: Scenario,
    max_cases: int,
    current_total: int,
) -> Tuple[List[TestCase], List[str], Dict[str, Any]]:
    loop_label = loop_block.label or f"loop#{loop_num}"
    base_steps, direct_loop_funcs = _expand_func_calls_with_trace(loop_block.steps, scenario)

    # 1. Pattern 呼び出しを特定して名前付け
    used_names: Set[str] = set()
    pattern_slots: List[Tuple[int, str, str, List[List[str]]]] = []
    for idx, st in enumerate(base_steps):
        if st.action == "call" and st.pattern:
            seqs, _ = regex_parser.parse_pattern(scenario.patterns[st.pattern])
            fname = _assign_unique_name(st.label or st.pattern, used_names)
            pattern_slots.append((idx, st.pattern, fname, seqs))

    # 2. すべての Pattern 組み合わせと配列因子を事前収集し、上限と when の静的検証を行う
    pattern_combos = (
        list(
            itertools.product(
                *[list(enumerate(seqs, start=1)) for _, _, _, seqs in pattern_slots]
            )
        )
        if pattern_slots
        else [()]
    )

    branch_records = []
    all_factor_values: Dict[str, List[str]] = {}
    for _, _, fname, seqs in pattern_slots:
        all_factor_values[fname] = [_format_seq(seq) for seq in seqs]

    projected_count = 0
    has_any_assert_in_loop = False

    for p_combo in pattern_combos:
        pattern_params: Dict[str, str] = {}
        slot_map: Dict[int, List[str]] = {}
        branch_pattern_bindings: List[Dict[str, Any]] = []
        for slot_i, (step_idx, pattern_name, fname, _) in enumerate(pattern_slots):
            exp_idx, seq = p_combo[slot_i]
            slot_map[step_idx] = seq
            display = _format_seq(seq)
            pattern_params[fname] = display
            branch_pattern_bindings.append(
                {
                    "pattern": pattern_name,
                    "label": fname,
                    "expansion_index": exp_idx,
                    "functions": list(seq),
                    "display": display,
                }
            )

        # Pattern を関数の中身へ展開したステップ列を作る
        concrete_steps: List[Step] = []
        branch_funcs: List[str] = list(direct_loop_funcs)
        for idx, st in enumerate(base_steps):
            if idx in slot_map:
                for fn in slot_map[idx]:
                    branch_funcs.append(fn)
                    sub_steps, sub_called = _expand_func_calls_with_trace(
                        scenario.functions[fn], scenario
                    )
                    concrete_steps.extend(sub_steps)
                    branch_funcs.extend(sub_called)
            else:
                concrete_steps.append(deepcopy(st))
        branch_called_functions = _dedupe_preserve_order(branch_funcs)

        if any(s.action == "assert" for s in concrete_steps):
            has_any_assert_in_loop = True

        arr_factors = _extract_array_factors(concrete_steps, set(pattern_params.keys()))
        for _, _, fname, choices in arr_factors:
            if fname not in all_factor_values:
                all_factor_values[fname] = []
            for ch in choices:
                if ch not in all_factor_values[fname]:
                    all_factor_values[fname].append(ch)

        arr_combos = (
            list(itertools.product(*[choices for _, _, _, choices in arr_factors]))
            if arr_factors
            else [()]
        )
        projected_count += len(arr_combos)
        if current_total + projected_count > max_cases:
            raise ValueError(
                f"展開ケース数 ({current_total + projected_count}) が上限 ({max_cases}) を超えました。"
            )

        branch_records.append(
            (
                concrete_steps,
                pattern_params,
                arr_factors,
                arr_combos,
                branch_pattern_bindings,
                branch_called_functions,
            )
        )

    # この LoopBlock に適用される Expectations ルールを収集
    loop_checkpoints: Set[str] = {
        str(st.target)
        for concrete_steps, _, _, _, _, _ in branch_records
        for st in concrete_steps
        if st.action == "checkpoint" and st.target
    }
    target_rules = [
        rule
        for rule in scenario.expectations
        if rule.at == "" or rule.at in loop_checkpoints
    ]
    if target_rules:
        has_any_assert_in_loop = True

    # 3. すべての assert（インライン + Expectations）の when 節を静的検証（誤記検出）
    def _validate_when_dict(when_dict: Optional[Dict[str, Any]]) -> None:
        if when_dict is None:
            return
        for w_key, w_val in when_dict.items():
            if w_key not in all_factor_values:
                raise ValueError(
                    f"when に存在しない因子/LABEL '{w_key}' が指定されています。"
                    f"利用可能: {list(all_factor_values.keys())}"
                )
            expected_vals = (
                [str(v) for v in w_val] if isinstance(w_val, list) else [str(w_val)]
            )
            valid_candidates = set(all_factor_values[w_key])
            for ev in expected_vals:
                if ev not in valid_candidates:
                    raise ValueError(
                        f"when の因子 '{w_key}' に存在しない値 '{ev}' が指定されています。"
                        f"候補: {all_factor_values[w_key]}"
                    )

    for concrete_steps, _, _, _, _, _ in branch_records:
        for st in concrete_steps:
            if st.action == "assert":
                _validate_when_dict(st.when)
    for rule in target_rules:
        _validate_when_dict(rule.when)

    # 4. TestCase 群を生成
    cases: List[TestCase] = []
    warnings: List[str] = []

    for concrete_steps, pattern_params, arr_factors, arr_combos, branch_bindings, branch_called in branch_records:
        for a_combo in arr_combos:
            params = dict(pattern_params)
            resolved_steps = deepcopy(concrete_steps)

            for f_idx, (step_idx, attr_name, fname, _) in enumerate(arr_factors):
                chosen_val = a_combo[f_idx]
                params[fname] = chosen_val
                if attr_name == "target":
                    resolved_steps[step_idx].target = chosen_val
                else:
                    resolved_steps[step_idx].value = chosen_val

            # 単一要素リストを文字列に揃える（非反復操作）＋ checkpoint へ Expectations 差し込み
            final_steps: List[Step] = []
            expectations: List[Dict[str, Any]] = []
            for st in resolved_steps:
                if isinstance(st.target, list) and len(st.target) == 1:
                    st.target = st.target[0]
                if isinstance(st.value, list) and len(st.value) == 1:
                    st.value = st.value[0]

                if st.action == "checkpoint":
                    cp_name = str(st.target)
                    for rule in target_rules:
                        if rule.at == cp_name and (rule.when is None or _when_matches(rule.when, params)):
                            final_steps.append(
                                Step(action="assert", when=rule.when, assert_spec=deepcopy(rule.assert_spec))
                            )
                            expectations.append(deepcopy(rule.assert_spec))
                elif st.action == "assert":
                    if st.when is None or _when_matches(st.when, params):
                        final_steps.append(st)
                        expectations.append(deepcopy(st.assert_spec))
                else:
                    final_steps.append(st)

            # at 未指定のルールは周回末尾で評価
            for rule in target_rules:
                if rule.at == "" and (rule.when is None or _when_matches(rule.when, params)):
                    final_steps.append(
                        Step(action="assert", when=rule.when, assert_spec=deepcopy(rule.assert_spec))
                    )
                    expectations.append(deepcopy(rule.assert_spec))

            case_id = (
                ",".join(f"{k}={v}" for k, v in params.items())
                if params
                else f"{loop_label}_{len(cases) + 1}"
            )
            if has_any_assert_in_loop and not expectations:
                warnings.append(
                    f"ケース '{case_id}' では一致する when 条件がなく、評価される assert が 0 件です。"
                )

            cases.append(
                TestCase(
                    id=case_id,
                    index=current_total + len(cases) + 1,
                    loop_label=loop_label,
                    params=params,
                    steps=final_steps,
                    expectations=expectations,
                    pattern_bindings=deepcopy(branch_bindings),
                    called_functions=list(branch_called),
                )
            )

    meta = {
        "loop_label": loop_label,
        "factors": [(k, v) for k, v in all_factor_values.items()],
        "cases": cases,
    }
    return cases, warnings, meta


def expand(scenario: Scenario, max_cases: int = 1000) -> ExpandedPlan:
    """Scenario を展開し、実行・表出力・dry-run 共通の ExpandedPlan を返す。"""
    setup_steps = _expand_func_calls(scenario.setup_steps, scenario)
    teardown_steps = _expand_func_calls(scenario.teardown_steps, scenario)

    loop_indices = [i for i, item in enumerate(scenario.main_items) if isinstance(item, LoopBlock)]

    if not loop_indices:
        # loop が無い場合は Main 全体を 1 ケースとして扱う
        raw_main_steps, main_called = _expand_func_calls_with_trace(
            scenario.main_items, scenario  # type: ignore[arg-type]
        )
        main_steps: List[Step] = []
        expectations: List[Dict[str, Any]] = []
        for rule in scenario.expectations:
            if rule.when:
                raise ValueError(
                    f"loop が存在しないシナリオでは when 条件 {rule.when} を使用できません。"
                )
        for st in raw_main_steps:
            if st.action == "checkpoint":
                cp_name = str(st.target)
                for rule in scenario.expectations:
                    if rule.at == cp_name:
                        main_steps.append(Step(action="assert", assert_spec=deepcopy(rule.assert_spec)))
                        expectations.append(deepcopy(rule.assert_spec))
            elif st.action == "assert":
                main_steps.append(st)
                expectations.append(deepcopy(st.assert_spec))
            else:
                main_steps.append(st)
        for rule in scenario.expectations:
            if rule.at == "":
                main_steps.append(Step(action="assert", assert_spec=deepcopy(rule.assert_spec)))
                expectations.append(deepcopy(rule.assert_spec))

        single_case = TestCase(
            id="default",
            index=1,
            loop_label="Main",
            params={},
            steps=main_steps,
            expectations=expectations,
            pattern_bindings=[],
            called_functions=main_called,
        )
        return ExpandedPlan(
            url=scenario.url,
            setup_steps=setup_steps,
            cases=[single_case],
            teardown_steps=teardown_steps,
        )

    first_loop_idx = loop_indices[0]
    last_loop_idx = loop_indices[-1]

    pre_main_steps = _expand_func_calls(
        scenario.main_items[:first_loop_idx], scenario  # type: ignore[arg-type]
    )
    post_main_steps = _expand_func_calls(
        scenario.main_items[last_loop_idx + 1 :], scenario  # type: ignore[arg-type]
    )
    setup_steps.extend(pre_main_steps)
    teardown_steps = post_main_steps + teardown_steps

    all_cases: List[TestCase] = []
    all_warnings: List[str] = []
    factor_metadata: List[Dict[str, Any]] = []
    loop_num = 0

    for item in scenario.main_items[first_loop_idx : last_loop_idx + 1]:
        if isinstance(item, LoopBlock):
            loop_num += 1
            cases, warnings, meta = _expand_loop_block(
                item, loop_num, scenario, max_cases, len(all_cases)
            )
            all_cases.extend(cases)
            all_warnings.extend(warnings)
            factor_metadata.append(meta)
        else:
            # 複数 loop 間に挟まれた単発ステップがあれば警告または setup/teardown と区別
            expanded = _expand_func_calls([item], scenario)
            if all_cases:
                all_cases[-1].steps.extend(expanded)

    return ExpandedPlan(
        url=scenario.url,
        setup_steps=setup_steps,
        cases=all_cases,
        teardown_steps=teardown_steps,
        warnings=all_warnings,
        factor_metadata=factor_metadata,
    )
