#!/usr/bin/env python3
"""Migrate existing GCP IAP allowlisted users into Firestore config/auth.

Idempotently discovers users with `roles/iap.httpsResourceAccessor` from:
  1. Legacy IAP backend services (`connections-frontend-service`, `connections-api-service`)
  2. Project-level IAM bindings
  3. `IAP_USER_EMAIL` from gcp.env (plus optional --add emails)

Also cross-checks existing Firestore `players` documents to flag any historical
players who aren't in IAP bindings, merges with existing `config/auth.allowed_emails`,
writes to Firestore, and reads back to verify persistence.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from google.cloud import firestore

IAP_ROLE = "roles/iap.httpsResourceAccessor"
IGNORED_PLAYER_IDS = {"local-player", "nyt-archive"}


def load_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        values[key.strip()] = val.strip().strip('"').strip("'")
    return values


def run_gcloud_json(args: list[str]) -> dict | None:
    try:
        proc = subprocess.run(
            ["gcloud", *args, "--format=json"],
            check=False,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError:
        print("ERROR: gcloud CLI not found on PATH.", file=sys.stderr)
        sys.exit(1)
    if proc.returncode != 0:
        return None
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        return None


def extract_iap_user_emails(policy: dict | None) -> set[str]:
    emails: set[str] = set()
    if not policy:
        return emails
    for binding in policy.get("bindings", []):
        if binding.get("role") != IAP_ROLE:
            continue
        for member in binding.get("members", []):
            if isinstance(member, str) and member.startswith("user:"):
                email = member.removeprefix("user:").strip().lower()
                if email:
                    emails.add(email)
    return emails


def discover_iap_users(project: str) -> dict[str, set[str]]:
    sources: dict[str, set[str]] = {}
    for service in ("connections-frontend-service", "connections-api-service"):
        policy = run_gcloud_json(
            [
                "iap",
                "web",
                "get-iam-policy",
                "--project",
                project,
                "--resource-type=backend-services",
                f"--service={service}",
            ]
        )
        sources[f"iap:{service}"] = extract_iap_user_emails(policy)

    project_policy = run_gcloud_json(
        ["projects", "get-iam-policy", project]
    )
    sources["project-iam"] = extract_iap_user_emails(project_policy)
    return sources


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Migrate IAP allowlisted users to Firestore config/auth."
    )
    parser.add_argument(
        "--env-file",
        default="gcp.env",
        help="Path to gcp.env file (default: gcp.env)",
    )
    parser.add_argument(
        "--database",
        default=None,
        help="Firestore database name (default: SAT_FIREBASE_DB or connections-sat)",
    )
    parser.add_argument(
        "--add",
        action="append",
        default=[],
        help="Additional email(s) to include in the allowlist (repeatable)",
    )
    parser.add_argument(
        "--include-existing-players",
        action="store_true",
        help="Also include all email-shaped player IDs found in Firestore players collection",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Preview discovered users without writing to Firestore",
    )
    args = parser.parse_args()

    gcp_env = load_env_file(Path(args.env_file))
    local_env = load_env_file(Path(".env"))

    project = os.getenv("GCLOUD_PROJECT") or gcp_env.get("GCLOUD_PROJECT")
    if not project:
        print("ERROR: GCLOUD_PROJECT not found in environment or gcp.env.", file=sys.stderr)
        return 1

    database = (
        args.database
        or os.getenv("SAT_FIREBASE_DB")
        or gcp_env.get("SAT_FIREBASE_DB")
        or local_env.get("SAT_FIREBASE_DB")
        or "connections-sat"
    )

    print(f"Project:  {project}")
    print(f"Database: {database}")
    print("\n1. Discovering IAP allowlisted users from GCP...")
    sources = discover_iap_users(project)
    discovered: set[str] = set()
    for source_name, emails in sources.items():
        print(f"   - {source_name}: {sorted(emails) if emails else '(none)'}")
        discovered |= emails

    env_email = (os.getenv("IAP_USER_EMAIL") or gcp_env.get("IAP_USER_EMAIL") or "").strip().lower()
    if env_email:
        print(f"   - gcp.env IAP_USER_EMAIL: [{env_email}]")
        discovered.add(env_email)

    extra_emails = {e.strip().lower() for e in args.add if e.strip()}
    if extra_emails:
        print(f"   - --add flags: {sorted(extra_emails)}")
        discovered |= extra_emails

    print("\n2. Reading existing Firestore state...")
    db = firestore.Client(project=project, database=database)
    auth_doc_ref = db.collection("config").document("auth")
    existing_doc = auth_doc_ref.get()
    existing_allowed: set[str] = set()
    if existing_doc.exists:
        raw = (existing_doc.to_dict() or {}).get("allowed_emails", [])
        if isinstance(raw, list):
            existing_allowed = {e.strip().lower() for e in raw if isinstance(e, str) and e.strip()}
    print(f"   - Existing config/auth.allowed_emails: {sorted(existing_allowed) if existing_allowed else '(none)'}")

    existing_player_emails: set[str] = set()
    for player_doc in db.collection("players").stream():
        pid = player_doc.id.strip().lower()
        if pid not in IGNORED_PLAYER_IDS and "@" in pid:
            existing_player_emails.add(pid)

    merged = sorted(discovered | existing_allowed | (existing_player_emails if args.include_existing_players else set()))

    missing_players = sorted(existing_player_emails - set(merged))
    if missing_players:
        print(
            "\nWARNING: The following emails exist in the Firestore `players` collection "
            "but were NOT found in IAP bindings:"
        )
        for email in missing_players:
            print(f"   * {email}")
        print("   Re-run with --include-existing-players or --add <email> if they should keep access.")

    print(f"\n3. Target allowlist ({len(merged)} user(s)):")
    for email in merged:
        print(f"   - {email}")

    if not merged:
        print("\nERROR: No users discovered! Refusing to write an empty allowlist.", file=sys.stderr)
        return 1

    if args.dry_run:
        print("\n[DRY RUN] No changes written to Firestore.")
        return 0

    print("\n4. Writing config/auth to Firestore (merge=True)...")
    auth_doc_ref.set({"allowed_emails": merged}, merge=True)

    print("5. Validating persisted document by reading it back...")
    verify_doc = auth_doc_ref.get()
    if not verify_doc.exists:
        print("ERROR: Verification failed — config/auth does not exist after write!", file=sys.stderr)
        return 1
    persisted = sorted(
        {
            e.strip().lower()
            for e in (verify_doc.to_dict() or {}).get("allowed_emails", [])
            if isinstance(e, str) and e.strip()
        }
    )
    if persisted != merged:
        print(
            f"ERROR: Verification mismatch! Expected {merged}, got {persisted}",
            file=sys.stderr,
        )
        return 1

    print(f"\nSUCCESS: Verified {len(persisted)} allowlisted user(s) in {project}/{database}/config/auth.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
