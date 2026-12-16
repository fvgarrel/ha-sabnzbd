# aiosab

Asynchronous, fully typed client for the API of [SABnzbd](https://sabnzbd.org/).

The source lives in `custom_components/ha_sabnzbd/aiosab`, so the Home Assistant integration ships it in its
release. It has no Home Assistant imports and can be published as a standalone package later.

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

## Server URL

`SabnzbdClient` takes the URL of the web interface of SABnzbd, for example `http://nas.local:8080` or, behind a
reverse proxy, `https://example.com/sabnzbd`. A URL ending with `/api` works too. The API is always
`<url>/api`.

Without a scheme, such as `nas.local:8080`, `initialize()` tries `https` first and `http` only if the server
cannot be reached with `https`. If the server answers with `https`, even with an error, `http` is not tried.
After a successful `initialize()`, `base_url` and `server_url` hold the URL that worked.

## Calls

| Method | Mode of the API | Returns |
| --- | --- | --- |
| `initialize()` | `version`, `auth` | Checks that SABnzbd is 4.0 or newer and that the key is the API key, then sets `server_version` |
| `version()` | `version` | The version of SABnzbd; needs no API key |
| `queue(start=, limit=, search=, categories=, priorities=, statuses=, nzo_ids=)` | `queue` | `Queue`: the state of the downloader and the jobs |
| `server_stats()` | `server_stats` | `ServerStats`: downloaded bytes in total, this month, week and day, by server |
| `pause()`, `pause(timedelta(minutes=30))` | `pause`, `config` `set_pause` | Pauses the downloader, with a duration it resumes after it |
| `resume()` | `resume` | Resumes the downloader, also during a timed pause |
| `set_speed_limit(50)` | `config` `speedlimit` | Limits the speed to a percentage of the maximum line speed set in SABnzbd; `0` removes the limit |

The API key is sent as the `apikey` parameter, as SABnzbd expects it. It never appears in log messages or in
the messages of the errors the client raises. `version` and `auth` are called without it. The client does not
follow redirects, so the key is not sent to another server.

## Models

SABnzbd sends most numbers as text and sizes in MiB or GiB. The models convert them:

- Sizes are `int` bytes, speeds `int` bytes per second.
- Durations, such as `time_left`, are `timedelta`; `time_added` is an aware `datetime` in UTC.
- Statuses and priorities are enums (`DownloaderStatus`, `JobStatus`, `JobPriority`). Values of newer SABnzbd
  versions become `UNKNOWN` instead of breaking the parsing.
- A job without category or script has `None`, where SABnzbd sends the text `"None"`.
- Fields that newer versions add are ignored. Missing fields or values of the wrong type raise
  `SabnzbdResponseError`.

Some quirks of SABnzbd stay visible:

- `Queue.size`, `size_left` and `time_left` leave out paused jobs, and `Queue.pending_jobs` counts the jobs
  that are not paused.
- `Queue.matched_jobs` only reflects `search` and `nzo_ids`. The other filters change the jobs returned, but
  not this number.

## Errors

All errors derive from `SabnzbdError`, which has the HTTP `status` and the reason of the server in `detail`.

| Error | Cause |
| --- | --- |
| `SabnzbdConnectionError` | The server cannot be reached; `SabnzbdTimeoutError` if it did not answer in time |
| `SabnzbdAuthenticationError` | Wrong or missing API key; `SabnzbdNzbKeyError` if the NZB key was given |
| `SabnzbdForbiddenError` | SABnzbd denied access for another reason, for example "External internet access", the hostname check or a locked configuration |
| `SabnzbdUnsupportedVersionError` | SABnzbd is older than 4.0 |
| `SabnzbdApiError` | SABnzbd refused the call and said why, for example `Configuration locked` |
| `SabnzbdResponseError` | Any other HTTP error, a redirect or an unexpected response |

SABnzbd only says why it denies a request with HTTP 403 if the option "API warnings" is enabled, which is the
default. Without it, a wrong API key raises `SabnzbdForbiddenError` instead of `SabnzbdAuthenticationError`.
`initialize()` always detects a wrong key, since it asks the `auth` mode.

## Tests

The tests run the client against a local aiohttp server that answers like SABnzbd, including its key checks.
The fixtures in `tests/fixtures` follow the responses of SABnzbd 5.2 and 4.0.

```shell
pytest -c lib/aiosab/pyproject.toml lib/aiosab/tests
```
