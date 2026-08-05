# Contributing to PhoneFarm

Thank you for considering contributing to PhoneFarm! This document outlines the guidelines to keep the project healthy and consistent.

## Code of Conduct

Be respectful and constructive. Harassment or discrimination of any kind is not tolerated.

## How to Contribute

### Reporting Bugs

Open an issue and include:
- A clear title and description
- Steps to reproduce
- Expected vs. actual behavior
- Your environment (OS, Python version, ADB version)
- Any relevant logs (please redact personal information)

### Suggesting Features

Open an issue with the `enhancement` label. Describe the problem you are solving and, if possible, a rough implementation idea.

### Submitting Code

1. **Fork** the repository and create a branch:
   ```bash
   git checkout -b feature/my-feature
   ```
2. **Follow the code style** — the project uses Python type hints, module-level docstrings in the style of existing files, and section comments (`# ─── Section ───`).
3. **Do not add comments unnecessarily** in code — prefer clear names and docstrings.
4. **Test your changes** before submitting:
   ```bash
   python -m py_compile <changed_files>
   node --check web/app.js   # if you touched frontend JS
   ```
   If you touch the server, verify it starts:
   ```bash
   python main.py
   ```
5. **Commit** with a concise message describing the change:
   ```bash
   git commit -m "feat: add support for X"
   ```
6. **Push** and open a Pull Request describing what and why.

## Project Conventions

- **Language:** Code comments/docstrings may be Turkish or English; prefer English for new code.
- **Database:** Schema changes go in `Database._init_db()` in `database/db.py`; all access is via dedicated methods.
- **New automation:** Create `scripts/<name>_automation.py` with a `Bot` class (per device) and a `Farm` class (multi-device) that exposes a `batch_*` method.
- **New API endpoint:** Register it in `api/routes.py` and expose the corresponding UI function in `web/app.js`.

## Review Process

Maintainers will review pull requests. Feedback should be addressed before merge. Two approvals are preferred for non-trivial changes.
