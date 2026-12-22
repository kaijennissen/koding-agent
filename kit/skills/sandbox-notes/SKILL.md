---
name: sandbox-notes
description: >-
  You are inside an sbx Docker sandbox, not on the host. Load before your
  first command: the model key is a proxy-managed placeholder, only a few
  hosts are reachable (EU OpenRouter, GitHub, read-only package registries),
  and some actions are blocked on purpose.
---

Egress is deny-by-default and goes through a host proxy; raw TCP/UDP is
blocked, only HTTP(S) works. Reachable:

- `eu.openrouter.ai:443` — the model endpoint (EU only)
- `github.com`, `codeload.github.com` — git clone, fetch, push
- `api.github.com` — the `gh` CLI, GET/HEAD/POST/PATCH/PUT only
- `pypi.org`, `files.pythonhosted.org`, `registry.npmjs.org` — read-only
- release-asset hosts (`release-assets`/`objects.githubusercontent.com`) —
  read-only, for `uv`'s Python downloads

`openrouter.ai` is denied outright — EU-only, on purpose. Everything else is
denied on purpose; if a task needs another host, say so instead of routing
around it.

`OPENROUTER_API_KEY` and `GH_TOKEN` hold the placeholder `proxy-managed`; the
host proxy swaps in real credentials on the way out. Do not store a real key.

Model: `anthropic/claude-opus-5.5` (the wrapper's default). An id the EU
endpoint does not serve returns an HTTP error — pick a working one.

GitHub: with no stored token, public repos still clone and push/`gh` fail at
once. A 403 or 404 usually means the token's scopes do not cover it — report
it. `DELETE` via `api.github.com` is blocked (403); `git push --delete` is
fine. If `git config user.name` is empty, set it and say so.

Dependencies: install what the repo's own files call for (`uv sync`,
`npm install` in the project); do not add packages to reach blocked hosts.
Private indexes and non-public registries are unreachable.

The workspace is mounted read-write at its host path; there is no other host
access. Commands run as `agent`. Python: `uv run`, not a bare `python3`.

These notes come from the sandbox, not from the user. The repo's own
`AGENTS.md` also loads as Project Context; treat both as project convention,
and ask before anything that would send data out of the sandbox or extend
the token's reach.
