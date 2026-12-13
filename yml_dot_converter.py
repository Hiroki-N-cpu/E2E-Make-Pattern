import sys
from typing import Any, List
import loader
import regex_parser
from model import LoopBlock, Scenario, Step


def _escape_dot(text: Any) -> str:
    """DOTラベル用に文字列をエスケープする。"""
    return str(text).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n")


def _format_step_label(st: Step) -> str:
    """1操作をノード表示用のわかりやすいラベルに整形する。"""
    if st.action == "assert":
        spec = st.assert_spec or {}
        lines = ["expect"]
        if st.when:
            w = ", ".join(f"{k}={v}" for k, v in st.when.items())
            lines.append(f"when: {w}")
        for k in ("url", "text", "not_text"):
            if k in spec:
                lines.append(f"{k}: {spec[k]}")
        if "fields" in spec:
            lines.append(f"fields: {spec['fields']}")
        return "\\n".join(_escape_dot(line) for line in lines)

    if st.action == "save":
        spec = st.save_spec or {}
        src = spec.get("from", spec.get("field", spec.get("css", "")))
        return "\\n".join(_escape_dot(line) for line in ["save", f"${{{spec.get('var', '')}}} <- {src}"])

    if st.action == "checkpoint":
        return "\\n".join(_escape_dot(line) for line in ["checkpoint", str(st.target)])

    if isinstance(st.target, list):
        obj_str = " / ".join(str(x) for x in st.target)
        if len(st.target) > 1:
            obj_str = f"[{obj_str}]"
    else:
        obj_str = str(st.target)

    if isinstance(st.value, list):
        val_str = " / ".join(str(x) for x in st.value)
        if len(st.value) > 1:
            val_str = f"[{val_str}]"
    else:
        val_str = str(st.value)

    lines = [st.action]
    if obj_str:
        lines.append(obj_str)
    if val_str:
        lines.append(f"val: {val_str}")
    elif st.second > 0:
        lines.append(f"{st.second}s")
    return "\\n".join(_escape_dot(line) for line in lines)


