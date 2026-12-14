"""Export a synthetic incident diagnostic trace from a retained SQLite run."""

import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from core.logging_config import sanitize_dict


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--incident", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with closing(sqlite3.connect(args.db.resolve().as_uri() + "?mode=ro", uri=True)) as database:
        database.row_factory = sqlite3.Row
        incident = database.execute(
            "SELECT id, category, priority, status, root_cause, proposed_action, escalation_reason "
            "FROM incidents WHERE id = ?", (args.incident,),
        ).fetchone()
        if not incident:
            parser.error("Incident does not exist in the selected database.")
        run = database.execute(
            "SELECT workflow_id, node_trace_json FROM workflow_metadata "
            "WHERE incident_id = ? ORDER BY id DESC LIMIT 1", (args.incident,),
        ).fetchone()
        tools = []
        for row in database.execute(
            "SELECT tool_name, sanitized_args_json, output_json, status, duration_ms FROM tool_execution_logs "
            "WHERE incident_id = ? ORDER BY id", (args.incident,),
        ):
            tool = dict(row)
            tool["arguments"] = json.loads(tool.pop("sanitized_args_json"))
            tool["result"] = json.loads(tool.pop("output_json"))
            tools.append(tool)
    report = {"incident": dict(incident), "workflow_id": run["workflow_id"] if run else None,
              "trace": json.loads(run["node_trace_json"]) if run else [], "tools": tools}
    args.output.write_text(json.dumps(sanitize_dict(report), indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
