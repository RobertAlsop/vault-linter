#!/usr/bin/env python3
"""git_hygiene.py — Git convention compliance detection for any repository.

Checks:
  1. Branch naming   — local branches match configured patterns
  2. Stale branches  — unmerged branches older than a configured threshold
  3. Direct commits  — non-merge commits on the default branch (warnings)
  4. Tag naming      — all tags match configured naming patterns
  5. Commit messages — recent commits meet configured quality criteria
  6. Uncommitted     — dirty working tree (warning, suppressible)

Each check runs independently. If one check errors, it is reported as a
warning and the remaining checks continue. Exit code 2 only when no
checks complete successfully.

Exit codes: 0 = clean, 1 = findings, 2 = error

Usage:
  python3 git_hygiene.py --vault-root /path/to/repo [--config my.conf] [--quiet]
"""

import argparse
import os
import re
import subprocess
import sys
from datetime import datetime, timezone, timedelta

try:
    import yaml
except ImportError:
    print("ERROR: PyYAML not installed. Run: pip install pyyaml", file=sys.stderr)
    sys.exit(2)

TOOL_NAME = "Git Hygiene"
REPORT_FILENAME = "Git_Hygiene_report.md"

DEFAULT_BRANCH_PATTERNS = [
    r"^main$",
    r"^master$",
    r"^feature/[a-z0-9-]+$",
    r"^fix/[a-z0-9-]+$",
    r"^chore/[a-z0-9-]+$",
]

DEFAULT_TAG_PATTERNS = [
    r"^v\d+\.\d+\.\d+$",
]

DEFAULT_COMMIT_FORMAT_PATTERNS: list = []   # Empty = skip format check, use length only

DEFAULT_COMMIT_REJECT_PATTERNS = [
    r"^(wip|stuff|updates|fixes|test|tmp|asdf)$",
]


# ---------------------------------------------------------------------------
# Inlined utilities (no external lib dependency)
# ---------------------------------------------------------------------------

def _load_config(config_path: str, defaults_path: str) -> dict:
    """Load defaults.conf then override with vault config."""
    config: dict = {}
    for path in [defaults_path, config_path]:
        if path and os.path.exists(path):
            with open(path) as f:
                data = yaml.safe_load(f) or {}
            config.update(data)
    return config


def _arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Detect git convention violations.")
    parser.add_argument("--vault-root", required=True, help="Repository root directory")
    parser.add_argument("--config", default="", help="Path to vault-specific config file")
    parser.add_argument("--output-dir", default="", help="Report output directory")
    parser.add_argument("--quiet", action="store_true", help="Suppress stdout")
    return parser


def _resolve_paths(args) -> tuple:
    """Returns (vault_root, config dict, output_dir)."""
    vault_root = os.path.abspath(args.vault_root)
    if not os.path.isdir(vault_root):
        print(f"ERROR: vault root does not exist: {vault_root}", file=sys.stderr)
        sys.exit(2)
    tool_dir = os.path.dirname(os.path.abspath(__file__))
    defaults_path = os.path.join(tool_dir, "config", "defaults.conf")
    config = _load_config(args.config, defaults_path)
    config["vault_root"] = vault_root
    output_dir = args.output_dir or config.get("output_dir", "reports")
    if not os.path.isabs(output_dir):
        output_dir = os.path.join(tool_dir, output_dir)
    os.makedirs(output_dir, exist_ok=True)
    return vault_root, config, output_dir


def _write_report(output_dir: str, vault_root: str, result: str,
                  checked: int, passed: int,
                  findings: list, warnings: list) -> str:
    """Write standardised Markdown report. Returns report path."""
    os.makedirs(output_dir, exist_ok=True)
    report_path = os.path.join(output_dir, REPORT_FILENAME)
    failed = checked - passed
    with open(report_path, "w") as f:
        f.write(f"# {TOOL_NAME} Report\n\n")
        f.write(f"**Vault:** {vault_root}\n")
        f.write(f"**Date:** {datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S')}\n")
        f.write(f"**Result:** {result}\n\n")
        f.write("## Summary\n\n")
        f.write("| Checked | Passed | Failed | Warnings |\n")
        f.write("|---------|--------|--------|----------|\n")
        f.write(f"| {checked} | {passed} | {failed} | {len(warnings)} |\n\n")
        if findings:
            f.write("## Findings\n\n")
            for item in findings:
                f.write(f"- {item}\n")
            f.write("\n")
        if warnings:
            f.write("## Warnings (uncertain)\n\n")
            for item in warnings:
                f.write(f"- {item}\n")
            f.write("\n")
    return report_path


