import sys
from typing import Any, List, Tuple
import loader
import regex_parser
from model import LoopBlock, Scenario, Step


def _escape_mermaid(text: Any) -> str:
    """Mermaidラベル用に特殊文字をエスケープする。"""
    return str(text).replace('"', "'").replace("\n", " ")


def _format_step_label(st: Step) -> str:
    """1操作をフローチャート用の短いラベルに整形する。"""
    if st.action == "assert":
        spec = st.assert_spec or {}
        parts = ["<b>expect</b>"]
        if st.when:
            w = ", ".join(f"{k}={v}" for k, v in st.when.items())
            parts.append(f"when: {_escape_mermaid(w)}")
        for k in ("url", "text", "not_text"):
            if k in spec:
                parts.append(f"{k}: {_escape_mermaid(spec[k])}")
        if "fields" in spec:
            parts.append(f"fields: {_escape_mermaid(spec['fields'])}")
        return "<br/>".join(parts)

    if st.action == "save":
        spec = st.save_spec or {}
        src = spec.get("from", spec.get("field", spec.get("css", "")))
        return f"<b>save</b><br/>${{{_escape_mermaid(spec.get('var', ''))}}} &lt;- {_escape_mermaid(src)}"

    if st.action == "checkpoint":
        return f"<b>checkpoint</b><br/>{_escape_mermaid(st.target)}"

    obj_str = " / ".join(str(x) for x in st.target) if isinstance(st.target, list) else str(st.target)
    val_str = " / ".join(str(x) for x in st.value) if isinstance(st.value, list) else str(st.value)

    parts = [f"<b>{st.action}</b>"]
    if obj_str:
        parts.append(_escape_mermaid(obj_str))
    if val_str:
        parts.append(f"値: {_escape_mermaid(val_str)}")
    elif st.second > 0:
        parts.append(f"{st.second}秒待機")
    return "<br/>".join(parts)


