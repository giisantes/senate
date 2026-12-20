# Contributing

```sh
git clone https://github.com/giisantes/senate && cd senate
uv sync
uv run pre-commit install   # optional: formatting and secret scanning before each commit
uv run pytest
```

Before opening a pull request, run the same checks as CI:

```sh
uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run pytest
```

## Rules for test data

Tests build their own synthetic exports and transcripts in temporary folders. **Never commit real exports, chats, HAR files or cookies**, even trimmed. If the export format changes, describe the new shape in the issue with placeholder values.

## Commits

Use [Conventional Commits](https://www.conventionalcommits.org/) (`feat:`, `fix:`, `docs:`, `test:`, `chore:`), and add a CHANGELOG entry for anything users will notice.
