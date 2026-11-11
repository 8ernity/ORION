"""Unit tests for the ORION unified CLI command parser and operations (Phase 7)."""

import tempfile
from pathlib import Path

from orion_api.cli import build_parser, cmd_scan


def test_cli_parser_recognizes_commands() -> None:
    """Verifies that subcommands and arguments are properly parsed."""
    parser = build_parser()

    # status
    args_status = parser.parse_args(["status", "--json"])
    assert args_status.command == "status"
    assert args_status.json is True

    # repos list
    args_repos = parser.parse_args(["repos", "list"])
    assert args_repos.command == "repos"
    assert args_repos.subcommand == "list"

    # backups create
    args_backup = parser.parse_args(["backups", "create", "--dry-run", "--json"])
    assert args_backup.command == "backups"
    assert args_backup.subcommand == "create"
    assert args_backup.dry_run is True
    assert args_backup.json is True
    args_tasks = parser.parse_args(["tasks", "list", "--status", "QUEUED", "--limit", "10"])
    assert args_tasks.command == "tasks"
    assert args_tasks.subcommand == "list"
    assert args_tasks.status == "QUEUED"
    assert args_tasks.limit == 10

    # tasks cancel
    args_cancel = parser.parse_args(["tasks", "cancel", "task-uuid-1234"])
    assert args_cancel.command == "tasks"
    assert args_cancel.subcommand == "cancel"
    assert args_cancel.task_id == "task-uuid-1234"

    # approvals decide
    args_apprv = parser.parse_args(
        ["approvals", "decide", "apprv-999", "--decision", "approved", "--reason", "LGTM"]
    )
    assert args_apprv.command == "approvals"
    assert args_apprv.subcommand == "decide"
    assert args_apprv.approval_id == "apprv-999"
    assert args_apprv.decision == "approved"
    assert args_apprv.reason == "LGTM"


def test_cli_scan_command_execution(capsys: object) -> None:
    """Verifies cmd_scan execution on a directory."""
    parser = build_parser()
    with tempfile.TemporaryDirectory() as tmp_dir:
        test_file = Path(tmp_dir) / "test.py"
        test_file.write_text("print('clean code')\n", encoding="utf-8")

        args = parser.parse_args(["scan", tmp_dir, "--json"])
        exit_code = cmd_scan(args)
        assert exit_code == 0