class MermaidFlowBuilder:
    def __init__(self, scenario: Scenario, expand_functions: bool = False):
        self.scenario = scenario
        self.expand_functions = expand_functions
        self.pattern_map = {}
        for name, expr in scenario.patterns.items():
            seqs, _ = regex_parser.parse_pattern(expr)
            self.pattern_map[name] = seqs

        self._seq = 0
        self.lines = ["flowchart TD"]

    def _new_id(self, prefix: str = "N") -> str:
        self._seq += 1
        return f"{prefix}{self._seq}"

    def _emit_items(
        self,
        items: List[Any],
        prev_edges: List[Tuple[str, str]],
        indent: str = "    ",
    ) -> List[Tuple[str, str]]:
        """Step / LoopBlock リストをMermaidノードとして出力し、末尾 (node_id, edge_label) のリストを返す。"""
        current_prevs = list(prev_edges)

        for item in items:
            if isinstance(item, LoopBlock):
                sub_id = self._new_id("LOOP")
                lbl = f" ({_escape_mermaid(item.label)})" if item.label else ""
                self.lines.append(f'{indent}subgraph {sub_id}["loop{lbl}: 全パターン繰り返し"]')
                loop_start = self._new_id("LS")
                self.lines.append(f'{indent}    {loop_start}(["loop 開始"])')
                self._connect_all(current_prevs, loop_start, indent)

                loop_ends = self._emit_items(item.steps, [(loop_start, "")], indent=indent + "    ")

                loop_end = self._new_id("LE")
                self.lines.append(f'{indent}    {loop_end}(["loop 末尾"])')
                self._connect_all(loop_ends, loop_end, indent + "    ")
                self.lines.append(f'{indent}    {loop_end} -.->|"次の組み合わせ"| {loop_start}')
                self.lines.append(f"{indent}end")
                current_prevs = [(loop_end, "全パターン終了")]
                continue

            st: Step = item
            if st.action == "call":
                if st.func:
                    if self.expand_functions:
                        current_prevs = self._emit_items(
                            self.scenario.functions.get(st.func, []), current_prevs, indent
                        )
                    else:
                        nid = self._new_id("FN")
                        self.lines.append(f'{indent}{nid}[["関数: {_escape_mermaid(st.func)}"]]')
                        self._connect_all(current_prevs, nid, indent)
                        current_prevs = [(nid, "")]
                    continue

                if st.pattern:
                    current_prevs = self._emit_pattern(st.pattern, st.label, current_prevs, indent)
                    continue

            nid = self._new_id()
            label = _format_step_label(st)
            is_multi = (isinstance(st.target, list) and len(st.target) > 1) or (
                isinstance(st.value, list) and len(st.value) > 1
            )
            if st.action == "checkpoint":
                self.lines.append(f'{indent}{nid}(["{label}"]):::checkpoint')
            elif is_multi:
                self.lines.append(f'{indent}{nid}["{label}"]:::multi')
            else:
                self.lines.append(f'{indent}{nid}["{label}"]')
            self._connect_all(current_prevs, nid, indent)
            current_prevs = [(nid, "")]

        return current_prevs

    def _connect_all(self, prev_edges: List[Tuple[str, str]], dst_id: str, indent: str) -> None:
        for src_id, edge_label in prev_edges:
            if edge_label:
                self.lines.append(f'{indent}{src_id} -->|"{_escape_mermaid(edge_label)}"| {dst_id}')
            else:
                self.lines.append(f"{indent}{src_id} --> {dst_id}")

    def _emit_pattern(
        self,
        pat_name: str,
        pat_label: str,
        prev_edges: List[Tuple[str, str]],
        indent: str,
    ) -> List[Tuple[str, str]]:
        seqs = self.pattern_map.get(pat_name, [])
        branch_id = self._new_id("PAT")
        lbl_txt = f"{pat_name} ({pat_label})" if pat_label else pat_name
        self.lines.append(f'{indent}{branch_id}{{"パターン分岐<br/>{_escape_mermaid(lbl_txt)}"}}')
        self._connect_all(prev_edges, branch_id, indent)

        merge_id = self._new_id("MRG")
        self.lines.append(f'{indent}{merge_id}((" "))')

        for seq in seqs:
            if not seq:
                self.lines.append(f'{indent}{branch_id} -.->|"スキップ (0回)"| {merge_id}')
                continue

            step_prevs = [(branch_id, " -> ".join(seq))]
            for func_name in seq:
                ops = self.scenario.functions.get(func_name, [])
                if ops:
                    step_prevs = self._emit_items(ops, step_prevs, indent)
                else:
                    nid = self._new_id("FN")
                    self.lines.append(f'{indent}{nid}[["{_escape_mermaid(func_name)}"]]')
                    self._connect_all(step_prevs, nid, indent)
                    step_prevs = [(nid, "")]
            self._connect_all(step_prevs, merge_id, indent)

        return [(merge_id, "")]

    def build(self) -> str:
        start_id = self._new_id("START")
        self.lines.append(f'    {start_id}(["開始"])')
        all_items: List[Any] = []
        all_items.extend(self.scenario.setup_steps)
        all_items.extend(self.scenario.main_items)
        all_items.extend(self.scenario.teardown_steps)
        ends = self._emit_items(all_items, [(start_id, "")])
        end_id = self._new_id("END")
        self.lines.append(f'    {end_id}(["終了"])')
        self._connect_all(ends, end_id, "    ")
        self.lines.append("    classDef multi fill:#FEF3C7,stroke:#D97706;")
        self.lines.append("    classDef checkpoint fill:#EDE9FE,stroke:#7C3AED;")
        return "\n".join(self.lines) + "\n"


def convert_to_mermaid(yml: str, expand_functions: bool = False) -> str:
    """YAML文字列をMermaidフローチャート文字列に変換する。"""
    scenario = loader.load_scenario_from_text(yml)
    return MermaidFlowBuilder(scenario, expand_functions=expand_functions).build()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python yml_mermaid_converter.py <input.yml> [output.mmd]")
        sys.exit(1)

    input_path = sys.argv[1]
    with open(input_path, encoding="utf-8") as f:
        mmd_text = convert_to_mermaid(f.read())

    if len(sys.argv) >= 3:
        output_path = sys.argv[2]
        with open(output_path, "w", encoding="utf-8", newline="\n") as out:
            out.write(mmd_text)
        print(f"Saved: {output_path}")
    else:
        print(mmd_text)
