#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
case "${1:-check}" in
  latex-setup)
    bash latex-setup.sh
    ;;
  install)
    python3 -m venv .venv
    if [ -f requirements.lock.txt ]; then
      .venv/bin/python -m pip install -r requirements.lock.txt
    else
      .venv/bin/python -m pip install -r requirements.txt
    fi
    if [ -f frontend/package-lock.json ]; then
      npm --prefix frontend ci
    else
      npm --prefix frontend install
    fi
    ;;
  check)
    .venv/bin/python manage.py test workspace --verbosity 2
    npm --prefix frontend run test:unit
    npm --prefix frontend run build
    ;;
  test)
    .venv/bin/python manage.py test workspace --verbosity 2
    npm --prefix frontend run test:unit
    ;;
  unit)
    npm --prefix frontend run test:unit
    ;;
  build)
    npm --prefix frontend run build
    ;;
  format)
    frontend/node_modules/.bin/prettier --write frontend/src frontend/*browser*.mjs frontend/*.test.mjs frontend/package.json
    ;;
  setup)
    .venv/bin/python manage.py migrate
    .venv/bin/python manage.py seed_demo
    .venv/bin/python manage.py seed_chart_demo
    .venv/bin/python manage.py seed_table_demo
    ;;
  migrations)
    .venv/bin/python manage.py makemigrations workspace
    ;;
  browser-install)
    export PLAYWRIGHT_BROWSERS_PATH="$PWD/.runtime/browsers"
    cd frontend
    npx playwright install chromium
    ;;
  browser)
    export PLAYWRIGHT_BROWSERS_PATH="$PWD/.runtime/browsers"
    npm --prefix frontend run test:browser
    ;;
  browser-repositories)
    export PLAYWRIGHT_BROWSERS_PATH="$PWD/.runtime/browsers"
    node frontend/repository-browser.mjs
    ;;
  browser-discussions)
    export PLAYWRIGHT_BROWSERS_PATH="$PWD/.runtime/browsers"
    node frontend/discussion-browser.mjs
    ;;
  browser-conflicts)
    export PLAYWRIGHT_BROWSERS_PATH="$PWD/.runtime/browsers"
    node frontend/conflict-browser.mjs
    ;;
  browser-sections)
    export PLAYWRIGHT_BROWSERS_PATH="$PWD/.runtime/browsers"
    node frontend/section-tree-browser.mjs
    ;;
  browser-accounts)
    export PLAYWRIGHT_BROWSERS_PATH="$PWD/.runtime/browsers"
    node frontend/account-browser.mjs
    ;;
  browser-rooms)
    export PLAYWRIGHT_BROWSERS_PATH="$PWD/.runtime/browsers"
    node frontend/room-chat-browser.mjs
    ;;
  browser-chat)
    export PLAYWRIGHT_BROWSERS_PATH="$PWD/.runtime/browsers"
    node frontend/chat-browser.mjs
    ;;
  browser-draft-links)
    export PLAYWRIGHT_BROWSERS_PATH="$PWD/.runtime/browsers"
    node frontend/draft-links-browser.mjs
    ;;
  browser-evidence)
    export PLAYWRIGHT_BROWSERS_PATH="$PWD/.runtime/browsers"
    npm --prefix frontend run test:evidence-browser
    ;;
  browser-collapse)
    export PLAYWRIGHT_BROWSERS_PATH="$PWD/.runtime/browsers"
    npm --prefix frontend run test:evidence-browser -- --collapse-only
    ;;
  browser-comments)
    export PLAYWRIGHT_BROWSERS_PATH="$PWD/.runtime/browsers"
    npm --prefix frontend run test:evidence-browser -- --comments-only
    ;;
  browser-preferences)
    export PLAYWRIGHT_BROWSERS_PATH="$PWD/.runtime/browsers"
    npm --prefix frontend run test:evidence-browser -- --preferences-only
    ;;
  browser-ownership)
    export PLAYWRIGHT_BROWSERS_PATH="$PWD/.runtime/browsers"
    npm --prefix frontend run test:evidence-browser -- --ownership-only
    ;;
  browser-theme)
    export PLAYWRIGHT_BROWSERS_PATH="$PWD/.runtime/browsers"
    npm --prefix frontend run test:evidence-browser -- --theme-only
    ;;
  lock)
    .venv/bin/python -m pip freeze > requirements.lock.txt
    ;;
  schema)
    .venv/bin/python manage.py export_schema > openapi.json
    ;;
  audit)
    npm --prefix frontend audit --json
    ;;
  audit-fix)
    npm --prefix frontend audit fix
    ;;
  serve)
    export PAPER_DEMO_LOGIN="${PAPER_DEMO_LOGIN:-1}"
    preview_port="${2:-${PAPER_PORT:-8765}}"
    exec .venv/bin/python serve.py "$preview_port"
    ;;
  *) echo 'Usage: bash dev.sh install|check|test|unit|setup|serve [port]|build|migrations|browser-install|browser|browser-repositories|browser-discussions|browser-conflicts|browser-sections|browser-accounts|browser-chat|browser-rooms|browser-draft-links|browser-evidence|browser-collapse|browser-comments|browser-preferences|browser-ownership|browser-theme|audit|format|lock|schema' >&2; exit 2 ;;
esac