# ---------------------------------------------------------------------------
# Git subprocess wrapper
# ---------------------------------------------------------------------------

def run_git(args: list, cwd: str) -> tuple:
    """Run a git command. Returns (stdout, stderr, returncode)."""
    try:
        result = subprocess.run(
            ["git"] + args, cwd=cwd, capture_output=True, text=True, timeout=30,
        )
        return result.stdout.strip(), result.stderr.strip(), result.returncode
    except FileNotFoundError:
        return "", "git not found in PATH", 1
    except subprocess.TimeoutExpired:
        return "", "git command timed out", 1
    except Exception as e:
        return "", str(e), 1


def parse_branches(output: str, master_branch: str) -> list:
    """Parse `git branch --list` output. Skips master and detached HEAD."""
    branches = []
    for line in output.splitlines():
        if "(HEAD detached" in line:
            continue
        branch = line.strip().lstrip("* ").strip()
        if branch and branch != master_branch:
            branches.append(branch)
    return branches


def check_git_available(vault_root: str) -> tuple:
    """Verify repo is a git repository. Returns (ok, error_message)."""
    stdout, stderr, code = run_git(["rev-parse", "--git-dir"], vault_root)
    if code != 0:
        return False, f"not a git repository (or git unavailable): {stderr}"
    return True, None


# ---------------------------------------------------------------------------
# Check 1: Branch naming
# ---------------------------------------------------------------------------

def check1_branch_naming(vault_root: str, config: dict) -> tuple:
    """Local branches (except default) must match a configured pattern."""
    patterns = [re.compile(p) for p in config.get("git_branch_patterns", DEFAULT_BRANCH_PATTERNS)]
    master_branch = config.get("master_branch", "main")

    stdout, stderr, code = run_git(["branch", "--list"], vault_root)
    if code != 0:
        return [], [], 0, 0, f"Check 1 (branch naming): git branch failed: {stderr}"

    branches = parse_branches(stdout, master_branch)
    findings, checked, passed = [], len(branches), 0

    for branch in branches:
        if any(p.match(branch) for p in patterns):
            passed += 1
        else:
            findings.append(f"Branch `{branch}`: does not match any configured naming pattern")

    return findings, [], checked, passed, None


# ---------------------------------------------------------------------------
# Check 2: Stale branches
# ---------------------------------------------------------------------------

