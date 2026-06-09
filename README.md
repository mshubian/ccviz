# ccviz

**Real-time workflow visualization for Claude Code.**

See exactly what Claude did for each of your requests — every tool call, thinking step, and parallel execution — rendered as an interactive DAG in your browser.

![ccviz screenshot](assets/ccviz.png)

---

## Install

```bash
pip install ccviz
ccviz start
```

Requires **Python ≥ 3.10**. No Node.js needed.

---

## What You Get

| Feature | Details |
|---------|---------|
| **Per-turn workflow graph** | Each user message gets its own DAG — no more scrolling through one giant session |
| **Parallel execution** | Parallel tool calls render side-by-side in the same column |
| **Thinking & planning nodes** | Claude's reasoning steps appear inline between tool calls |
| **Near-real-time** | New nodes appear within 2–5 seconds as Claude executes |
| **Node detail panel** | Click any node to see full input/output with JSON formatting |
| **Filter & search** | Filter by tool type or search across all nodes in the current turn |
| **Keyboard navigation** | `←` `→` to switch between turns |

### Node Types

| Color | Type | Tools |
|-------|------|-------|
| 🔵 Blue | File ops | `Read`, `Edit`, `Write` |
| 🟠 Orange | Shell | `Bash` |
| 🟢 Green | Search | `WebSearch`, `WebFetch` |
| 🟣 Purple | Agent | `Agent`, sub-agents |
| 🔴 Red | Interaction | `AskUserQuestion`, `TodoWrite`, plan mode |
| 🔷 Indigo | Thinking | Extended thinking blocks |
| 🟡 Yellow | Planning | Claude's reasoning text |

---

## Quick Start

```bash
# 1. Install and start
pip install ccviz
ccviz start
# Opens http://localhost:7842 automatically

# 2. Use Claude Code as normal
claude

# 3. Watch the workflow appear in your browser
```

---

## How It Works

```
Claude Code  →  Hooks (UserPromptSubmit / PreToolUse / PostToolUse / Stop)
                      │
                      ▼
               ~/.ccviz/db.sqlite
                      │
                      ▼
            ccviz server :7842  →  SSE  →  Browser (React Flow)
```

`ccviz start` injects four hooks into `~/.claude/settings.json` (global). Each hook fires at key moments, writing structured data to a local SQLite database. The browser subscribes via SSE and updates the graph incrementally — no page refresh needed.

All data stays on your machine. Nothing is sent off-device.

---

## CLI

```bash
ccviz start [--port PORT] [--no-open]   # inject hooks, start server, open browser
ccviz stop                               # stop server (hooks stay active)
ccviz status                             # server · hooks · DB info
ccviz uninstall                          # remove hooks + stop server (data preserved)
```

Default port: **7842**

---

## Data

```
~/.ccviz/
├── db.sqlite      # all sessions, turns, tool calls
└── server.log     # server stderr
```

To remove everything:

```bash
ccviz uninstall && rm -rf ~/.ccviz
```

---

## Development

```bash
git clone https://github.com/mshubian/ccviz
cd ccviz
pip install -e ".[dev]"
pytest tests/ -v
```

Frontend (optional — pre-built assets ship with the package):

```bash
cd frontend
npm install
npm run dev     # dev server :5173, proxies /api → :7842
npm run build   # outputs to ccviz/frontend/
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for full details.

---

## License

MIT © [mshubian](https://github.com/mshubian)
