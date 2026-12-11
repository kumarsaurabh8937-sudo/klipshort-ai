"""Inspect/apply the repository retention manifest without printing credentials."""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config import load_environment
load_environment()
from services.r2_service import BUCKET, get_client


def configure(apply: bool = False):
    from botocore.exceptions import ClientError
    client = get_client()
    desired = json.loads((Path(__file__).resolve().parents[2] / "infrastructure/r2-lifecycle-rules.json").read_text())["Rules"]
    try:
        current = client.get_bucket_lifecycle_configuration(Bucket=BUCKET).get("Rules", [])
    except ClientError as exc:
        if exc.response.get("Error", {}).get("Code") != "NoSuchLifecycleConfiguration":
            raise
        current = []
    managed = {r["ID"] for r in desired} | {"DeleteInputsAfter2Days"}
    rules = [r for r in current if r["ID"] not in managed] + desired
    if apply:
        client.put_bucket_lifecycle_configuration(Bucket=BUCKET, LifecycleConfiguration={"Rules": rules})
        actual = client.get_bucket_lifecycle_configuration(Bucket=BUCKET)["Rules"]
        assert all(any(r["ID"] == d["ID"] and r.get("Expiration") == d.get("Expiration")
                       for r in actual) for d in desired)
    print(json.dumps({"applied": apply, "managed_rule_ids": [r["ID"] for r in desired],
                      "preserved_rule_count": len(rules) - len(desired)}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="Apply and verify seven-day video retention")
    configure(parser.parse_args().apply)
