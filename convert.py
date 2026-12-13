import argparse
from pathlib import Path
import sys
import yml_dot_converter
import yml_md_converter
import yml_mermaid_converter
import yml_tsv_converter


_EXT_TO_FORMAT = {
    ".md": "md",
    ".tsv": "tsv",
    ".mmd": "mermaid",
    ".dot": "dot",
}

_FORMAT_TO_EXT = {
    "md": ".md",
    "tsv": ".tsv",
    "mermaid": ".mmd",
    "dot": ".dot",
}


def _normalize_format(fmt: str) -> str:
    if fmt == "mmd":
        return "mermaid"
    return fmt


def _convert_single(yml_text: str, fmt: str, title: str) -> str:
    if fmt == "md":
        return yml_md_converter.convert_to_markdown(yml_text, title=title)
    if fmt == "tsv":
        return yml_tsv_converter.convert_to_tsv(yml_text)
    if fmt == "mermaid":
        return yml_mermaid_converter.convert_to_mermaid(yml_text)
    if fmt == "dot":
        return yml_dot_converter.convert_to_dot(yml_text)
    raise ValueError(f"未対応の出力形式です: {fmt}")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Convert YAML scenario to Markdown / TSV / Mermaid / Graphviz DOT"
    )
    parser.add_argument("input", help="Path to input YAML scenario file")
    parser.add_argument(
        "-f",
        "--format",
        choices=["md", "tsv", "mermaid", "mmd", "dot", "all"],
        default=None,
        help="Output format (auto-detected from -o extension if omitted)",
    )
    parser.add_argument(
        "-o",
        "--output",
        default=None,
        help="Output file path (or output directory when -f all is specified)",
    )
    args = parser.parse_args(argv)

    input_path = Path(args.input)
    with open(input_path, encoding="utf-8") as f:
        yml_text = f.read()

    fmt = _normalize_format(args.format) if args.format else None
    if fmt is None:
        if args.output:
            ext = Path(args.output).suffix.lower()
            fmt = _EXT_TO_FORMAT.get(ext)
        if fmt is None:
            parser.error("出力形式 (-f/--format) を指定するか、-o に .md/.tsv/.mmd/.dot の拡張子を指定してください。")

    title = f"テストシナリオ: {args.input}"

    if fmt == "all":
        out_dir = Path(args.output) if args.output else input_path.parent
        out_dir.mkdir(parents=True, exist_ok=True)
        stem = input_path.stem
        for target_fmt, ext in _FORMAT_TO_EXT.items():
            content = _convert_single(yml_text, target_fmt, title)
            out_file = out_dir / f"{stem}{ext}"
            with open(out_file, "w", encoding="utf-8", newline="\n") as out:
                out.write(content)
            print(f"Saved: {out_file}")
        return 0

    content = _convert_single(yml_text, fmt, title)
    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with open(out_path, "w", encoding="utf-8", newline="\n") as out:
            out.write(content)
        print(f"Saved: {out_path}")
    else:
        print(content)
    return 0


if __name__ == "__main__":
    sys.exit(main())
