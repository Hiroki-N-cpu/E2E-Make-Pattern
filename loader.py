from typing import Any, Dict, List, Set, Tuple, Union
import yaml
import regex_parser
from model import ExpectationRule, LoopBlock, Scenario, Step
from operation_definition import valid_action
from operation_elements import OPERATION_KEY_REF_DICT


DEFAULT_URL = "https://my.redmine.jp/demo/"

_TRADITIONAL_KEYS = {
    "A", "ACTION", "O", "OBJECT", "VAL", "VALUE", "SEC", "SECOND",
    "FUNC", "FUNCTION", "P", "PATTERN", "LABEL", "I", "ITERATABLE",
    "S", "STATUS", "OBJECT_STATUS", "PRED", "IS_PREDICATE",
    "SEL", "IS_SELECTOR", "TO", "ACTION_TO", "T", "TIMES",
}


def _is_traditional_op(raw_op: Dict[str, Any]) -> bool:
    return any(str(k).upper() in {"A", "ACTION"} for k in raw_op.keys())


def _parse_assert_block(raw_spec: Any, label: str = "") -> Step:
    if not isinstance(raw_spec, dict):
        raise ValueError("assert / expect ブロックは辞書形式で記述してください。")
    spec = dict(raw_spec)
    when = spec.pop("when", None)
    if when is not None and not isinstance(when, dict):
        raise ValueError("expect / assert の when は辞書形式で記述してください。")
    return Step(action="assert", label=label, when=when, assert_spec=spec)


def _parse_save_block(raw_spec: Any, label: str = "") -> Step:
    if not isinstance(raw_spec, dict):
        raise ValueError("save ブロックは辞書形式で記述してください。")
    if "var" in raw_spec:
        spec = dict(raw_spec)
    elif len(raw_spec) == 1:
        var_name, source = next(iter(raw_spec.items()))
        if isinstance(source, dict):
            spec = {"var": str(var_name), **source}
        else:
            spec = {"var": str(var_name), "from": str(source)}
    else:
        raise ValueError("save ブロックには 'var' または '{ 変数名: 取得元 }' を指定してください。")
    if not spec.get("var"):
        raise ValueError("save ブロックの変数名 'var' が空です。")
    return Step(action="save", label=label, save_spec=spec)


def _parse_traditional_op(raw_op: Dict[str, Any]) -> Step:
    norm: Dict[str, Any] = {}
    for k, v in raw_op.items():
        uk = str(k).upper()
        if uk in OPERATION_KEY_REF_DICT:
            norm[OPERATION_KEY_REF_DICT[uk]] = v
        elif uk not in _TRADITIONAL_KEYS:
            raise ValueError(f"未対応の操作キーです: {k}")

    action = str(norm.get("action", "")).lower()
    if not action or not valid_action(action):
        raise ValueError(f"不正な action です: {norm.get('action')}")

    sec = norm.get("second", 0)
    if sec != "" and sec is not None:
        sec = int(sec)
    else:
        sec = 0

    return Step(
        action=action,
        target=norm.get("objects", ""),
        value=norm.get("values", ""),
        second=sec,
        func=str(norm.get("call_function_name", "")),
        pattern=str(norm.get("call_pattern_name", "")),
        label=str(norm.get("label", "")),
        assert_spec=norm.get("assert_spec", {}) or {},
    )


def _extract_label(raw_op: Dict[str, Any]) -> str:
    for k in ("label", "LABEL"):
        if k in raw_op and raw_op[k] is not None:
            return str(raw_op[k])
    return ""


