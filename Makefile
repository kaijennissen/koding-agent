REPO ?= .
WORKSPACE ?= /tmp/agent-workspace
PROVIDER ?=
MODEL ?=
ARGS ?=

.PHONY: copy build run

copy:
	rm -rf "$(WORKSPACE)"
	git clone --no-hardlinks "$(REPO)" "$(WORKSPACE)"

build:
	docker build --tag agent_sandbox --file Dockerfile .

# Usage: make run PROVIDER=openrouter MODEL=<model> ARGS="--prompt '...'"
# API keys are forwarded from the host environment only if set there.
run: build
	@test -d "$(WORKSPACE)" || { echo "$(WORKSPACE) missing; run 'make copy' first"; exit 1; }
	docker run --rm \
	    -it \
	    --read-only \
	    --tmpfs /tmp:size=64m \
	    --cap-drop ALL \
	    --security-opt no-new-privileges \
	    --pids-limit 100 \
	    --memory 4g \
	    --cpus 2 \
	    --add-host=host.docker.internal:host-gateway \
	    -e OPENROUTER_API_KEY \
	    -e OPENAI_API_KEY \
	    --volume "$(WORKSPACE)":/workspace \
	    --name agent-sandbox \
	    agent_sandbox \
	    /opt/app/bin/koding-agent --max-turns 50 \
	    $(if $(PROVIDER),--provider $(PROVIDER)) \
	    $(if $(MODEL),--model $(MODEL)) \
	    $(ARGS)
