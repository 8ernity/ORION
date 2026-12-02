"""ORION Unified Command-Line Interface (Deliverable Phase 7 / CLI)."""

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

import httpx
from orion_orchestrator.scanner import DeterministicScanner


def get_api_url() -> str:
    return os.getenv("ORION_API_URL", "http://localhost:8000")


def print_json(data: Any) -> None:
    print(json.dumps(data, indent=2, sort_keys=True))


def cmd_status(args: argparse.Namespace) -> int:
    """Checks cluster health status."""
    try:
        res = httpx.get(f"{get_api_url()}/health/live", timeout=5.0)
        data = res.json()
        if args.json:
            print_json(data)
        else:
            print(f"Status:  {data.get('status', 'unknown')}")
            print(f"Version: {data.get('version', 'unknown')}")
            print(f"Service: {data.get('service', 'unknown')}")
        return 0 if res.is_success else 1
    except Exception as e:
        if args.json:
            print_json({"status": "error", "message": str(e)})
        else:
            print(f"Error connecting to ORION API ({get_api_url()}): {e}")
        return 1


def cmd_tasks_list(args: argparse.Namespace) -> int:
    """Lists engineering tasks with optional status/repo filters."""
    params: dict[str, Any] = {"limit": args.limit}
    if args.repo:
        params["repo_id"] = args.repo
    if args.status:
        params["status"] = args.status

    try:
        res = httpx.get(f"{get_api_url()}/api/v1/tasks", params=params, timeout=10.0)
        if not res.is_success:
            print(f"Failed to fetch tasks: {res.text}")
            return 1
        data = res.json()
        if args.json:
            print_json(data)
        else:
            print(f"{'TASK ID':<38} {'TYPE':<20} {'STATUS':<15} {'OBJECTIVE'}")
            print("-" * 95)
            for t in data:
                print(f"{t['task_id']:<38} {t['workflow_type']:<20} {t['status']:<15} {t['objective'][:35]}")
        return 0
    except Exception as e:
        print(f"Error: {e}")
        return 1


def cmd_tasks_cancel(args: argparse.Namespace) -> int:
    """Cancels a queued or active task."""
    try:
        res = httpx.post(f"{get_api_url()}/api/v1/tasks/{args.task_id}/cancel", timeout=10.0)
        data = res.json()
        if args.json:
            print_json(data)
        else:
            print(f"Task {args.task_id} status: {data.get('status')}")
        return 0 if res.is_success else 1
    except Exception as e:
        print(f"Error cancelling task: {e}")
        return 1


def cmd_approvals_list(args: argparse.Namespace) -> int:
    """Lists pending exact-action approval requests."""
    try:
        res = httpx.get(f"{get_api_url()}/api/v1/approvals", timeout=10.0)
        data = res.json()
        if args.json:
            print_json(data)
        else:
            print(f"{'APPROVAL ID':<38} {'RISK':<6} {'STATUS':<10} {'TOOL':<18} {'REASON'}")
            print("-" * 95)
            for a in data:
                print(
                    f"{a['id']:<38} {a['risk_class']:<6} {a['status']:<10} {a['proposed_tool']:<18} {a['reason'][:30]}"
                )
        return 0
    except Exception as e:
        print(f"Error listing approvals: {e}")
        return 1


def cmd_approvals_decide(args: argparse.Namespace) -> int:
    """Submits approve or reject decision for an approval gate."""
    payload = {"decision": args.decision, "reason": args.reason or "CLI user decision"}
    try:
        res = httpx.post(
            f"{get_api_url()}/api/v1/approvals/{args.approval_id}/decision", json=payload, timeout=10.0
        )
        data = res.json()
        if args.json:
            print_json(data)
        else:
            print(f"Approval {args.approval_id} decision: {data.get('status')}")
        return 0 if res.is_success else 1
    except Exception as e:
        print(f"Error submitting approval decision: {e}")
        return 1


def cmd_repos_list(args: argparse.Namespace) -> int:
    """Lists tracked repositories."""
    try:
        res = httpx.get(f"{get_api_url()}/api/v1/repos", timeout=10.0)
        if not res.is_success:
            print(f"Error fetching repositories ({res.status_code}): {res.text}")
            return 1
        data = res.json()
        if args.json:
            print_json(data)
        else:
            print(f"{'REPO ID':<38} {'NAME':<30} {'ENABLED':<10} {'DEFAULT BRANCH'}")
            print("-" * 95)
            for r in data:
                name = r.get("full_name") or r.get("name") or "unknown"
                branch = r.get("default_branch") or "main"
                enabled_str = "ENABLED" if r.get("enabled") else "DISABLED"
                print(f"{r['id']:<38} {name:<30} {enabled_str:<10} {branch}")
        return 0
    except Exception as e:
        print(f"Error listing repositories: {e}")
        return 1