def _parse_verb_op(
    raw_op: Dict[str, Any],
    func_names: Set[str],
    pattern_names: Set[str],
) -> List[Step]:
    top_label = _extract_label(raw_op)

    if "expect" in raw_op or "assert" in raw_op:
        key = "expect" if "expect" in raw_op else "assert"
        return [_parse_assert_block(raw_op[key], label=top_label)]

    if "save" in raw_op:
        return [_parse_save_block(raw_op["save"], label=top_label)]

    if "checkpoint" in raw_op:
        cp = raw_op["checkpoint"]
        if not isinstance(cp, str) or not cp.strip():
            raise ValueError("checkpoint には空でない名前（文字列）を指定してください。")
        return [Step(action="checkpoint", target=cp.strip(), label=top_label)]

    for click_action in ("click", "dblclick"):
        if click_action in raw_op:
            spec = raw_op[click_action]
            if isinstance(spec, dict):
                lbl = _extract_label(spec) or top_label
                target = spec.get("target", spec.get("O", spec.get("object", "")))
                return [Step(action=click_action, target=target, label=lbl)]
            return [Step(action=click_action, target=spec, label=top_label)]

    if "fill" in raw_op:
        spec = raw_op["fill"]
        if not isinstance(spec, dict):
            raise ValueError("fill は '{ 項目名: 値 }' の辞書形式で記述してください。")
        lbl = _extract_label(spec) or top_label
        field_items = [(k, v) for k, v in spec.items() if str(k).lower() != "label"]
        if not field_items:
            raise ValueError("fill に入力項目がありません。")
        if lbl and len(field_items) > 1:
            raise ValueError("複数項目をまとめた fill には単一の label を付けられません。項目ごとに分けて記述してください。")
        steps = []
        for field_name, val in field_items:
            steps.append(Step(action="input", target=str(field_name), value=val, label=lbl))
        return steps

    if "select" in raw_op:
        spec = raw_op["select"]
        if not isinstance(spec, dict):
            raise ValueError("select は '{ 項目名: 値 }' の辞書形式で記述してください。")
        lbl = _extract_label(spec) or top_label
        field_items = [(k, v) for k, v in spec.items() if str(k).lower() != "label"]
        if not field_items:
            raise ValueError("select に選択項目がありません。")
        if lbl and len(field_items) > 1:
            raise ValueError("複数項目をまとめた select には単一の label を付けられません。項目ごとに分けて記述してください。")
        steps = []
        for field_name, val in field_items:
            steps.append(Step(action="select", target=str(field_name), value=val, label=lbl))
        return steps

    if "wait" in raw_op:
        spec = raw_op["wait"]
        if isinstance(spec, bool):
            raise ValueError("wait に真偽値は指定できません。")
        if isinstance(spec, int):
            return [Step(action="wait", second=spec, label=top_label)]
        if isinstance(spec, str):
            return [Step(action="wait", target=spec, label=top_label)]
        if isinstance(spec, dict):
            lbl = _extract_label(spec) or top_label
            sec = spec.get("sec", spec.get("second", 0))
            target = spec.get("target", spec.get("O", spec.get("object", "")))
            return [Step(action="wait", target=target, second=int(sec) if sec else 0, label=lbl)]
        raise ValueError(f"wait の指定が不正です: {spec}")

    if "call" in raw_op:
        spec = raw_op["call"]
        if isinstance(spec, str):
            if spec in func_names:
                return [Step(action="call", func=spec, label=top_label)]
            if spec in pattern_names:
                return [Step(action="call", pattern=spec, label=top_label)]
            raise ValueError(f"call で指定された関数またはパターン '{spec}' が未定義です。")
        if isinstance(spec, dict):
            lbl = _extract_label(spec) or top_label
            func_name = spec.get("func", spec.get("function", spec.get("FUNC", "")))
            pat_name = spec.get("pattern", spec.get("P", ""))
            if not func_name and not pat_name:
                raise ValueError("call には func または pattern を指定してください。")
            return [Step(action="call", func=str(func_name), pattern=str(pat_name), label=lbl)]
        raise ValueError(f"call の指定が不正です: {spec}")

    raise ValueError(f"解釈できない操作記述です: {raw_op}")


def _parse_step_list(
    raw_ops: Any,
    func_names: Set[str],
    pattern_names: Set[str],
    allow_loop: bool = False,
) -> List[Union[Step, LoopBlock]]:
    if raw_ops is None:
        return []
    if not isinstance(raw_ops, list):
        raise ValueError("操作リストは配列で記述してください。")

    items: List[Union[Step, LoopBlock]] = []
    for raw_op in raw_ops:
        if not isinstance(raw_op, dict):
            raise ValueError(f"各操作は辞書形式で記述してください: {raw_op}")

        if "loop" in raw_op:
            if not allow_loop:
                raise ValueError("Function や Setup/Teardown 内にネストした loop は記述できません。")
            loop_label = _extract_label(raw_op)
            inner_steps = _parse_step_list(
                raw_op["loop"], func_names, pattern_names, allow_loop=False
            )
            items.append(LoopBlock(steps=inner_steps, label=loop_label))
            continue

        if _is_traditional_op(raw_op):
            items.append(_parse_traditional_op(raw_op))
        else:
            items.extend(_parse_verb_op(raw_op, func_names, pattern_names))
    return items


