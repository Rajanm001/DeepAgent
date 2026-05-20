# Contributing

Thanks for considering a contribution. This repo is small enough that the process is light.

## Dev setup

```bash
# from the repo root
cd deepresearch-x
python -m venv .venv
.venv\Scripts\activate          # on Windows
# or: source .venv/bin/activate  # on macOS/Linux
pip install -e ".[dev]"
cp .env.example .env             # then fill in keys you actually need
```

Docker users can `docker compose up --build` from the same directory.

## Running checks

```bash
python -m ruff check .
python -m pytest -q
```

CI runs both on every PR. Keep them green.

## Style

- Black-compatible (`ruff format` if you want to auto-format; ruff lint config lives in `pyproject.toml`).
- Async-first. If you need to call a sync library, wrap it in `asyncio.to_thread`.
- Type-annotate new public APIs. Pydantic models for any structured data crossing a layer.
- Prefer composition over inheritance; the only ABC we use is `BaseTool`.

## Commits

Conventional Commits style (`feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:`). Keep PRs focused.

## Adding a tool

1. Subclass `BaseTool` in `tools/`, implement `execute(payload) -> ToolResult`.
2. Register it in `api/app.py` inside `lifespan`.
3. Add a unit test under `tests/` that exercises both the happy path and a failure path.
4. Update `README.md` if the tool changes the user-visible surface.

## Adding an agent

1. New module under `agents/` exposing a callable that takes the harness context plus whatever inputs it needs.
2. Wire it into `DeepResearchRuntime.run_turn` and publish appropriate `AgentEnvelope`s.
3. Document the new step in `ARCHITECTURE.md`.

## Security

Do not file public issues for security reports — open a private security advisory on GitHub or email the maintainer.