def check2_stale_branches(vault_root: str, config: dict) -> tuple:
    """Unmerged branches with last commit older than threshold are stale."""
    threshold_days = int(config.get("stale_branch_threshold_days", 60))
    master_branch = config.get("master_branch", "main")
    cutoff = datetime.now(timezone.utc) - timedelta(days=threshold_days)

    stdout, stderr, code = run_git(["branch", "--list"], vault_root)
    if code != 0:
        return [], [], 0, 0, f"Check 2 (stale branches): git branch failed: {stderr}"

    branches = parse_branches(stdout, master_branch)
    merged_out, _, _ = run_git(["branch", "--merged", master_branch], vault_root)
    merged = set(parse_branches(merged_out, master_branch))

    findings, checked, passed = [], len(branches), 0

    for branch in branches:
        if branch in merged:
            passed += 1
            continue

        date_out, _, date_code = run_git(["log", "-1", "--format=%ci", branch], vault_root)
        if date_code != 0 or not date_out:
            findings.append(f"Branch `{branch}`: could not determine last commit date")
            continue

        try:
            last_commit = datetime.strptime(date_out[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
        except ValueError:
            findings.append(f"Branch `{branch}`: could not parse last commit date: {date_out!r}")
            continue

        if last_commit < cutoff:
            days_old = (datetime.now(timezone.utc) - last_commit).days
            findings.append(
                f"Branch `{branch}`: stale — last commit {days_old} days ago "
                f"(threshold: {threshold_days} days), not merged to {master_branch}"
            )
        else:
            passed += 1

    return findings, [], checked, passed, None


# ---------------------------------------------------------------------------
# Check 3: Direct commits to default branch (warnings only)
# ---------------------------------------------------------------------------

def check3_direct_master_commits(vault_root: str, config: dict) -> tuple:
    """Non-merge commits on the default branch are flagged as warnings.

    Cannot mechanically distinguish legitimate housekeeping from work that
    should have been on a branch. Reported as warnings for human evaluation.
    """
    master_branch = config.get("master_branch", "main")
    window = int(config.get("master_commit_window", 50))

    # Optional: skip commits before a given date (to silence pre-convention history).
    convention_start = config.get("master_commit_convention_start", None)
    convention_cutoff = None
    if convention_start:
        try:
            convention_cutoff = datetime.strptime(convention_start, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        except ValueError:
            pass

    stdout, stderr, code = run_git(
        ["log", f"--max-count={window}", "--first-parent", master_branch, "--format=%H|%P|%s|%ci"],
        vault_root,
    )
    if code != 0:
        return [], [], 0, 0, f"Check 3 (direct commits): git log failed: {stderr}"

    commits = [l for l in stdout.splitlines() if l.strip()]
    warnings, checked, passed = [], 0, 0

    for line in commits:
        parts = line.split("|", 3)
        if len(parts) < 3:
            continue
        commit_hash = parts[0][:8]
        parents = parts[1].split() if parts[1] else []
        subject = parts[2]
        commit_date_str = parts[3] if len(parts) > 3 else ""

        if convention_cutoff and commit_date_str:
            try:
                commit_date = datetime.strptime(commit_date_str[:19], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
                if commit_date < convention_cutoff:
                    continue
            except ValueError:
                pass

        checked += 1
        if len(parents) > 1:
            passed += 1  # merge commit — clean
        else:
            warnings.append(
                f"Commit `{commit_hash}` on {master_branch}: direct commit (not a merge)"
                f" — subject: {subject!r}"
            )

    return [], warnings, checked, passed, None


# ---------------------------------------------------------------------------
# Check 4: Tag naming consistency
# ---------------------------------------------------------------------------

def check4_tag_naming(vault_root: str, config: dict) -> tuple:
    """All repository tags must match a configured naming pattern."""
    patterns = [re.compile(p) for p in config.get("git_tag_patterns", DEFAULT_TAG_PATTERNS)]

    stdout, stderr, code = run_git(["tag", "--list"], vault_root)
    if code != 0:
        return [], [], 0, 0, f"Check 4 (tag naming): git tag failed: {stderr}"

    tags = [t for t in stdout.splitlines() if t]
    findings, checked, passed = [], len(tags), 0

    for tag in tags:
        if any(p.match(tag) for p in patterns):
            passed += 1
        else:
            findings.append(f"Tag `{tag}`: does not match any configured naming pattern")

    return findings, [], checked, passed, None


# ---------------------------------------------------------------------------
# Check 5: Commit message quality
# ---------------------------------------------------------------------------

def check5_commit_messages(vault_root: str, config: dict) -> tuple:
    """Recent non-merge commits must meet quality criteria.

    A commit passes if it matches a format pattern OR meets minimum length.
    Fails only if it matches a reject pattern, or fails both checks.
    Merge commits are exempt — their messages are generated by git.
    """
    window = int(config.get("commit_message_window", 50))
    min_length = int(config.get("commit_min_length", 10))
    format_patterns = [re.compile(p) for p in config.get("commit_format_patterns", DEFAULT_COMMIT_FORMAT_PATTERNS)]
    reject_patterns = [re.compile(p, re.IGNORECASE) for p in config.get("commit_reject_patterns", DEFAULT_COMMIT_REJECT_PATTERNS)]

    stdout, stderr, code = run_git(["log", f"--max-count={window}", "--format=%H|%P|%s"], vault_root)
    if code != 0:
        return [], [], 0, 0, f"Check 5 (commit messages): git log failed: {stderr}"

    commits = [l for l in stdout.splitlines() if l.strip()]
    findings, checked, passed = [], 0, 0

    for line in commits:
        parts = line.split("|", 2)
        if len(parts) < 3:
            continue
        commit_hash = parts[0][:8]
        parents = parts[1].split() if parts[1] else []
        subject = parts[2]

        if len(parents) > 1:
            continue  # merge commit exempt

        checked += 1

        if any(p.match(subject.strip()) for p in reject_patterns):
            findings.append(f"Commit `{commit_hash}`: message {subject!r} matches a known bad pattern")
            continue

        format_ok = bool(format_patterns) and any(p.match(subject) for p in format_patterns)
        length_ok = len(subject.strip()) >= min_length

        if format_ok or length_ok:
            passed += 1
        else:
            findings.append(
                f"Commit `{commit_hash}`: message {subject!r} is below minimum length ({min_length} chars)"
            )

    return findings, [], checked, passed, None


# ---------------------------------------------------------------------------
# Check 6: Uncommitted changes (warning only)
# ---------------------------------------------------------------------------

def check6_uncommitted_changes(vault_root: str, config: dict) -> tuple:
    """Warn if the working tree has uncommitted changes.

    A dirty working tree is normal during active work. Reported as a warning
    only. Suppressible via check_uncommitted_changes: false.
    """
    if not config.get("check_uncommitted_changes", True):
        return [], [], 0, 0, None

    stdout, stderr, code = run_git(["status", "--porcelain"], vault_root)
    if code != 0:
        return [], [], 0, 0, f"Check 6 (uncommitted changes): git status failed: {stderr}"

    if not stdout:
        return [], [], 1, 1, None

    lines = [l for l in stdout.splitlines() if l.strip()]
    staged   = sum(1 for l in lines if len(l) >= 2 and l[0] not in (" ", "?"))
    untracked = sum(1 for l in lines if l[:2] == "??")
    unstaged  = sum(1 for l in lines if len(l) >= 2 and l[1] not in (" ", "?") and l[0] == " ")

    warnings = [
        f"Working tree has uncommitted changes: "
        f"{staged} staged, {unstaged} unstaged, {untracked} untracked"
    ]
    return [], warnings, 1, 0, None


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    args = _arg_parser().parse_args()
    vault_root, config, output_dir = _resolve_paths(args)

    git_ok, git_err = check_git_available(vault_root)
    if not git_ok:
        print(f"ERROR: {git_err}", file=sys.stderr)
        sys.exit(2)

    checks = [
        ("Check 1 (branch naming)",    lambda: check1_branch_naming(vault_root, config)),
        ("Check 2 (stale branches)",   lambda: check2_stale_branches(vault_root, config)),
        ("Check 3 (direct commits)",   lambda: check3_direct_master_commits(vault_root, config)),
        ("Check 4 (tag naming)",       lambda: check4_tag_naming(vault_root, config)),
        ("Check 5 (commit messages)",  lambda: check5_commit_messages(vault_root, config)),
        ("Check 6 (uncommitted)",      lambda: check6_uncommitted_changes(vault_root, config)),
    ]

    all_findings, all_warnings = [], []
    total_checked = total_passed = completed_checks = 0

    for check_name, check_fn in checks:
        try:
            findings, warnings, checked, passed, error = check_fn()
            if error:
                all_warnings.append(f"[ERROR] {error}")
            else:
                completed_checks += 1
            all_findings.extend(findings)
            all_warnings.extend(warnings)
            total_checked += checked
            total_passed += passed
        except Exception as e:
            all_warnings.append(f"[ERROR] {check_name}: unexpected exception: {e}")

    if all_findings:
        result, exit_code = "FINDINGS", 1
    elif completed_checks == 0:
        result, exit_code = "ERROR", 2
    else:
        result, exit_code = "CLEAN", 0

    report_path = _write_report(
        output_dir, vault_root, result,
        total_checked, total_passed, all_findings, all_warnings,
    )

    if not args.quiet:
        print(
            f"{TOOL_NAME}: {result} "
            f"({total_checked} checked, {len(all_findings)} findings, "
            f"{len(all_warnings)} warnings)"
        )
        print(f"Report: {report_path}")

    sys.exit(exit_code)


if __name__ == "__main__":
    main()
