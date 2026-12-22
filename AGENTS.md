# Agent instructions

Custom integration `ha_sabnzbd` for Home Assistant, distributed through the Home Assistant Marketplace
(HACS repository format). It offers the features of the `sabnzbd` integration of Home Assistant Core and more
under its own domain, and ships its own client for the SABnzbd API, `aiosab`.

This file only covers the rough structure and the guidelines. Details belong in the code and its docstrings.
Keep this file and the READMEs short.

## Structure

- `custom_components/ha_sabnzbd/`: the integration, with the dashboard card in `frontend/`
- `custom_components/ha_sabnzbd/aiosab/`: the client library, inside the integration so the release zip ships it
- `lib/aiosab/`: packaging, README and tests of the client library
- `tests/`: tests of the integration
- `.github/workflows/`: CI, validation and release

## Home Assistant standards

Always follow the Home Assistant developer documentation, guidelines and Integration Quality Scale:

- Integrations: https://contributors.home-assistant.io/core/integrations/
- Quality Scale: https://contributors.home-assistant.io/core/quality-scale/
- Tests: https://contributors.home-assistant.io/core/development/tests/

The integration is on the Platinum tier. Update `quality_scale.yaml` when a change affects a rule.

If something in this repository is outdated compared with the current documentation (new features,
APIs, dependencies or recommended patterns), propose the change, but do not make it unless asked.

## Integration

- Keep the domain `ha_sabnzbd`, so the integration runs next to the built-in `sabnzbd` integration.
- Keep unique IDs, translation keys, device identifiers, actions with their responses and the config entry format
  stable. A change to the config entry data needs a new entry version and a migration.
- Support SABnzbd 4.0 or newer. Do not add code for older versions.
- There is no `strings.json`: edit `translations/en.json` and `translations/de.json` together. The German texts
  use the names of the SABnzbd menus.
- The queue card is plain JavaScript without dependencies or a build step, with its texts in English and German.
- `version` in `manifest.json` stays at `0.0.0`. The release workflow sets it from the tag.

## Client library

- It is our own implementation. Do not look at, copy or adapt code from other SABnzbd client libraries.
  Work from the official SABnzbd API documentation and the SABnzbd server source.
- No Home Assistant imports, so the library can be published on PyPI later.
- Every request goes through `_transport.py`. Keep the API key, passwords and NZB URLs out of logs and errors.
- Library tests run against the local mock server in `lib/aiosab/tests`. Integration tests mock `SabnzbdClient`.

## Git and GitHub

- Write everything in the repository in English: code, comments, commit messages, PR titles and
  descriptions, review comments.
- Commit messages follow [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/),
  for example `feat: add history sensor` or `ci: bump ruff`.
- PR titles describe the change briefly.

## Checks

CI uses Python 3.14 and the versions pinned in `requirements_test.txt`, and runs the tests a second time with the
minimum Home Assistant version in `hacs.json`. hassfest and the Marketplace validation only run in CI.

```shell
uv venv -p 3.14 .venv
uv pip install -p .venv -r requirements_test.txt
source .venv/bin/activate
uv pip install "$(python script/frontend_requirement.py)"  # for the tests of the queue card

ruff check . && ruff format --check .
mypy custom_components
pylint custom_components tests
PYTHONPATH=custom_components/ha_sabnzbd:lib/aiosab/tests pylint lib/aiosab/tests
node --check custom_components/ha_sabnzbd/frontend/sabnzbd-queue-card.js

# The 95 % coverage minimum applies to both runs combined.
pytest -c lib/aiosab/pyproject.toml lib/aiosab/tests --cov --cov-report= --cov-fail-under=0
pytest --cov --cov-append
```

Update snapshots with `pytest --snapshot-update` and review the diff.