def cmd_backups_create(args: argparse.Namespace) -> int:
    """Creates a local integrity-signed configuration backup or dry-run validation."""
    import asyncio

    from orion_api.backup import BackupManager
    from orion_api.db.session import get_session_maker

    async def _run() -> dict[str, Any]:
        session_factory = get_session_maker()
        async with session_factory() as session:
            bm = BackupManager()
            snap = await bm.create_snapshot(session)
            if args.dry_run:
                val = bm.verify_and_validate(snap, dry_run=True)
                return {"dry_run": True, "validation": val}
            return dict(snap)

    try:
        result = asyncio.run(_run())
        if args.json:
            print_json(result)
        else:
            if args.dry_run:
                print(f"Backup dry-run validated: {result.get('validation', {}).get('status')}")
            else:
                sig = str(result.get("signature", ""))[:16]
                print(f"Backup created successfully: signature={sig}...")
        return 0
    except Exception as e:
        print(f"Error creating backup: {e}")
        return 1


def cmd_scan(args: argparse.Namespace) -> int:
    """Runs local deterministic secret and policy scanner."""
    target_dir = Path(args.path).resolve()
    scanner = DeterministicScanner()
    findings = scanner.scan_directory(target_dir)

    if args.json:
        print_json({"target": str(target_dir), "findings_count": len(findings), "findings": findings})
    else:
        print(f"ORION Deterministic Scan: {target_dir}")
        print(f"Findings: {len(findings)}")
        print("-" * 80)
        for f in findings:
            print(f"[{f['severity'].upper()}] {f['rule_id']} at {f['file_path']}:{f['line']}")
            print(f"  Description: {f['description']}")
            print(f"  Evidence:    {f['evidence']}")
    return 1 if any(f["severity"] == "critical" for f in findings) else 0


def cmd_background(args: argparse.Namespace) -> int:
    """Delegates to the background app (tray icon, login autostart)."""
    from orion_api import background

    return background.main(list(args.background_args))


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--json", action="store_true", help="Output results in JSON format")

    parser = argparse.ArgumentParser(
        prog="orion",
        description="ORION Unified Engineering Agent CLI",
        parents=[common],
    )

    subparsers = parser.add_subparsers(dest="command")

    # Status
    p_status = subparsers.add_parser("status", parents=[common], help="Check cluster health")
    p_status.set_defaults(func=cmd_status)

    # Repos
    p_repos = subparsers.add_parser("repos", parents=[common], help="Inspect tracked repositories")
    r_sub = p_repos.add_subparsers(dest="subcommand")
    r_list = r_sub.add_parser("list", parents=[common], help="List repositories")
    r_list.set_defaults(func=cmd_repos_list)

    # Tasks
    p_tasks = subparsers.add_parser("tasks", parents=[common], help="Inspect and manage engineering tasks")
    t_sub = p_tasks.add_subparsers(dest="subcommand")

    t_list = t_sub.add_parser("list", parents=[common], help="List tasks")
    t_list.add_argument("--repo", help="Filter by repository ID")
    t_list.add_argument("--status", help="Filter by status")
    t_list.add_argument("--limit", type=int, default=50, help="Maximum items to return")
    t_list.set_defaults(func=cmd_tasks_list)

    t_cancel = t_sub.add_parser("cancel", parents=[common], help="Cancel a task")
    t_cancel.add_argument("task_id", help="UUID of task to cancel")
    t_cancel.set_defaults(func=cmd_tasks_cancel)

    # Approvals
    p_apprv = subparsers.add_parser(
        "approvals", parents=[common], help="Inspect and decide human approval gates"
    )
    a_sub = p_apprv.add_subparsers(dest="subcommand")

    a_list = a_sub.add_parser("list", parents=[common], help="List pending approvals")
    a_list.set_defaults(func=cmd_approvals_list)

    a_decide = a_sub.add_parser("decide", parents=[common], help="Decide on an approval request")
    a_decide.add_argument("approval_id", help="UUID of approval request")
    a_decide.add_argument(
        "--decision", required=True, choices=["approved", "rejected"], help="Approve or reject"
    )
    a_decide.add_argument("--reason", help="Explanation for decision")
    a_decide.set_defaults(func=cmd_approvals_decide)

    # Scan
    p_scan = subparsers.add_parser(
        "scan", parents=[common], help="Run deterministic secret and policy scanner"
    )
    p_scan.add_argument("path", default=".", nargs="?", help="Path to directory to scan")
    p_scan.set_defaults(func=cmd_scan)

    # Background app (tray icon, runs scans while the PC is on)
    p_background = subparsers.add_parser(
        "background", help="Run ORION in the background with a tray icon (run|install|uninstall|status)"
    )
    p_background.add_argument("background_args", nargs=argparse.REMAINDER)
    p_background.set_defaults(func=cmd_background)
    # Backups
    p_backups = subparsers.add_parser("backups", parents=[common], help="Manage integrity-signed backups")
    b_sub = p_backups.add_subparsers(dest="subcommand")
    b_create = b_sub.add_parser("create", parents=[common], help="Create backup snapshot")
    b_create.add_argument("--dry-run", action="store_true", help="Validate snapshot without saving")
    b_create.set_defaults(func=cmd_backups_create)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    if hasattr(args, "func"):
        sys.exit(args.func(args))
    else:
        parser.print_help()
        sys.exit(0)


if __name__ == "__main__":
    main()
