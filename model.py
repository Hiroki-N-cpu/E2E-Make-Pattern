from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Union


@dataclass
class Step:
    """正規化された単一の操作ステップ。"""

    action: str
    target: Any = ""
    value: Any = ""
    second: int = 0
    func: str = ""
    pattern: str = ""
    label: str = ""
    when: Optional[Dict[str, Any]] = None
    assert_spec: Dict[str, Any] = field(default_factory=dict)
    save_spec: Dict[str, Any] = field(default_factory=dict)

    def to_exec_dict(self) -> Dict[str, Any]:
        """Executor.exec_operation が受け取れる辞書形式に変換する。"""
        return {
            "action": self.action,
            "objects": self.target,
            "values": self.value,
            "second": self.second,
            "call_function_name": self.func,
            "call_pattern_name": self.pattern,
            "label": self.label,
            "assert_spec": self.assert_spec,
            "save_spec": self.save_spec,
        }


@dataclass
class LoopBlock:
    """繰り返し展開対象の操作ブロック。"""

    steps: List[Step] = field(default_factory=list)
    label: str = ""


@dataclass
class ExpectationRule:
    """トップレベル Expectations セクションに定義される期待結果ルール。"""

    at: str = ""
    when: Optional[Dict[str, Any]] = None
    assert_spec: Dict[str, Any] = field(default_factory=dict)


@dataclass
class Scenario:
    """YAML から読み込まれ、静的検証を通過したシナリオ全体。"""

    url: str = "https://my.redmine.jp/demo/"
    functions: Dict[str, List[Step]] = field(default_factory=dict)
    patterns: Dict[str, str] = field(default_factory=dict)
    setup_steps: List[Step] = field(default_factory=list)
    main_items: List[Union[Step, LoopBlock]] = field(default_factory=list)
    teardown_steps: List[Step] = field(default_factory=list)
    expectations: List[ExpectationRule] = field(default_factory=list)


@dataclass
class TestCase:
    """展開済みの1テストケース（確定手順と期待結果を含む）。"""

    id: str
    index: int
    loop_label: str
    params: Dict[str, str]
    steps: List[Step]
    expectations: List[Dict[str, Any]] = field(default_factory=list)
    pattern_bindings: List[Dict[str, Any]] = field(default_factory=list)
    called_functions: List[str] = field(default_factory=list)


@dataclass
class ExpandedPlan:
    """シナリオ全体を展開した実行計画。"""

    url: str
    setup_steps: List[Step] = field(default_factory=list)
    cases: List[TestCase] = field(default_factory=list)
    teardown_steps: List[Step] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    factor_metadata: List[Dict[str, Any]] = field(default_factory=list)
