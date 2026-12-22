# SABnzbd for Home Assistant

Custom integration for [SABnzbd](https://sabnzbd.org/), the Usenet downloader, distributed through the Home Assistant
Marketplace. It shows the state, speed and queue of SABnzbd and the amount downloaded, lets you pause and
resume downloads and limit their speed, tells you when a download is done or failed and when a new release of
SABnzbd is out, and has an action that returns the jobs in the queue with their progress. A dashboard card
shows the queue with the progress of each job. It needs SABnzbd 4.0 or newer.

It offers the features of the `sabnzbd` integration that ships with Home Assistant Core, plus the [queue
action](#action-get-queue), actions to [add an NZB](#action-add-nzb) and to [pause for a
time](#action-pause-for-a-time), the [queue card](#queue-card), a [download event](#download-event), an update
entity, discovery and the Platinum tier of the Integration Quality Scale. It uses its own domain, `ha_sabnzbd`,
so it works next to the built-in integration and does not replace it.

Use it, for example, to:

- show the download speed, what is left and the progress of the current download on a dashboard,
- pause downloads while you stream or game, and resume them at night,
- limit the speed during working hours,
- get notified when a download is done or failed, the queue is empty, SABnzbd shows warnings or a new release of
  SABnzbd is out.

## Installation

### Marketplace

[![Open your Home Assistant instance and add this repository to the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=fvgarrel&repository=ha-sabnzbd&category=integration)

1. Select the button above to open this repository in the Marketplace of your Home Assistant instance.
   Without the button: open the Marketplace and add `fvgarrel/ha-sabnzbd` as a custom repository
   with the category **Integration**. Custom repositories need the Marketplace to be connected to GitHub.
2. Install **SABnzbd**.
3. Restart Home Assistant.
4. Add the integration:

   [![Open your Home Assistant instance and start setting up SABnzbd.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=ha_sabnzbd)

   Or go to **Settings → Devices & services → Add integration** and pick **SABnzbd**. Make sure to pick the
   entry of this integration, not the built-in one with the same name.

### Manual

Copy `custom_components/ha_sabnzbd` into the `custom_components` folder of your Home Assistant
configuration and restart Home Assistant.

### Switching from the built-in integration

Both integrations can run at the same time, but they create separate entities with other entity IDs.
Add this integration, change your dashboards and automations to its entities, and then delete the entry of
the built-in integration.

## Configuration

| Field | Description |
| --- | --- |
| Host or URL | Host name or IP address with port, such as `nas.local:8080`, or the URL of the web interface, such as `https://nas.local:9090` or `http://nas.local:8080/sabnzbd`. Without `http://` or `https://`, HTTPS is tried first and HTTP if the server cannot be reached with HTTPS; the URL that works is saved. |
| API key | The API key from **Config → General → Security** in SABnzbd. The NZB key on the same page does not work. |
| Verify SSL certificate | Turn it off if SABnzbd uses HTTPS with a self-signed certificate, which is its default for HTTPS. |

Each SABnzbd server can be added once; a server with the same URL or API key is rejected. To change the URL,
the API key or the certificate check later, open
the entry under **Settings → Devices & services → SABnzbd** and select **Reconfigure**. If SABnzbd rejects the
API key, for example after you generated a new one, Home Assistant asks for the new key.

### Discovery

SABnzbd announces itself in the local network with SSDP, and Home Assistant shows it under
**Settings → Devices & services → Discovered**, where you only enter the API key. This needs the
`enable_broadcast` option of SABnzbd (**Config → Specials**, on by default) and SABnzbd in the same network
as Home Assistant. SABnzbd in a Docker container with a bridge network is usually not discovered; add it by
its address then.

When a discovered server announces another port or switches between HTTP and HTTPS, the integration checks
the saved API key at the new address and updates the entry.

## Entities

All entities belong to one device per server.

| Entity | Description |
| --- | --- |
| Status (sensor) | `idle`, `paused` or `downloading` |
| Speed (sensor) | Current download speed |
| Queue (sensor) | Size of the jobs in the queue |
| Left to download (sensor) | What is left to download of the jobs in the queue |
| Time left (sensor) | Time until the queue is downloaded at the current speed. Unknown while nothing is downloading but jobs are left, such as while SABnzbd is paused |
| Queue count (sensor) | Number of jobs in the queue |
| Free disk space, Total disk space (diagnostic sensors) | Space of the disk with the completed download folder, where SABnzbd moves finished downloads |
| Free disk space (temporary folder), Total disk space (temporary folder) (diagnostic sensors) | Space of the disk with the temporary download folder, where SABnzbd keeps incomplete downloads. The same values as for the completed folder when both folders are on one disk |
| Daily total, Weekly total, Monthly total (sensors, disabled by default) | Downloaded since the start of the day, week and month |
| Overall total (sensor) | Downloaded in total |
| Warnings (diagnostic binary sensor) | On while SABnzbd shows warnings or errors in its status window |
| Download (event) | Fires when a download is done or failed, see [Download event](#download-event) |
| Pause, Resume (buttons) | Pause or resume the downloader |
| Speed limit (number) | Speed limit in percent of the maximum line speed; 0 removes the limit |
| Software (update) | On when SABnzbd found a newer release, with a link to it |

Sizes and speeds are shown in GiB and MiB/s, the binary units that SABnzbd uses. You can change the unit of
each sensor in its settings.

## Download event

The event entity **Download** fires once for each job that SABnzbd is done with, after its post-processing. The
event type is `completed` or `failed`, and the attributes describe the job:

| Attribute | Description |
| --- | --- |
| `id` | The ID of the job, the same as in the [queue action](#action-get-queue) and the response of [Add NZB](#action-add-nzb) |
| `name` | The name of the job |
| `category` | Its category, missing (`null`) for the default category |
| `size` | The downloaded size in bytes |
| `path` | The folder or file with the download, or with what is left of a failed one, as SABnzbd sees it. Missing (`null`) if there is none |
| `error` | Why the job failed, in the language of SABnzbd. Missing (`null`) for a completed job |

A job also fails if SABnzbd cannot fetch its NZB file from a URL. Its name can contain that URL, which often has
the API key of the indexer, so the integration replaces the URL with `…`.

### Example: notification for each download

```yaml
triggers:
  - trigger: event.received
    target:
      entity_id: event.sabnzbd_nas_local_8080_download
    options:
      event_type:
        - completed
        - failed
actions:
  - variables:
      download: "{{ trigger.to_state.attributes }}"
  - action: notify.notify
    data:
      title: "Download {{ download.event_type }}"
      message: >-
        {{ download.name }}
        {{ download.error or '(%.2f GiB)' | format(download.size / 1024**3) }}
# Several downloads can finish at the same time.
mode: queued
max: 50
```

## Action: Get queue

`ha_sabnzbd.get_queue` returns the jobs in the queue with their progress, which the entities leave out.

| Field | Description |
| --- | --- |
| `config_entry_id` | The SABnzbd server. In the action editor, pick it from the list. |
| `limit` | Optional. Maximum number of jobs to return, from the top of the queue. Without it, all jobs are returned. |

Sizes are in bytes, the speed in bytes per second and durations in seconds. The job statuses are
`downloading`, `queued`, `paused`, `fetching` (extra repair files), `grabbing` (fetching the NZB file),
`checking` and `propagating`. While the downloader runs, SABnzbd reports every job that is not paused as
`downloading`; `queued` only appears while the downloader is paused. The priorities are `force`, `repair`,
`high`, `normal` and `low`. Values of a newer SABnzbd version are `unknown`.

```yaml
action: ha_sabnzbd.get_queue
data:
  config_entry_id: 01KCKWS9RD5N1J8Y6FJ0R0PA5T
  limit: 2
response_variable: queue
```

```yaml
status: downloading
speed: 9061366
size: 6803286917
size_left: 3213413581
time_left: 346
total_jobs: 3
jobs:
  - id: SABnzbd_nzo_kyt1f0
    name: Ubuntu.24.04.Desktop.amd64
    position: 0
    status: downloading
    priority: normal
    category: software
    labels: []
    progress: 59
    size: 6012660613
    size_left: 2422787277
    time_left: 261
    added: "2026-12-16T19:00:00+00:00"
  - id: SABnzbd_nzo_p86tgx
    name: Debian.13.Netinstall.amd64
    position: 1
    status: downloading
    priority: high
    category: null
    labels:
      - DUPLICATE
    progress: 0
    size: 790626304
    size_left: 790626304
    time_left: 346
    added: "2026-12-16T20:00:00+00:00"
```

`time_left` of a job counts until the job is done, so it includes the jobs before it. `total_jobs` counts
all jobs, also when `limit` returns fewer. `added` is missing (`null`) before SABnzbd 4.5.3.

### Example: progress of the current download

A template sensor that asks for the first job every minute:

```yaml
template:
  - triggers:
      - trigger: time_pattern
        minutes: /1
    actions:
      - action: ha_sabnzbd.get_queue
        data:
          config_entry_id: 01KCKWS9RD5N1J8Y6FJ0R0PA5T
          limit: 1
        response_variable: queue
    sensor:
      - name: SABnzbd current download
        unique_id: sabnzbd_current_download
        unit_of_measurement: "%"
        state: "{{ queue.jobs[0].progress if queue.jobs else 0 }}"
        attributes:
          job: "{{ queue.jobs[0].name if queue.jobs else none }}"
          minutes_left: "{{ (queue.jobs[0].time_left / 60) | round if queue.jobs else 0 }}"
```

### Example: list the queue in a notification

```yaml
sequence:
  - action: ha_sabnzbd.get_queue
    data:
      config_entry_id: 01KCKWS9RD5N1J8Y6FJ0R0PA5T
    response_variable: queue
  - action: notify.notify
    data:
      title: "SABnzbd: {{ queue.total_jobs }} jobs"
      message: >-
        {% for job in queue.jobs %}
        {{ job.name }}: {{ job.progress }} %, {{ (job.size_left / 1024**3) | round(2) }} GiB left
        {% endfor %}
```

### Example: limit the speed during working hours

```yaml
triggers:
  - trigger: time
    at: "08:00:00"
actions:
  - action: number.set_value
    target:
      entity_id: number.sabnzbd_nas_local_8080_speed_limit
    data:
      value: 30
```

## Action: Add NZB

`ha_sabnzbd.add_nzb` adds an NZB to the queue. SABnzbd fetches it from the URL itself.

| Field | Description |
| --- | --- |
| `config_entry_id` | The SABnzbd server. In the action editor, pick it from the list. |
| `url` | The `http` or `https` address of the NZB. SABnzbd must be able to reach it. |
| `name` | Optional. Name of the job. Without it, the job is named after the NZB. |
| `category` | Optional. Name of a category of SABnzbd. Without it, or if it does not exist, the default category is used. |
| `priority` | Optional. `force`, `high`, `normal` or `low`. Without it, the priority of the category is used. Jobs with `force` download even while SABnzbd is paused. |

```yaml
action: ha_sabnzbd.add_nzb
data:
  config_entry_id: 01KCKWS9RD5N1J8Y6FJ0R0PA5T
  url: https://example.com/ubuntu.nzb
  category: software
  priority: high
response_variable: added
```

The response has the ID of the job in `id`, the same as in the [queue action](#action-get-queue). SABnzbd
fetches the NZB after the action is done, so a URL that does not work is not an error of the action, but a
failed job in the history of SABnzbd, for which the [download event](#download-event) fires. The action fails if
SABnzbd does not add the NZB at all, for example because it is set to discard duplicates.

## Action: Pause for a time

`ha_sabnzbd.pause` pauses the downloads for a while, and SABnzbd resumes them on its own afterwards, even if Home
Assistant is not running then. To pause without an end, use the **Pause** button. The **Resume** button also ends
a pause for a time early, and running the action again starts the time anew.

| Field | Description |
| --- | --- |
| `config_entry_id` | The SABnzbd server. In the action editor, pick it from the list. |
| `duration` | How long to pause, in whole minutes, at least one. |

```yaml
action: ha_sabnzbd.pause
data:
  config_entry_id: 01KCKWS9RD5N1J8Y6FJ0R0PA5T
  duration:
    minutes: 30
```

## Queue card

The integration brings a dashboard card that shows the queue: the state and speed of SABnzbd, the progress of
the whole queue and of each job, with what is downloaded, the size, the category and the time left. Jobs that
are downloaded stay at the top of the list until their post-processing is done, with its current step: checking,
repairing, unpacking, moving or running your script. A button pauses or resumes SABnzbd. The card follows the
light and dark theme of Home Assistant and speaks English and German.

The integration loads the card in the frontend, so no dashboard resource is needed. Add it with
**Add card** and search for **SABnzbd queue**, or in YAML:

```yaml
type: custom:sabnzbd-queue-card
# Optional: the SABnzbd entry. Without it, the card shows the first SABnzbd.
config_entry: 01KCKWS9RD5N1J8Y6FJ0R0PA5T
# Optional: the title, SABnzbd by default.
title: Downloads
# Optional: the most jobs shown, with those in post-processing, from 1 to 50, 5 by default.
max_jobs: 5
```

If there are more jobs, a button such as **Show 13 more** folds out the whole queue, up to 200 jobs, in a
list that scrolls inside the card. **Show less** folds it in again.

While it is visible, the card subscribes to the queue over the websocket API of Home Assistant, which sends it
every 5 seconds. All open cards of a SABnzbd server share its requests. Unlike the
[queue action](#action-get-queue), this writes no events to the database and no errors to the log while SABnzbd
is not available. The pause button uses the pause and resume buttons of the integration, so it is hidden if they
are disabled.

## Data updates

The integration polls SABnzbd: the state, speed, queue and disk space every 30 seconds, the finished jobs for
the [download event](#download-event) every 30 seconds too, and the downloaded totals every minute. The buttons,
the speed limit and the actions that pause or add an NZB update the entities right after they are used. The
queue action always asks SABnzbd, so it returns the current queue. While a [queue card](#queue-card) is visible,
the integration also gets the queue and the jobs in post-processing every 5 seconds for it.

SABnzbd checks for new releases itself, ten minutes after it starts and then once a day. The update entity
reads the result every hour, and right away once SABnzbd runs another version.

While SABnzbd cannot be reached, its entities are unavailable, and the log notes when it is reachable again.

## Supported versions

SABnzbd 4.0 or newer, on any platform, including the SABnzbd app for Home Assistant. Older versions are
rejected during setup, and a configured server that is downgraded raises a repair issue.

## Known limitations

- SABnzbd leaves paused jobs out of the queue size, what is left, the time left and the queue count. The
  queue action returns them with their own sizes.
- The speed limit is a percentage of the **Maximum line speed** in **Config → General** of SABnzbd. Without a
  maximum line speed, SABnzbd ignores the limit and shows a warning.
- SABnzbd announces no stable ID: the ID in its SSDP announcement changes with its host name and IP
  address. After an address change, a discovered server is offered again, and the existing entry needs the
  new address through **Reconfigure**. A fixed IP address or a host name avoids this.
- Several SABnzbd servers on the same host announce the same ID, so only one of them is discovered. Add the
  others by their address.
- The update entity needs **Check for New Release** in **Config → General** of SABnzbd, which is on by
  default; without it, the latest version is unknown. With the option set to test releases too, the entity
  also offers beta and release candidate versions. It cannot install a release, since SABnzbd is updated
  outside of it, for example with a new container image or the app.
- The [download event](#download-event) comes up to 30 seconds after the job is done. Jobs that finish while
  Home Assistant is not running or the entry is not loaded do not fire it. After a lost connection, it fires
  for the jobs that finished in the meantime, up to the 50 newest.
- The download event reads the history of SABnzbd. If SABnzbd is set to keep no completed jobs in its history
  (**Config → Switches → History Retention**), only failed jobs fire it.
- The integration adds NZB files only by URL, not as an upload, and does not show the history of SABnzbd.

## Troubleshooting

| Problem | Solution |
| --- | --- |
| Cannot connect | Check the address and port in a browser. SABnzbd answers at the root of its port, so a path is only needed behind a reverse proxy that serves it below one, such as `/sabnzbd`. |
| Invalid SSL certificate | For HTTPS with a self-signed certificate, which is the default of SABnzbd, turn off **Verify SSL certificate**. |
| Invalid API key | Copy the **API Key**, not the **NZB Key**, from **Config → General → Security**. |
| Access denied: hostname verification failed | SABnzbd only accepts its own host names. Add the host name you use to `host_whitelist` in **Config → Specials**, or use the IP address. |
| Access denied: external internet access | SABnzbd treats Home Assistant as outside the local network. Allow **Full API** under **External internet access** in **Config → General**, or add the network of Home Assistant to `local_ranges` in **Config → Specials**. |
| Configuration locked | SABnzbd refuses to set the speed limit or to pause for a time while the option `config_lock` in its `sabnzbd.ini` is on. |
| Repair: unsupported SABnzbd version | Update SABnzbd to 4.0 or newer, then reload the entry. |

SABnzbd only gives the reason for a denied request while `api_warnings` in **Config → Specials** is on, which
is the default.

For more details, enable debug logging on the entry under **Settings → Devices & services → SABnzbd**, reproduce
the problem and disable it again to download the log. The diagnostics of the entry hold the state of SABnzbd
without the names of jobs and news servers.

## Removal

1. Go to **Settings → Devices & services → SABnzbd**, open the menu (⋮) of the entry and select **Delete**.
2. Remove **SABnzbd** in the Marketplace, or delete `custom_components/ha_sabnzbd` for a manual
   installation, and restart Home Assistant.

## Development

The integration ships its own client for the SABnzbd API, `aiosab`, in `custom_components/ha_sabnzbd/aiosab`.
Its packaging, documentation and tests are in [`lib/aiosab`](lib/aiosab/README.md).

```shell
uv venv -p 3.14 .venv
uv pip install -p .venv -r requirements_test.txt
.venv/bin/pytest -c lib/aiosab/pyproject.toml lib/aiosab/tests --cov --cov-report= --cov-fail-under=0
.venv/bin/pytest --cov --cov-append   # fails below 95 % coverage
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/mypy custom_components
.venv/bin/pylint custom_components tests
PYTHONPATH=custom_components/ha_sabnzbd:lib/aiosab/tests .venv/bin/pylint lib/aiosab/tests
```

## Continuous integration

- **Validate**: hassfest and the Marketplace repository validation, on every PR, on `main` and nightly.
- **CI**: Ruff, mypy (strict) and pylint with the configuration of Home Assistant Core, and pytest with a
  coverage minimum of 95 %.
- **Release**: publishing a GitHub release with a tag like `v0.1.0` writes that version into the
  `manifest.json` inside `ha_sabnzbd.zip` and attaches the zip to the release. The Marketplace
  installs this zip. In the repository, `version` in `manifest.json` stays at the placeholder `0.0.0`
  and is never bumped by hand.
