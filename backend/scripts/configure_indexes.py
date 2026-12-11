"""Add missing declared indexes; preserve all existing indexes and access rules."""
import argparse
import json
import os
from pathlib import Path
import sys
import httpx
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config import load_environment
load_environment()
from utils.firebase_auth import _init_firebase


def configure(apply=False):
    token = _init_firebase().credential.get_access_token().access_token
    project = os.environ["FIREBASE_ADMIN_PROJECT_ID"]
    definitions = json.loads((Path(__file__).resolve().parents[2] / "infrastructure/firebase-rules/firestore.indexes.json").read_text())
    result = []
    with httpx.Client(headers={"Authorization": "Bearer " + token}, timeout=30) as client:
        for desired in definitions["indexes"]:
            base = f"https://firestore.googleapis.com/v1/projects/{project}/databases/(default)/collectionGroups/{desired['collectionGroup']}/indexes"
            response = client.get(base)
            if response.status_code != 200:
                raise RuntimeError(f"Index inspection failed (HTTP {response.status_code})")
            matching = next((i for i in response.json().get("indexes", [])
                if i.get("queryScope") == desired["queryScope"] and
                [f for f in i["fields"] if f["fieldPath"] != "__name__"] == desired["fields"]), None)
            if matching:
                result.append({"collection": desired["collectionGroup"], "state": matching["state"]})
            elif apply:
                created = client.post(base, json={k: desired[k] for k in ("queryScope", "fields")})
                if created.status_code not in (200, 201):
                    raise RuntimeError(f"Index creation failed (HTTP {created.status_code})")
                result.append({"collection": desired["collectionGroup"], "state": "CREATING"})
            else:
                result.append({"collection": desired["collectionGroup"], "state": "MISSING"})
    print(json.dumps({"applied": apply, "indexes": result}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    configure(parser.parse_args().apply)
