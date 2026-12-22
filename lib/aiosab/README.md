# aiosab

Asynchronous, fully typed client for the API of [SABnzbd](https://sabnzbd.org/) 4.0 or newer.

The source lives in `custom_components/ha_sabnzbd/aiosab`, so the Home Assistant integration ships it in its
release. It has no Home Assistant imports and can be published as a standalone package later. The docstrings
describe all calls and models in detail.

```python
import aiohttp
from aiosab import SabnzbdClient


async def main() -> None:
    async with aiohttp.ClientSession() as session:
        client = SabnzbdClient("http://nas.local:8080", "<api key>", session=session)
        await client.initialize()  # checks connection, version and API key
        queue = await client.queue()
        print(client.server_version, queue.status, queue.speed)
        for job in queue.jobs:
            print(job.name, f"{job.percentage} %", job.time_left)
```

## Connection

`SabnzbdClient` takes the URL of the web interface, or only a host such as `nas.local:8080`. For a host,
`initialize()` tries `https` first and then `http`; afterwards, `server_url` holds the URL that worked.

The API key never appears in log messages or errors.

## Calls

| Method | Purpose |
| --- | --- |
| `initialize()`, `version()` | Check the connection, the version and the API key, or only read the version |
| `queue()` | State of the downloader and the jobs, with filters and paging |
| `history()` | Finished jobs and those in post-processing |
| `server_stats()` | Downloaded bytes in total, by period and by server |
| `full_status()`, `release_check_enabled()` | State and setup of SABnzbd, and whether it checks for new releases |
| `pause()`, `resume()` | Pause, optionally for a `timedelta`, and resume |
| `add_url()` | Add an NZB from a URL |
| `set_speed_limit()` | Limit the speed to a percentage of the maximum line speed |

## Models

The models convert the texts of SABnzbd: sizes are `int` bytes, speeds bytes per second, durations `timedelta`,
times aware `datetime` objects, and statuses and priorities enums. Unknown fields are ignored, and enum values of
newer versions become `UNKNOWN`.

Some quirks of SABnzbd stay visible:

- `Queue.size`, `size_left` and `time_left` leave out paused jobs.
- A job in the history is only done once `active` is `False`, even if it has its final status before.
- `HistoryJob.name` contains the URL of an NZB that could not be fetched, which can have an API key.

## Errors

All errors derive from `SabnzbdError`, with the HTTP `status` and the reason of the server in `detail`.

| Error | Cause |
| --- | --- |
| `SabnzbdConnectionError` | The server cannot be reached, did not answer in time or has an invalid certificate |
| `SabnzbdAuthenticationError` | Wrong or missing API key, or the NZB key |
| `SabnzbdForbiddenError` | SABnzbd denied access for another reason, see `reason` |
| `SabnzbdUnsupportedVersionError` | SABnzbd is older than 4.0 |
| `SabnzbdApiError` | SABnzbd refused the call |
| `SabnzbdResponseError` | Any other HTTP error or an unexpected response |

## Tests

The tests run against a local server that answers like SABnzbd:

```shell
pytest -c lib/aiosab/pyproject.toml lib/aiosab/tests
```