def _validate_scenario(scenario: Scenario) -> None:
    func_names = set(scenario.functions.keys())
    pattern_names = set(scenario.patterns.keys())

    # 1. Patterns が参照する関数名と文法を検証
    pattern_used_funcs: Dict[str, Set[str]] = {}
    for pat_name, pat_expr in scenario.patterns.items():
        try:
            _, used_funcs = regex_parser.parse_pattern(pat_expr)
        except Exception as exc:
            raise ValueError(f"Pattern '{pat_name}' の構文エラー: {exc}") from exc
        for fn in used_funcs:
            if fn not in func_names:
                raise ValueError(f"Pattern '{pat_name}' が未定義の Function '{fn}' を参照しています。")
        pattern_used_funcs[pat_name] = set(used_funcs)

    # 2. 全 Step 内の call 先の存在確認
    def _check_steps(steps: List[Step]) -> None:
        for st in steps:
            if st.action == "call":
                if st.func and st.func not in func_names:
                    raise ValueError(f"未定義の Function '{st.func}' が呼び出されています。")
                if st.pattern and st.pattern not in pattern_names:
                    raise ValueError(f"未定義の Pattern '{st.pattern}' が呼び出されています。")
                if not st.func and not st.pattern:
                    raise ValueError("call 操作に Function 名も Pattern 名も指定されていません。")

    for fn_steps in scenario.functions.values():
        _check_steps(fn_steps)
    _check_steps(scenario.setup_steps)
    _check_steps(scenario.teardown_steps)
    for item in scenario.main_items:
        if isinstance(item, LoopBlock):
            _check_steps(item.steps)
        else:
            _check_steps([item])

    # 3. Functions の循環参照チェック (DFS)
    state: Dict[str, int] = {}  # 0=unvisited, 1=visiting, 2=visited

    def _dfs(fn_name: str, stack: List[str]) -> None:
        st_val = state.get(fn_name, 0)
        if st_val == 1:
            cycle = " -> ".join(stack + [fn_name])
            raise ValueError(f"Function の循環参照を検出しました: {cycle}")
        if st_val == 2:
            return
        state[fn_name] = 1
        for st in scenario.functions[fn_name]:
            if st.action == "call":
                if st.func:
                    _dfs(st.func, stack + [fn_name])
                if st.pattern:
                    for p_fn in pattern_used_funcs[st.pattern]:
                        _dfs(p_fn, stack + [fn_name])
        state[fn_name] = 2

    for fn in scenario.functions:
        _dfs(fn, [])

    # 4. 各 LoopBlock 内での LABEL 重複・予約語チェック
    def _collect_labels_in_steps(steps: List[Step], seen: Set[str]) -> None:
        for st in steps:
            if st.label:
                if st.label in {"called", "default"}:
                    raise ValueError(f"予約語 '{st.label}' は LABEL 名として使用できません。")
                if st.label in seen:
                    raise ValueError(f"同一 loop 内で LABEL '{st.label}' が重複しています。")
                seen.add(st.label)
            if st.action == "call":
                if st.func:
                    _collect_labels_in_steps(scenario.functions[st.func], seen)
                if st.pattern:
                    for p_fn in pattern_used_funcs[st.pattern]:
                        _collect_labels_in_steps(scenario.functions[p_fn], seen)

    for item in scenario.main_items:
        if isinstance(item, LoopBlock):
            _collect_labels_in_steps(item.steps, set())

    # 5. Expectations の at 参照先 checkpoint 存在チェック
    defined_checkpoints: Set[str] = set()

    def _collect_checkpoints(steps: List[Step]) -> None:
        for st in steps:
            if st.action == "checkpoint" and st.target:
                defined_checkpoints.add(str(st.target))

    for fn_steps in scenario.functions.values():
        _collect_checkpoints(fn_steps)
    _collect_checkpoints(scenario.setup_steps)
    _collect_checkpoints(scenario.teardown_steps)
    for item in scenario.main_items:
        if isinstance(item, LoopBlock):
            _collect_checkpoints(item.steps)
        else:
            _collect_checkpoints([item])

    for rule in scenario.expectations:
        if rule.at and rule.at not in defined_checkpoints:
            raise ValueError(
                f"Expectations の 'at: {rule.at}' に対応する checkpoint が見つかりません。"
                f"定義済み: {sorted(defined_checkpoints)}"
            )


