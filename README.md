# SABnzbd for Home Assistant

Custom integration for [SABnzbd](https://sabnzbd.org/), the Usenet downloader, distributed through the Home Assistant
Marketplace. It needs SABnzbd 4.0 or newer, on any platform, including the SABnzbd app for Home Assistant.

Use it, for example, to:

- show the download speed and the queue on a dashboard, with its own [card](#queue-card),
- pause downloads or limit their speed while you stream or work,
- get notified when a download is done or failed, or a new release of SABnzbd is out.

It offers the features of the `sabnzbd` integration that ships with Home Assistant Core and more. It uses its own
domain, `ha_sabnzbd`, so it works next to the built-in integration and does not replace it.

## Installation

[![Open your Home Assistant instance and add this repository to the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=fvgarrel&repository=ha-sabnzbd&category=integration)

1. Select the button above, or add `fvgarrel/ha-sabnzbd` with the category **Integration** as a custom repository
   in the Marketplace. Custom repositories need the Marketplace to be connected to GitHub.
2. Install **SABnzbd** and restart Home Assistant.
3. Add the integration:

   [![Open your Home Assistant instance and start setting up SABnzbd.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=ha_sabnzbd)

   Or go to **Settings → Devices & services → Add integration** and pick the **SABnzbd** entry of this
   integration, not the built-in one with the same name.

To install it manually, copy `custom_components/ha_sabnzbd` into the `custom_components` folder of your
configuration instead of steps 1 and 2, and restart Home Assistant.

To switch from the built-in integration, add this one, change your dashboards and automations to its entities, and
then delete the entry of the built-in integration.

## Configuration

| Field | Description |
| --- | --- |
| Host or URL | Host name or IP address with port, such as `nas.local:8080`, or the URL of the web interface. Without `http://` or `https://`, HTTPS is tried first, then HTTP. |
| API key | The API key from **Config → General → Security** in SABnzbd, not the NZB key |
| Verify SSL certificate | Turn it off for a self-signed certificate, which SABnzbd uses by default for HTTPS. |

To change these later, open the entry under **Settings → Devices & services → SABnzbd** and select
**Reconfigure**.

SABnzbd servers in the same network are discovered and only need the API key. SABnzbd in a Docker container with
a bridge network is usually not discovered; add it by its address.

## Entities

| Entity | Description |
| --- | --- |
| Status, Speed (sensors) | State of the downloader and the current download speed |
| Queue, Left to download, Queue count (sensors) | Size of the jobs in the queue, what is left of them, and their number |
| Time left (sensor) | Time until the queue is downloaded at the current speed |
| Daily, Weekly, Monthly and Overall total (sensors) | Downloaded amount; only the overall total is enabled by default |
| Free and Total disk space (sensors) | Disk of the completed and of the temporary download folder |
| Warnings (binary sensor) | On while SABnzbd shows warnings or errors |
| Download (event) | Fires `completed` or `failed` when SABnzbd is done with a job, with its `id`, `name`, `category`, `size` in bytes, `path` and `error` |
| Pause, Resume (buttons) | Pause or resume the downloads |
| Speed limit (number) | Percentage of the maximum line speed; 0 removes the limit |
| Software (update) | Shows a new release of SABnzbd |

## Actions

All actions need the SABnzbd server as `config_entry_id`, which you pick from a list in the action editor.

| Action or field | Description |
| --- | --- |
| **`ha_sabnzbd.get_queue`** | Returns the jobs in the queue with their progress |
| `limit` | Optional. Maximum number of jobs, from the top of the queue; all by default |
| **`ha_sabnzbd.add_nzb`** | Adds an NZB that SABnzbd fetches from a URL, and returns the `id` of the job |
| `url` | The `http` or `https` address of the NZB, which SABnzbd must be able to reach |
| `name` | Optional. Name of the job; by default, it is named after the NZB |
| `category` | Optional. A category of SABnzbd; the default category if it is missing or does not exist |
| `priority` | Optional. `force` (downloads even while paused), `high`, `normal` or `low`; by default, the one of the category |
| **`ha_sabnzbd.pause`** | Pauses the downloads for a time, after which SABnzbd resumes them on its own |
| `duration` | How long to pause, in whole minutes, such as `"00:30:00"` |

`get_queue` returns `status`, `speed`, `size`, `size_left`, `time_left`, `total_jobs` and `jobs`. Each job has `id`,
`name`, `position`, `status`, `priority`, `category`, `labels`, `progress` in percent, `size`, `size_left`,
`time_left` and `added`. Sizes are in bytes, the speed in bytes per second and times left in seconds.

If SABnzbd cannot fetch an added NZB, the action does not fail, but the **Download** event fires with `failed`.

## Queue card

The dashboard card shows the queue with the progress of each job, including the post-processing, and a button to
pause and resume. The integration loads it on its own. Add it with **Add card → SABnzbd queue**, or in YAML:

```yaml
type: custom:sabnzbd-queue-card
# All optional:
config_entry: 01KCKWS9RD5N1J8Y6FJ0R0PA5T # the first SABnzbd by default
title: Downloads # SABnzbd by default
max_jobs: 5 # 1 to 50, 5 by default
```

## Examples

Change the entity IDs, and the ID of the config entry, to yours.

Send a notification for each download:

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
      message: "{{ download.name }} {{ download.error or '' }}"
# Several downloads can finish at the same time.
mode: queued
max: 50
```

Limit the speed to 30 % when your working day starts:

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

Pause the downloads for two hours when you start a movie:

```yaml
triggers:
  - trigger: state
    entity_id: media_player.tv
    to: playing
actions:
  - action: ha_sabnzbd.pause
    data:
      config_entry_id: 01KCKWS9RD5N1J8Y6FJ0R0PA5T
      duration: "02:00:00"
```

## Data updates

The integration polls SABnzbd every 30 seconds, the downloaded totals every minute and the result of SABnzbd's own
release check every hour. While a queue card is visible, it gets the queue every 5 seconds.

## Known limitations

- SABnzbd leaves paused jobs out of the queue size, what is left, the time left and the queue count.
- The speed limit only works if a **Maximum line speed** is set in **Config → General** of SABnzbd.
- After a change of its IP address or host name, a discovered server is offered again. Change the address of the
  existing entry with **Reconfigure** instead.
- Only one of several SABnzbd servers on the same host is discovered. Add the others by their address.
- The **Download** event does not fire for jobs that finish while Home Assistant is not running, nor for
  completed jobs if SABnzbd keeps none in its history (**Config → Switches → History Retention**).
- The update entity needs **Check for New Release** in **Config → General** of SABnzbd, and cannot install a
  release.

## Troubleshooting

| Problem | Solution |
| --- | --- |
| Cannot connect to SABnzbd | Check the address and port in a browser. |
| The SSL certificate of SABnzbd is not valid | Turn off **Verify SSL certificate** for a self-signed certificate. |
| Invalid API key, or this is the NZB key | Copy the **API Key**, not the **NZB Key**, from **Config → General → Security**. |
| SABnzbd does not accept the host name in the URL | Add the host name to `host_whitelist` in **Config → Special**, or use the IP address. |
| SABnzbd denied access because it treats Home Assistant as a system outside the local network | Set **External internet access** in **Config → General → Security** to **Full API**, or add the network of Home Assistant to `local_ranges` in **Config → Special**. |
| The configuration of SABnzbd is locked | Set `config_lock` to `0` in the `sabnzbd.ini`. |
| Unsupported SABnzbd version | Update SABnzbd to 4.0 or newer, then reload the entry. |

For anything else, enable debug logging on the entry, reproduce the problem and open an
[issue](https://github.com/fvgarrel/ha-sabnzbd/issues) with the log and the diagnostics.

## Removal

1. Go to **Settings → Devices & services → SABnzbd**, open the menu (⋮) of the entry and select **Delete**.
2. Remove **SABnzbd** in the Marketplace, or delete `custom_components/ha_sabnzbd` for a manual installation, and
   restart Home Assistant.

## Development

The integration ships its own client for the SABnzbd API, [`aiosab`](lib/aiosab/README.md). Guidelines and the
commands to run the checks are in [AGENTS.md](AGENTS.md).
