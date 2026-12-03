# List the available development recipes.
default:
    @just --list

# Install the locked development dependencies and SCAM in editable mode.
setup:
    pipenv sync --dev
    pipenv run pip install -e .

# Install the editable development command in ~/.local/bin.
install-dev: setup
    pipenv run spb render
    mkdir -p "$HOME/.local/bin"
    if [ -e "$HOME/.local/bin/scam-agent" ] && [ ! -L "$HOME/.local/bin/scam-agent" ]; then echo "Refusing to replace a non-symlink: $HOME/.local/bin/scam-agent" >&2; exit 1; fi
    ln -sfn "$(pipenv --venv)/bin/scam-agent" "$HOME/.local/bin/scam-agent"
    @echo "Installed editable scam-agent at $HOME/.local/bin/scam-agent"

# Run lint checks without modifying files.
lint:
    pipenv run ruff check .

# Format Python files in place.
format:
    pipenv run ruff format .

# Check formatting without modifying files.
format-check:
    pipenv run ruff format --check .

# Type-check Python code and tests in the Pipenv environment.
typecheck:
    pipenv run ty check

# Run lint, formatting, type checks, and offline tests.
check: lint format-check typecheck test

# Run the offline test suite.
test:
    pipenv run pytest -q

# Run offline tests with statement and branch coverage.
test-coverage:
    pipenv run pytest -q --cov --cov-report=term-missing

# Run the property-based tests only.
test-property:
    pipenv run pytest -q tests/test_properties.py tests/test_chat_properties.py

# Build the Sphinx HTML documentation; treat warnings as errors.
docs:
    pipenv run sphinx-build -W -b html docs docs/_build/html

# Build and serve the HTML documentation locally; Ctrl+C stops the server.
docs-serve port="8000": docs
    pipenv run python -m http.server --bind 127.0.0.1 --directory docs/_build/html {{port}}

# Run an evaluation suite (live model calls; requires a configured agent).
eval agent="hf-glm" suite="evals/coding-basics.yml":
    pipenv run scam-agent eval run {{suite}} --agent {{agent}}

# Run the opt-in provider smoke test (requires SCAM_LIVE_MODEL and credentials).
test-live:
    : "${SCAM_LIVE_MODEL:?Set SCAM_LIVE_MODEL to opt into the live provider test}"
    pipenv run pytest tests/test_provider_live.py
