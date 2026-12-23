# The sbx kit image (docs/sbx-kit.md). The development image is /Dockerfile.
FROM docker.io/sbx/shell-image:latest@sha256:72d57437e857aab8e6ca867a2af36b2de03d3bfee28e5e582809d1c5a5e59c13

ARG KODING_AGENT_VERSION

# Root-owned, so the agent cannot modify its own harness. A release that needs a
# newer Python than the base image has fails the build.
USER root
RUN git -c advice.detachedHead=false clone -q --depth 1 \
      --branch "v${KODING_AGENT_VERSION}" \
      https://github.com/kaijennissen/koding-agent.git /tmp/src \
 && cd /tmp/src \
 && UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/opt/koding-agent \
      uv sync --locked --no-dev --no-editable \
 && rm -rf /tmp/src /root/.cache/uv \
 && /opt/koding-agent/bin/koding-agent --version

# SSH is not reachable from the sandbox; use HTTPS for SSH remotes.
RUN git config --system url."https://github.com/".insteadOf git@github.com: \
 && git config --system --add url."https://github.com/".insteadOf ssh://git@github.com/
ENV GIT_TERMINAL_PROMPT=0

USER agent
WORKDIR /home/agent/workspace
ENTRYPOINT ["/opt/koding-agent/bin/koding-agent", "--provider", "openrouter", "--model", "anthropic/claude-opus-5.5"]
CMD []
