# vault-linter

A config-driven integrity checker for markdown vaults — Obsidian, Logseq, documentation repos, or any knowledge base that uses YAML frontmatter and wiki-links.

Runs 7 structural checks plus optional git hygiene checks. Produces a per-check markdown report and an aggregate health report. Designed to run in CI or on a schedule.

---

## What it checks

| Check | What it finds |
|-------|--------------|
| **Structure** | Required folders and files missing from vault root |
| **YAML Validation** | Missing required frontmatter fields, invalid controlled-vocabulary values, malformed dates |
| **Broken Links** | `[[wiki-links]]` that don't resolve to any file in the vault |
| **Orphan Detection** | Files with no inbound links (unreachable from the rest of the vault) |
| **Stub Detection** | Empty files, frontmatter-only files, files containing only placeholder text |
| **Naming Validation** | Duplicate filenames, duplicate frontmatter titles, title/filename mismatches |
| **Inventory** | Manifest of all files with type, status, and link counts (always exits clean — reporting only) |
| **Git Hygiene** *(optional)* | Branch naming, stale branches, direct commits to default branch, tag naming, commit message quality, uncommitted changes |

---

## Requirements

- **bash 3.2+** (macOS default)
- **Python 3** with **PyYAML**: `pip install pyyaml`
- **git** (only for `git_hygiene.py`)

---

## Installation

Clone or copy this repository to a convenient location:

```bash
git clone https://github.com/robertalsop/vault-linter.git ~/tools/vault-linter
```

Make the scripts executable:

```bash
chmod +x ~/tools/vault-linter/orchestrate.sh
chmod +x ~/tools/vault-linter/checks/*.sh
```

---

## Quick start

Run all checks against your vault:

```bash
./orchestrate.sh --vault-root /path/to/your/vault
```

Run with a custom config:

```bash
./orchestrate.sh --vault-root /path/to/your/vault --config config/my-vault.conf
```

Run a single check:

```bash
./checks/broken_links.sh --vault-root /path/to/your/vault
./checks/yaml_validation.sh --vault-root /path/to/your/vault --config config/my-vault.conf
python3 git_hygiene.py --vault-root /path/to/your/vault
```

---

## Configuration

Copy `config/example.conf`, edit it for your vault, and pass it via `--config`:

```bash
cp config/example.conf config/my-vault.conf
# edit my-vault.conf
./orchestrate.sh --vault-root /path/to/vault --config config/my-vault.conf
```

`defaults.conf` is always loaded first. Your config overrides only the values you specify — everything else keeps the default.

### Key options

**Frontmatter fields** — which fields every note must have:
```yaml
required_fields:
  - "title"
  - "type"
  - "status"
```

**Controlled vocabulary** — allowed values per field:
```yaml
controlled_vocabulary:
  type:
    - "note"
    - "reference"
  status:
    - "draft"
    - "active"
    - "archived"
```

**Folders where frontmatter is optional** (e.g. an inbox of rough drafts):
```yaml
frontmatter_optional_folders:
  - "inbox"
```

**Exclusions** — paths skipped by all checks:
```yaml
exclude_patterns:
  - ".git"
  - ".obsidian"
  - "archive"
```

See `config/example.conf` for a fully annotated reference of every option.

---

## Command-line flags

All checks and the orchestrator accept the same flags:

| Flag | Description |
|------|-------------|
| `--vault-root DIR` | **(required)** Path to your vault |
| `--config FILE` | Path to your vault-specific config (overrides defaults) |
| `--output-dir DIR` | Where to write reports (default: `reports/` inside vault-linter) |
| `--quiet` | Suppress stdout; write reports only |

---

## Output

Each check writes a markdown report to the output directory:

```
reports/
├── Structure_Check_report.md
├── YAML_Validation_report.md
├── Broken_Links_report.md
├── Orphan_Detection_report.md
├── Stub_Detection_report.md
├── Naming_Validation_report.md
├── Inventory_report.md
├── Git_Hygiene_report.md
└── vault_health_report.md    ← aggregate summary from orchestrate.sh
```

Report format:

```markdown
# Broken Links Report

**Vault:** /path/to/vault
**Date:** 2026-03-20T14:30:00
**Result:** FINDINGS

## Summary
| Checked | Passed | Failed | Warnings |
|---------|--------|--------|----------|
| 42      | 40     | 2      | 0        |

## Findings
- notes/Project Plan.md: broken link [[Missing Note]]
- notes/Reference.md: broken link [[Deleted Concept]]
```

### Exit codes

| Code | Meaning |
|------|---------|
| `0` | All checks clean |
| `1` | One or more findings |
| `2` | Tool error (bad config, vault not found, etc.) |

---

## Adapting for your vault

The fastest path to a working config:

1. Run with no config: `./orchestrate.sh --vault-root /your/vault`
2. Read the findings — they tell you what the defaults expect that your vault doesn't have
3. Copy `example.conf` and turn off the checks that don't apply to you (set `required_folders: []`, etc.)
4. Re-run until clean on your own vault, then tighten the rules

---

## Adding to CI

GitHub Actions example:

```yaml
- name: Vault lint
  run: |
    pip install pyyaml
    ./tools/vault-linter/orchestrate.sh \
      --vault-root . \
      --config ./tools/vault-linter/config/my-vault.conf \
      --quiet
```

The orchestrator exits `1` if any check has findings, which fails the CI step.

---

## Design principles

- **Read-only** — checks never modify vault files; they only read and report
- **Config-driven** — all rules are in config files, not hardcoded
- **Stateless** — each check runs independently; no shared state between runs
- **Conservative** — ambiguous cases are warnings, not findings; false positives destroy trust
- **Low dependencies** — bash 3.2+, Python 3, PyYAML. Nothing else required.
