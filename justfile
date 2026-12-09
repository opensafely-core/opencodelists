set dotenv-load := true
set positional-arguments := true

# set Docker environment to one with mounted database dir if DATABASE_DIR env var is set
docker_env := if env("DATABASE_DIR", "unset") == "unset" { "dev" } else { "dev-mount-db-dir" }

# List available commands
default:
    @{{ just_executable() }} --list

# Clean up temporary files
clean:
    rm -rf .venv

# Create the .env if it does not exist
@_env:
    test -f .env || cp dotenv-sample .env

# devenv and prodenv lock and sync so the environment is up-to-date with the
# lockfile. prodenv removes extra packages from the environment to be more
# like production. devenv keeps them (--inexact), so that developers can
# install their choice of tooling.

# Install and sync development dependencies
@devenv: _env && install-precommit
    uv sync --inexact

# Install and sync production dependencies
@prodenv:
    uv sync --no-dev

# Ensure precommit is installed
@install-precommit:
    test -f {{source_directory()}}/.git/hooks/pre-commit || uv run pre-commit install

# Update readable uv requirements format file
uvmirror file="requirements.uvmirror":
    rm -f {{ file }}
    uv export --format requirements-txt --frozen --no-hashes --all-groups --all-extras > {{ file }}

# Both upgrade recipes upgrade dependencies specified in pyproject.toml to the
# latest version available, while respecting the cooldown in its exclude-newer,
# and update both the lockfile and environment.
# Development and transitive packages are included. Packages in the
# environment that are not present in the lockfile are not removed.
# Upgrade a single package + its dependencies
upgrade-package package: && devenv
    uv lock --upgrade-package {{ package }}

# Upgrade all dependencies
upgrade-all: && devenv
    uv lock --upgrade

# Upgrade lockfile, environment, and uvmirror
update-dependencies: upgrade-all && uvmirror

# Validate uv.lock
check-lockfile:
    uv lock --check

# Create or update admin user account
create-admin username password:
    uv run manage.py create_user {{ username }} -p {{ password }} --admin

# Run non-functional Python tests, coverage
test-py *args:
    uv run manage.py collectstatic --no-input && \
    uv run python -m pytest \
    --cov=builder \
    --cov=codelists \
    --cov=coding_systems \
    --cov=mappings \
    --cov=opencodelists \
    --cov-report html \
    --cov-report term-missing:skip-covered \
    -m "not functional" "$@"

# Run nonfunctional Python tests, no coverage
test-py-nocov *args:
    uv run manage.py collectstatic --no-input && \
    uv run -m pytest \
    -m "not functional" "$@"

# Run the Python functional tests, using Playwright.
test-functional *args:
    uv run manage.py collectstatic --no-input && \
    uv run -m pytest \
    -m "functional" "$@"

# Run all the tests
test: assets-test test-py test-functional

# Lint, check formatting, no change
check *args: check-lockfile
    uv run ruff format --diff --quiet .
    uv run ruff check --output-format=full .
    uv run djhtml --tabwidth 2 --check templates/

# Fix linting, formatting, import sorting
fix:
    uv run ruff check --fix .
    uv run ruff format .
    uv run djhtml --tabwidth 2 templates/

# Setup/update local dev environment
dev-setup: assets
    uv run manage.py migrate

# Run the dev project
run:
    uv run manage.py runserver localhost:7000

# Run a Django management command
manage *args:
    uv run manage.py "$@"

# Make migrations and apply as needed
migrations:
    just manage makemigrations
    just manage migrate

# Remove built/collected  assets/static files
assets-clean:
    rm -rf assets/dist
    rm -rf staticfiles

# Install the Node.js dependencies
assets-install *args:
    #!/usr/bin/env bash
    set -euo pipefail


    # Exit if lock file has not changed since we installed them. -nt == "newer than",
    # but we negate with || to avoid error exit code.
    test package-lock.json -nt node_modules/.written || exit 0

    npm ci --include=dev "$@"
    touch node_modules/.written

# Build the Node.js assets
assets-build:
    #!/usr/bin/env bash
    set -euo pipefail


    # Find files which are newer than dist/.written in the src directory. grep
    # will exit with 1 if there are no files in the result.  We negate this
    # with || to avoid error exit code.  We wrap the find in an if in case
    # dist/.written is missing so we don't trigger a failure prematurely.
    if test -f assets/dist/.written; then
        find assets/src -type f -newer assets/dist/.written | grep -q . || exit 0
    fi

    npm run build
    touch assets/dist/.written

