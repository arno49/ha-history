from __future__ import annotations

import argparse
import gzip
import json
from datetime import datetime
from pathlib import Path
from typing import Any

from .suggestions import generate_suggestions
from .time_ranges import ExportWindow


def _read_json(path: Path) -> Any:
    if path.suffix == ".gz":
        with gzip.open(path, "rt", encoding="utf-8") as handle:
            return json.load(handle)
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate automation suggestions from exported history.")
    parser.add_argument("--raw", required=True, help="Path to week-XX.raw.json or week-XX.raw.json.gz")
    parser.add_argument("--summary", required=True, help="Path to week-XX.summary.json")
    parser.add_argument("--output", required=True, help="Path to write suggestions JSON")
    args = parser.parse_args()

    raw_payload = _read_json(Path(args.raw))
    summary_payload = _read_json(Path(args.summary))
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    window = ExportWindow(
        start=datetime.fromisoformat(summary_payload["meta"]["range"]["start"]),
        end=datetime.fromisoformat(summary_payload["meta"]["range"]["end"]),
    )
    suggestions = generate_suggestions(raw_payload.get("states", []), summary_payload, window)
    output_path.write_text(json.dumps(suggestions, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"output": args.output, "suggestion_count": len(suggestions)}, ensure_ascii=False, indent=2))
    return 0
