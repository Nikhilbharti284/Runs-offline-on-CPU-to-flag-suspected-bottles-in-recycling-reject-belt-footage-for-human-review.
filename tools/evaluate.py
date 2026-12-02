"""Score flagged review windows against sorted independent bottle timestamps."""
import argparse
import csv
import json
import math
from pathlib import Path
import sqlite3


def evaluate(run, truth):
    duration = json.loads((run / "run.json").read_text())["sampled_seconds"]
    db = sqlite3.connect(f"{(run / 'audit.sqlite').resolve().as_uri()}?mode=ro", uri=True)
    alerts = iter(db.execute("select start,end from events order by start"))
    current = next(alerts, None)
    total, found, true_alerts = 0, 0, 0
    last_time, last_hit = -1, None
    with truth.open(newline="") as file:
        rows = csv.DictReader(file)
        if rows.fieldnames != ["seconds"]:
            raise ValueError("Expected a single seconds column")
        for row in rows:
            t = float(row["seconds"])
            if not math.isfinite(t) or not 0 <= t < duration or t < last_time:
                raise ValueError("Timestamps must be sorted and inside the sampled run")
            last_time = t
            total += 1
            while current and current[1] <= t:
                current = next(alerts, None)
            if current and current[0] <= t:
                found += 1
                if current != last_hit:
                    true_alerts += 1
                    last_hit = current
    count, seconds = db.execute("select count(*),coalesce(sum(end-start),0) from events").fetchone()
    db.close()
    return dict(annotated_bottles=total, bottles_in_flagged_windows=found,
                window_coverage=found / total if total else None,
                false_windows_per_hour=(count-true_alerts)*3600/duration,
                review_fraction=seconds/duration, flagged_windows=count)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("truth_csv", type=Path)
    args = parser.parse_args()
    print(json.dumps(evaluate(args.run, args.truth_csv), indent=2))
