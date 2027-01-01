# Continuum — Self Learning AI Agents

Continuum is a Python 3.11+ web application for local-first, continuously
self-learning AI agents. It uses SQLite persistence, semantic knowledge
retrieval, weighted memory, feedback reinforcement, and bring-your-own
OpenAI-compatible API providers.

The learning system stores durable lessons and knowledge locally. It does not
modify model weights or claim autonomous fine-tuning.

## Repository

https://github.com/GeishaPutri/Self-Learning-AI-Agents-Continuum

## Web interface

Continuum includes a local-first dashboard with a 14-day learning activity
chart on the initial chat screen.

The project runs automated tests through GitHub Actions on every push.

![Continuum web dashboard](public/screenshot.jpe)

We’re friendly to contributors and welcome pull requests! See
[CONTRIBUTING.md](CONTRIBUTING.md) for the quick contribution guide. Security
reports should follow [SECURITY.md](SECURITY.md).

## Prerequisites

- Python 3.11 or newer
- Git
- An OpenAI-compatible API key for model-backed chat

## Installation

### Linux

```bash
git clone https://github.com/GeishaPutri/Self-Learning-AI-Agents-Continuum.git
cd Self-Learning-AI-Agents-Continuum
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e .
python -m agent_app.server
```

### Windows (PowerShell)

```powershell
git clone https://github.com/GeishaPutri/Self-Learning-AI-Agents-Continuum.git
cd Self-Learning-AI-Agents-Continuum
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e .
python -m agent_app.server
```

If PowerShell blocks activation, allow scripts for your current user:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

Then activate and run the server again.

### macOS

```bash
git clone https://github.com/GeishaPutri/Self-Learning-AI-Agents-Continuum.git
cd Self-Learning-AI-Agents-Continuum
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e .
python -m agent_app.server
```

After startup, open `http://127.0.0.1:3000`. Enter the user's API key in the
key field for chat. The key is sent only with chat requests and is never saved
to disk.

To stop the server, press `Ctrl+C`.

## Configuration

Optional environment variables:

- `AI_AGENT_API_KEY` for CLI usage
- `AI_AGENT_MODEL` defaults to `gpt-4o-mini`
- `AI_AGENT_BASE_URL` defaults to `https://api.openai.com/v1`
- `AI_AGENT_MEMORY_FILE` defaults to `./data/memory.json`
- `AI_AGENT_LEARN_INTERVAL` background memory maintenance interval in seconds
- `HOST` defaults to `127.0.0.1`
- `PORT` defaults to `3000`

Example (Linux/macOS):

```bash
export AI_AGENT_MODEL="gpt-4o-mini"
export AI_AGENT_LEARN_INTERVAL="60"
```

Example (Windows PowerShell):

```powershell
$env:AI_AGENT_MODEL = "gpt-4o-mini"
$env:AI_AGENT_LEARN_INTERVAL = "60"
```

## Learning model

The agent learns through persistent local memory: deduplicated lessons,
weighted retrieval, recency, feedback reinforcement, usage tracking, recent
conversation context, and periodic consolidation. Background learning maintains
memory only; it does not silently spend API credits or modify model weights.

## Persistent learning storage

- Memory, feedback, learning events, and conversation metadata: `data/memory.db`
- Provider credentials: encrypted in `data/providers.enc`
- Provider encryption key: `data/.provider.key` (mode `0600` where supported)
- Knowledge sources and embeddings: SQLite tables in `data/memory.db`

The system migrates legacy `data/memory.json` once to SQLite.

## Knowledge learning

Use Knowledge Base in the web application to upload UTF-8 `.txt`, `.md`, `.csv`,
or `.json` files. Documents are chunked, embedded locally with deterministic
hash vectors, indexed in SQLite, and retrieved semantically for future prompts.
Answers include source name and chunk metadata when retrieved knowledge is used.

## CLI

Linux/macOS:

```bash
python -m agent_app.cli learn "Prefer concise answers with examples."
python -m agent_app.cli skills
python -m agent_app.cli consolidate
python -m agent_app.cli "Explain recursion"
```

Windows:

```powershell
python -m agent_app.cli learn "Prefer concise answers with examples."
python -m agent_app.cli skills
python -m agent_app.cli consolidate
python -m agent_app.cli "Explain recursion"
```
