# Contributing to ccviz

## Setup

```bash
git clone https://github.com/your-org/ccviz
cd ccviz
pip install -e ".[dev]"
```

## Running Tests

```bash
pytest tests/ -v
```

## Frontend Development

The frontend is a React + Vite app. Pre-built assets ship with the pip package so most contributors don't need to touch it. If you do need to work on the UI:

```bash
# First start the backend
ccviz start --no-open

# Then start the frontend dev server (proxies /api to :7842)
cd frontend
npm install
npm run dev
# Open http://localhost:5173
```

To update the bundled frontend after making changes:

```bash
cd frontend
npm run build
# Outputs to ccviz/frontend/ — commit both source and build
```

## Project Structure

```
ccviz/
├── ccviz/
│   ├── db.py        # SQLite schema + queries
│   ├── hooks.py     # hook handler called by Claude Code
│   ├── server.py    # FastAPI REST + SSE
│   └── cli.py       # ccviz start/stop/status/uninstall
├── frontend/        # React source (Vite + TypeScript)
├── tests/           # pytest test suite
└── pyproject.toml
```

## How Hooks Work

`ccviz start` injects four hooks into `~/.claude/settings.json`:

| Hook | Phase | What it does |
|------|-------|--------------|
| `UserPromptSubmit` | user sends message | creates a new Turn |
| `PreToolUse` | before each tool call | inserts a `running` node |
| `PostToolUse` | after each tool call | updates node to `done` |
| `Stop` | session ends | marks session as `ended` |

Each hook calls `python -m ccviz.hooks <phase>` and reads a JSON payload from stdin.

## Pull Requests

- Keep PRs focused — one feature or fix per PR
- Add or update tests for any logic changes
- Run `pytest tests/ -v` before submitting
