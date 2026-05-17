# Contributing to tacit-kb

Thank you for your interest in contributing to tacit-kb!

## Prerequisites

Before submitting a PR, run `bash doctor.sh` and ensure all checks pass:

```bash
bash doctor.sh
# Expected: 5/5 PASS (or 4 PASS + 1 WARN for optional ZAI_API_KEY)
```

## Development Setup

1. Clone the repo and run bootstrap:
   ```bash
   git clone https://github.com/<your-github-username>/tacit-kb.git
   cd tacit-kb
   bash bootstrap.sh
   ```

2. Run tests:
   ```bash
   source ~/.venvs/tacit-kb/bin/activate
   cd plugins/tacit-kb
   python -m pytest tests/ scripts/tests/ -v
   ```

## Pull Request Guidelines

- Keep PRs focused — one feature or fix per PR
- Add tests for new functionality in `plugins/tacit-kb/tests/` or `scripts/tests/`
- Update `docs/` if adding new commands or changing behavior
- Run `doctor.sh` and paste the output in your PR description
- Follow existing code style (type hints, docstrings, R18 atomic write for file operations)

## Code of Conduct

Be respectful and constructive. We're all here to build better tools for knowledge management.

## Reporting Security Issues

See [SECURITY.md](SECURITY.md) for responsible disclosure guidelines.
