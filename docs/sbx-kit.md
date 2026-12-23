# Running koding-agent in a Docker sandbox

[`kit/koding-agent`](../kit/koding-agent) is a
[v3 sandbox kit](https://github.com/docker/sandbox-kit-spec) for `sbx`. It installs a
released version of koding-agent, not the code in this checkout, and runs it on
OpenRouter's EU endpoint. Ollama and OpenAI are not supported in the sandbox.

For the option that runs your checkout and every backend, see
[docs/container.md](container.md).

## Setup

```sh
sbx secret set openrouter
sbx secret set github       # optional: private repositories and pushes
```

Set the secrets before you create a sandbox. The GitHub token also needs a binding in
`~/.config/sbx/credentials.yaml`; without it, pushes fail:

```yaml
bindings:
  github:
    apiKey:
      domains: [github.com]
```

Use a fine-grained token with Contents write, limited to the repositories you work on.
The agent can use it on every repository it covers.

## Use

```sh
sbx run ./kit/koding-agent --name my-repo --clone /path/to/my-repo   # create, open the TUI
sbx run --name my-repo                                               # open it again
sbx run --name my-repo -- -p "fix the failing test"                  # one-shot
sbx run --name my-repo -- -m <model>                                 # another model
sbx rm my-repo
```

`--clone` runs the agent on a private clone inside the sandbox, so your checkout is
never written to. It applies when the sandbox is created. Get the agent's commits out
by pushing a branch or fetching from the sandbox.

Arguments after `--` go to koding-agent and override the kit's provider and model.

## Network and credentials

- Allowed: OpenRouter's EU endpoint, git over HTTPS on GitHub, and read-only access to
  PyPI, npm and GitHub release downloads for the repository's dependencies.
- Denied: the global OpenRouter endpoint and the GitHub API. The agent can push
  branches but cannot open pull requests.
- Hosts that your machine-wide `sbx` policy allows are reachable too. `sbx policy ls
  <sandbox>` lists them.
- The sandbox only sees placeholders for the API key and the token. The proxy on the
  host adds the real values to requests, including git's, so git needs no credential
  helper.
- Open package registries mean the agent can install and run any published package.

## Upgrade

After a release, set `args.version.default` in
[`koding-agent.yaml`](../kit/koding-agent/koding-agent.yaml) to the new version. Existing
sandboxes keep the old one, so create a new sandbox.
