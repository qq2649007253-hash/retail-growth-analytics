from __future__ import annotations

import argparse
import re
import sqlite3
from pathlib import Path


QUERY_MARKER = re.compile(r"^-- QUERY: ([A-Za-z0-9_]+)\s*$", re.MULTILINE)


def split_queries(sql_text: str) -> list[tuple[str, str]]:
    matches = list(QUERY_MARKER.finditer(sql_text))
    queries: list[tuple[str, str]] = []
    for index, match in enumerate(matches):
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(sql_text)
        query = sql_text[start:end].strip()
        if query:
            queries.append((match.group(1), query))
    return queries


def markdown_table(headers: list[str], rows: list[tuple]) -> str:
    output = [
        "| " + " | ".join(headers) + " |",
        "| " + " | ".join(["---"] * len(headers)) + " |",
    ]
    for row in rows:
        output.append("| " + " | ".join("" if value is None else str(value) for value in row) + " |")
    return "\n".join(output)


def main() -> None:
    project_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="Execute the named SQLite portfolio queries.")
    parser.add_argument("--database", type=Path, default=project_root / "data" / "retail_analysis.db")
    parser.add_argument("--sql", type=Path, default=project_root / "sql" / "business_analysis.sql")
    parser.add_argument(
        "--output",
        type=Path,
        default=project_root / "data" / "processed" / "sql_results.md",
    )
    parser.add_argument("--preview-rows", type=int, default=12)
    args = parser.parse_args()

    sql_text = args.sql.read_text(encoding="utf-8")
    sections = ["# SQL查询结果预览", "", "以下结果由 `business_analysis.sql` 直接运行生成。", ""]

    with sqlite3.connect(args.database) as connection:
        for name, query in split_queries(sql_text):
            cursor = connection.execute(query)
            headers = [column[0] for column in cursor.description]
            rows = cursor.fetchmany(args.preview_rows)
            sections.extend([f"## {name}", "", markdown_table(headers, rows), ""])

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(sections), encoding="utf-8")
    print(f"Wrote SQL previews to {args.output}")


if __name__ == "__main__":
    main()