# Run django's collectstatic if needed
collectstatic:
    uv run ./scripts/collect-me-maybe.sh

# Install npm, build and collect assets
assets: assets-install assets-build collectstatic

# Rebuild all npm/static assets
assets-rebuild: assets-clean assets

# Run dev assets server
assets-run: assets-install
    #!/usr/bin/env bash
    set -euo pipefail

    if [ "$ASSETS_DEV_MODE" == "False" ]; then
        echo "Set ASSETS_DEV_MODE to a truthy value to run this command"
        exit 1
    fi

    npm run dev

# Run NPM typecheck and lint
assets-lint: assets-install
    npm run typecheck
    npm run lint

# Run NPM lint and tests
assets-test: assets-install
    npm run lint
    npm run test:coverage

# Build dev setup with test fixture data
build-dbs-for-local-development nuclear="":
    #!/usr/bin/env bash
    set -euo pipefail

    # WARNING: Passing 'nuclear' to this just recipe will create a
    # backup copy of your current local db, if it exists, then create a
    # new empty core `db.sqlite3` in the root directory of your
    # opencodelists project folder.
    if [ -n "{{ nuclear }}" ]; then

        if [[ -z "${DATABASE_URL:-}" ]]; then
            CORE_DB_PATH="db.sqlite3"
            else
            CORE_DB_PATH="${DATABASE_URL/sqlite:\/\/\//}"
            fi
        echo "Nuclear option enabled: moving $CORE_DB_PATH to $CORE_DB_PATH.backup"

        mv "$CORE_DB_PATH" "$CORE_DB_PATH.backup"

        # Set up or update the local dev environment:
        # - Recreates core DB and applies migrations
        just dev-setup

        # Run custom command to:
        # - Load CodingSystemReleases needed for the test data fixtures
        # - Remove old coding system release dbs (with confirmation)
        # - Create and migrate new coding system release dbs
        # - Load test data into coding system release dbs
        uv run manage.py setup_local_dev_databases
    else
        echo "Skipping creation of a new empty core db.sqlite3. Run with 'nuclear' parameter to enable."
    fi

# Build Docker image env=dev|prod
docker-build env="dev": _env
    {{ just_executable() }} docker/build {{ env }}

# Run JavaScript checks in Docker container
docker-check-js: _env
    {{ just_executable() }} docker/check-js

# Run Python checks in Docker container
docker-check-py: _env
    {{ just_executable() }} docker/check-py {{ docker_env }}

# Run Python non-functional tests, Docker
docker-test-py *args="": _env
    {{ just_executable() }} docker/test-py {{ args }}

# Run functional tests in Docker container
docker-test-functional *args="": _env
    {{ just_executable() }} docker/test-functional {{ args }}

# Run JavaScript tests in Docker container
docker-test-js: _env
    {{ just_executable() }} docker/test-js

# Run tests in Docker container
docker-test: _env
    {{ just_executable() }} docker/test

# Run dev server in Docker container
docker-serve env="dev" *args="": _env
    {{ just_executable() }} docker/serve {{ if env == "dev" { docker_env } else { env } }} {{ args }}

# Run cmd in dev Docker continer
docker-run *args="bash": _env
    {{ just_executable() }} docker/run {{ docker_env }} {{ args }}

# Exec command dev Docker container
docker-exec *args="bash": _env
    {{ just_executable() }} docker/exec {{ docker_env }} {{ args }}

# Run Docker smoke test
docker-smoke-test host="http://localhost:7000" env="prod": _env
    {{ just_executable() }} docker/smoke-test {{ host }} {{env}}

# Check migrations in Docker container
docker-check-migrations *args="":
    {{ just_executable() }} docker/check-migrations {{ docker_env }} {{ args }}

# The external data source update recipes should be run after a new release.

# Update NHS PCD refsets
update-pcd-refsets *args:
    uv run manage.py runscript update_nhs_refsets --script-args="{{ args }}"

# Update NHS drug refsets
update-drug-refsets *args:
    uv run manage.py runscript update_nhs_refsets --script-args="--drugs {{ args }}"