def _parse_expectations(raw_expectations: Any) -> List[ExpectationRule]:
    if raw_expectations is None:
        return []
    if not isinstance(raw_expectations, list):
        raise ValueError("Expectations セクションはリスト形式で記述してください。")
    rules: List[ExpectationRule] = []
    for raw in raw_expectations:
        if not isinstance(raw, dict):
            raise ValueError(f"Expectations の各要素は辞書形式で記述してください: {raw}")
        spec = dict(raw)
        at_val = spec.pop("at", "")
        if at_val is None:
            at_val = ""
        if not isinstance(at_val, str):
            raise ValueError(f"Expectations の 'at' は文字列で指定してください: {at_val}")
        when_val = spec.pop("when", None)
        if when_val is not None and not isinstance(when_val, dict):
            raise ValueError(f"Expectations の 'when' は辞書形式で指定してください: {when_val}")

        if "expect" in spec or "assert" in spec:
            nested_key = "expect" if "expect" in spec else "assert"
            nested = spec[nested_key]
            if not isinstance(nested, dict):
                raise ValueError(f"Expectations の '{nested_key}' は辞書形式で記述してください。")
            assert_spec = dict(nested)
        else:
            assert_spec = spec

        rules.append(
            ExpectationRule(
                at=at_val.strip(),
                when=when_val,
                assert_spec=assert_spec,
            )
        )
    return rules


def load_scenario_from_text(yml_text: str) -> Scenario:
    """YAML文字列を読み込み、正規化・静的検証済みの Scenario を返す。"""
    yml_obj = yaml.safe_load(yml_text)
    if not isinstance(yml_obj, dict) or "Main" not in yml_obj:
        raise ValueError("YAML のルートに 'Main' セクションが必要です。")

    raw_funcs = yml_obj.get("Functions", []) or []
    raw_patterns = yml_obj.get("Patterns", []) or []

    func_names = {f["name"] for f in raw_funcs}
    pattern_names = {p["name"] for p in raw_patterns}

    functions: Dict[str, List[Step]] = {}
    for f in raw_funcs:
        name = f["name"]
        if name in functions:
            raise ValueError(f"Function '{name}' が重複定義されています。")
        functions[name] = _parse_step_list(
            f.get("main", []), func_names, pattern_names, allow_loop=False
        )  # type: ignore[arg-type]

    patterns: Dict[str, str] = {}
    for p in raw_patterns:
        name = p["name"]
        if name in patterns:
            raise ValueError(f"Pattern '{name}' が重複定義されています。")
        patterns[name] = str(p["pattern"])

    setup_steps = _parse_step_list(
        yml_obj.get("Setup", []), func_names, pattern_names, allow_loop=False
    )
    teardown_steps = _parse_step_list(
        yml_obj.get("Teardown", []), func_names, pattern_names, allow_loop=False
    )
    main_items = _parse_step_list(
        yml_obj["Main"], func_names, pattern_names, allow_loop=True
    )
    expectations = _parse_expectations(yml_obj.get("Expectations", []))

    scenario = Scenario(
        url=str(yml_obj.get("URL", DEFAULT_URL)),
        functions=functions,
        patterns=patterns,
        setup_steps=setup_steps,  # type: ignore[arg-type]
        main_items=main_items,
        teardown_steps=teardown_steps,  # type: ignore[arg-type]
        expectations=expectations,
    )
    _validate_scenario(scenario)
    return scenario


def load_scenario(path: str) -> Scenario:
    """YAMLファイルを UTF-8 で読み込み、Scenario を返す。"""
    with open(path, encoding="utf-8") as f:
        return load_scenario_from_text(f.read())
