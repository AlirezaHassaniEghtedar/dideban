"""Score pre-labelled, authorized captures without requesting any live pages."""
import argparse
import hashlib
import json
from pathlib import Path

from app.processing import assess, document


def score(corpus, capture_dir):
    rows = corpus["documents"]
    if len({row["url"] for row in rows}) < 50:
        print(json.dumps({"status": "BLOCKED", "reason": "fewer_than_50_distinct_labelled_documents",
                          "documents": len(rows)}))
        return 2
    tp = fp = fn = correct_dates = eligible_dates = 0
    for row in rows:
        try:
            hash_value = bytes.fromhex(row["sha256"]).hex()
        except ValueError:
            raise SystemExit("Invalid capture digest") from None
        if len(hash_value) != 64:
            raise SystemExit("Invalid capture digest")
        data = (capture_dir / hash_value).read_bytes()
        if hashlib.sha256(data).hexdigest() != hash_value:
            raise SystemExit("Capture does not match the recorded SHA-256")
        title, lines, _, _ = document(row["url"], row["media_type"], data)
        extracted = assess(title, lines, html=row["media_type"] == "text/html",
                           primary=row["primary"], auto_publish=True)
        relevant = extracted.category is not None
        tp += relevant and row["relevant"]
        fp += relevant and not row["relevant"]
        fn += not relevant and row["relevant"]
        if row["deadline"]:
            eligible_dates += 1
            correct_dates += bool(extracted.deadline and extracted.deadline.isoformat() == row["deadline"])
    def ratio(count, denominator):
        return count / denominator if denominator else None
    print(json.dumps({"documents": len(rows), "tp": tp, "fp": fp, "fn": fn,
                      "precision": ratio(tp, tp + fp), "recall": ratio(tp, tp + fn),
                      "f1": ratio(2 * tp, 2 * tp + fp + fn), "deadline_fields": eligible_dates,
                      "deadline_exact_match": ratio(correct_dates, eligible_dates)}))
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("corpus", type=Path)
    parser.add_argument("captures", type=Path)
    args = parser.parse_args()
    raise SystemExit(score(json.loads(args.corpus.read_text(encoding="utf-8")), args.captures))