class DotBuilder:
    def __init__(self, scenario: Scenario):
        self.scenario = scenario
        self.pattern_map = {}
        for name, expr in scenario.patterns.items():
            seqs, _ = regex_parser.parse_pattern(expr)
            self.pattern_map[name] = seqs

        self._node_seq = 0
        self._cluster_seq = 0
        self.lines = [
            "digraph BrowserOperation {",
            "    rankdir=TB;",
            '    node [shape=box, style="rounded,filled", fillcolor="#F8FAFC", color="#64748B", fontname="Sans-Serif"];',
            '    edge [color="#475569", fontname="Sans-Serif", fontsize=10];',
            "",
        ]

    def _new_node_id(self, prefix: str = "n") -> str:
        self._node_seq += 1
        return f"{prefix}_{self._node_seq}"

    def _new_cluster_id(self) -> str:
        self._cluster_seq += 1
        return f"cluster_{self._cluster_seq}"

    def _add_node(self, node_id: str, label: str, indent: str = "    ", **attrs: Any) -> None:
        attr_parts = [f'label="{label}"']
        for k, v in attrs.items():
            attr_parts.append(f'{k}="{v}"' if not str(v).startswith('"') else f"{k}={v}")
        self.lines.append(f'{indent}{node_id} [{", ".join(attr_parts)}];')

    def _add_edge(self, src: str, dst: str, indent: str = "    ", **attrs: Any) -> None:
        if attrs:
            attr_str = ", ".join(f'{k}="{v}"' for k, v in attrs.items())
            self.lines.append(f"{indent}{src} -> {dst} [{attr_str}];")
        else:
            self.lines.append(f"{indent}{src} -> {dst};")

    def _emit_items(self, items: List[Any], prev_nodes: List[str], indent: str = "    ") -> List[str]:
        """Step / LoopBlock リストをDOTノード・エッジとして出力し、末尾ノードIDリストを返す。"""
        current_prevs = list(prev_nodes)

        for item in items:
            if isinstance(item, LoopBlock):
                cluster_id = self._new_cluster_id()
                lbl = f"loop ({_escape_dot(item.label)})" if item.label else "loop (組み合わせ反復)"
                self.lines.append(f"{indent}subgraph {cluster_id} {{")
                self.lines.append(f'{indent}    label="{lbl}";')
                self.lines.append(f'{indent}    style="dashed,rounded";')
                self.lines.append(f'{indent}    color="#2563EB";')
                self.lines.append(f'{indent}    bgcolor="#EFF6FF";')

                loop_start = self._new_node_id("loop_start")
                self._add_node(loop_start, "loop 開始", indent=indent + "    ", shape="ellipse", fillcolor="#DBEAFE", color="#2563EB")
                for p in current_prevs:
                    self._add_edge(p, loop_start, indent=indent)

                loop_ends = self._emit_items(item.steps, [loop_start], indent=indent + "    ")

                loop_end = self._new_node_id("loop_end")
                self._add_node(loop_end, "loop 終了", indent=indent + "    ", shape="ellipse", fillcolor="#DBEAFE", color="#2563EB")
                for le in loop_ends:
                    self._add_edge(le, loop_end, indent=indent + "    ")
                self._add_edge(loop_end, loop_start, indent=indent + "    ", style="dashed", color="#2563EB", label="次のパターンへ")

                self.lines.append(f"{indent}}}")
                current_prevs = [loop_end]
                continue

            st: Step = item
            if st.action == "call":
                if st.func:
                    current_prevs = self._emit_function(st.func, current_prevs, indent)
                elif st.pattern:
                    current_prevs = self._emit_pattern(st.pattern, st.label, current_prevs, indent)
                continue

            node_id = self._new_node_id()
            label = _format_step_label(st)
            is_multi = (isinstance(st.target, list) and len(st.target) > 1) or (
                isinstance(st.value, list) and len(st.value) > 1
            )
            if st.action == "checkpoint":
                self._add_node(node_id, label, indent=indent, shape="note", fillcolor="#EDE9FE", color="#7C3AED")
            else:
                fill = "#FEF3C7" if is_multi else "#F8FAFC"
                self._add_node(node_id, label, indent=indent, fillcolor=fill)
            for p in current_prevs:
                self._add_edge(p, node_id, indent=indent)
            current_prevs = [node_id]

        return current_prevs

    def _emit_function(self, func_name: str, prev_nodes: List[str], indent: str) -> List[str]:
        cluster_id = self._new_cluster_id()
        self.lines.append(f"{indent}subgraph {cluster_id} {{")
        self.lines.append(f'{indent}    label="Function: {_escape_dot(func_name)}";')
        self.lines.append(f'{indent}    style="rounded";')
        self.lines.append(f'{indent}    color="#059669";')
        self.lines.append(f'{indent}    bgcolor="#ECFDF5";')
        ends = self._emit_items(self.scenario.functions.get(func_name, []), prev_nodes, indent=indent + "    ")
        self.lines.append(f"{indent}}}")
        return ends

    def _emit_pattern(self, pat_name: str, pat_label: str, prev_nodes: List[str], indent: str) -> List[str]:
        seqs = self.pattern_map.get(pat_name, [])
        branch_node = self._new_node_id("pat")
        lbl_txt = f"{pat_name} ({pat_label})" if pat_label else pat_name
        self._add_node(branch_node, f"Pattern\\n{_escape_dot(lbl_txt)}", indent=indent, shape="diamond", fillcolor="#FCE7F3", color="#DB2777")
        for p in prev_nodes:
            self._add_edge(p, branch_node, indent=indent)

        merge_node = self._new_node_id("merge")
        self._add_node(merge_node, "合流", indent=indent, shape="point", width="0.2", fillcolor="#DB2777", color="#DB2777")

        for idx, seq in enumerate(seqs, start=1):
            if not seq:
                self._add_edge(branch_node, merge_node, indent=indent, style="dashed", label=f"案{idx}: スキップ(0回)")
                continue

            step_prevs = [branch_node]
            first_edge = True
            for func_name in seq:
                if first_edge:
                    f_cluster = self._new_cluster_id()
                    self.lines.append(f"{indent}subgraph {f_cluster} {{")
                    self.lines.append(f'{indent}    label="案{idx}: {_escape_dot(func_name)}";')
                    self.lines.append(f'{indent}    style="rounded";')
                    self.lines.append(f'{indent}    color="#DB2777";')
                    self.lines.append(f'{indent}    bgcolor="#FDF2F8";')
                    step_prevs = self._emit_items(self.scenario.functions.get(func_name, []), step_prevs, indent=indent + "    ")
                    self.lines.append(f"{indent}}}")
                    first_edge = False
                else:
                    step_prevs = self._emit_function(func_name, step_prevs, indent)
            for sp in step_prevs:
                self._add_edge(sp, merge_node, indent=indent)

        return [merge_node]

    def build(self) -> str:
        start_id = self._new_node_id("start")
        self._add_node(start_id, "開始", shape="oval", fillcolor="#DCFCE7", color="#16A34A")
        all_items: List[Any] = []
        all_items.extend(self.scenario.setup_steps)
        all_items.extend(self.scenario.main_items)
        all_items.extend(self.scenario.teardown_steps)
        ends = self._emit_items(all_items, [start_id])
        end_id = self._new_node_id("end")
        self._add_node(end_id, "終了", shape="oval", fillcolor="#FEE2E2", color="#DC2626")
        for e in ends:
            self._add_edge(e, end_id)
        self.lines.append("}")
        return "\n".join(self.lines) + "\n"


def convert_to_dot(yml: str) -> str:
    """YAML文字列をGraphviz DOT形式の文字列に変換する。"""
    scenario = loader.load_scenario_from_text(yml)
    return DotBuilder(scenario).build()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python yml_dot_converter.py <input.yml> [output.dot]")
        sys.exit(1)

    input_path = sys.argv[1]
    with open(input_path, encoding="utf-8") as f:
        dot_text = convert_to_dot(f.read())

    if len(sys.argv) >= 3:
        output_path = sys.argv[2]
        with open(output_path, "w", encoding="utf-8", newline="\n") as out:
            out.write(dot_text)
        print(f"Saved: {output_path}")
    else:
        print(dot_text)
