# Agent instructions

Custom integration `ha_sabnzbd` for Home Assistant, distributed through the Home Assistant Marketplace
(HACS repository format). It offers the features of the `sabnzbd` integration of Home Assistant Core under its
own domain, plus an action that returns the queue with the progress of each job, and ships its own client for
the SABnzbd API, `aiosab`.

## Repository structure

| Path | Content |
| --- | --- |
| `custom_components/ha_sabnzbd/` | The integration: config flow (user, SSDP, reauth, reconfigure), coordinators, binary sensor, button, event, number, sensor and update platforms, the `add_nzb`, `get_queue` and `pause` actions in `services.py` and `services.yaml`, the queue card in `frontend/` (served and loaded by `card.py`, fed by the websocket command in `websocket_api.py`), diagnostics, `manifest.json`, `quality_scale.yaml`, `translations/` (`en.json`, `de.json`), `icons.json` and the brand images in `brand/` |
| `custom_components/ha_sabnzbd/aiosab/` | Our async client library. It lives inside the integration so the release zip ships it |
| `lib/aiosab/` | Packaging of the client as a standalone wheel (`pyproject.toml`), its README and its tests |
| `tests/` | Integration tests with `pytest-homeassistant`, Syrupy snapshots in `snapshots/`, JSON fixtures in `fixtures/` |
| `.github/workflows/` | `ci.yml` (Ruff, card syntax, mypy, pylint, pytest with the pinned versions and with the minimum Home Assistant version in `hacs.json`), `validate.yml` (hassfest, Marketplace validation), `release.yml` (writes the tag version into the `manifest.json` inside `ha_sabnzbd.zip` and attaches the zip to the release; in the repository, `version` in `manifest.json` stays at the placeholder `0.0.0`) |
| `hacs.json` | Marketplace metadata: minimum Home Assistant version and zip release |
| `pyproject.toml` | Ruff, pylint and mypy configuration taken from Home Assistant Core, pytest and coverage settings |
| `requirements_test.txt` | Pinned Home Assistant and tool versions used by CI |
| `script/frontend_requirement.py` | Prints the `home-assistant-frontend` requirement of the installed Home Assistant, which CI and local test environments install |

## Home Assistant standards

Always follow the Home Assistant developer documentation, guidelines and Integration Quality Scale:

- Integrations: https://contributors.home-assistant.io/core/integrations/
- Quality Scale: https://contributors.home-assistant.io/core/quality-scale/
- Tests: https://contributors.home-assistant.io/core/development/tests/

The integration is on the Platinum tier. Update `quality_scale.yaml` when a change affects a rule.

If something in this repository is outdated compared with the current documentation (new features,
APIs, dependencies or recommended patterns), propose the change, but do not make it unless asked.

## Compatibility

- The domain is `ha_sabnzbd`, so the integration runs next to the built-in `sabnzbd` integration. Do not
  switch to the domain `sabnzbd`.
- Keep unique IDs (`<entry_id>_<entity description key>`), entity translation keys, device identifiers,
  the action and its response, and the config entry format stable. A change to the config entry data needs
  a new entry version and a migration.
- Entries from the user flow have no unique ID, entries from SSDP have the UDN of the server. Duplicates are
  found by the saved URL, which is always the URL the client reports in `server_url`, and by the saved API
  key, which SABnzbd creates randomly for each installation. A discovered server is a duplicate if an entry
  has its host and port. A discovered entry follows its server to another port or scheme on the same host
  once the saved API key works there.
- Only SABnzbd 4.0 or newer is supported. Do not add code for older versions.

## aiosab

- It is our own implementation. Do not look at, copy or adapt code from other SABnzbd client libraries.
  Work from the official SABnzbd API documentation and the SABnzbd server source.
- No Home Assistant imports, so the library can be published on PyPI later.
- Every request goes through `_transport.py`, which translates HTTP errors and `{"status": false, "error": ...}`
  answers into exceptions and keeps the API key out of messages. `SabnzbdClient` has one method per call.
- Models convert the texts of SABnzbd into bytes, bytes per second, `timedelta`, aware `datetime` and enums with
  an `UNKNOWN` member for values of newer versions. Details are in `lib/aiosab/README.md`.
- Library tests run against the local mock server in `lib/aiosab/tests`, whose fixtures follow the responses of
  SABnzbd 5.2 and 4.0. Integration tests mock `SabnzbdClient`.

## Git and GitHub

- Write everything in the repository in English: code, comments, commit messages, PR titles and
  descriptions, review comments.
- Commit messages follow [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/),
  for example `feat: add history sensor` or `ci: bump ruff`.
- PR titles describe the change briefly.

## Running checks locally

CI uses Python 3.14 and the versions pinned in `requirements_test.txt`:

```shell
uv venv -p 3.14 .venv
uv pip install -p .venv -r requirements_test.txt
source .venv/bin/activate
# The frontend that the installed Home Assistant requires, for the tests of the queue card.
uv pip install "$(python script/frontend_requirement.py)"

ruff check . && ruff format --check .
mypy custom_components
pylint custom_components tests
PYTHONPATH=custom_components/ha_sabnzbd:lib/aiosab/tests pylint lib/aiosab/tests

# The 95 % coverage minimum applies to both runs combined.
pytest -c lib/aiosab/pyproject.toml lib/aiosab/tests --cov --cov-report= --cov-fail-under=0
pytest --cov --cov-append
```

- `home-assistant-frontend` is not pinned in `requirements_test.txt`: `script/frontend_requirement.py` prints the
  version that the installed Home Assistant requires, so it always matches.
- Dependabot updates `homeassistant` and `pytest-homeassistant` together in one pull request (group
  `home-assistant` in `.github/dependabot.yml`), because each `pytest-homeassistant` release requires exactly
  its own Home Assistant version.
- CI runs the tests a second time against the minimum Home Assistant version in `hacs.json`, with the
  `pytest-homeassistant` release and the frontend of that version. To run them locally, install these on top of
  `requirements_test.txt`, for example for 2026.12.0:

  ```shell
  uv pip install "homeassistant==2026.12.0" "pytest-homeassistant[bluetooth]==2026.12.0"
  uv pip install "$(python script/frontend_requirement.py)"
  ```

  Raising the minimum in `hacs.json` moves the CI job along.
- Update snapshots with `pytest --snapshot-update` and review the diff.
- There is no `strings.json`: edit `translations/en.json` directly and add every new or changed text to
  `translations/de.json` as well, using the German names of the SABnzbd menus. `tests/test_translations.py`
  checks that both have the same keys and placeholders.
- The queue card, `frontend/sabnzbd-queue-card.js`, is plain JavaScript without dependencies or a build step. It
  uses the `ha-card` and `ha-icon` elements and the theme variables of the frontend. It subscribes to the queue
  and the jobs in post-processing with the websocket command `ha_sabnzbd/queue/subscribe`, not the `get_queue`
  action, because every action call is recorded as an event and a failed one is logged as an error. Keep its
  texts in English and German in `STRINGS`, which `tests/test_card.py` reads as JSON. CI checks its syntax with
  `node --check`.
- hassfest and the Marketplace validation only run in CI. The Marketplace validation is skipped while
  the repository is private.
