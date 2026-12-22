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
| `history(limit=, statuses=, last_update=)` | `history` | `History`: the finished jobs and those in post-processing, or `None` if nothing changed since `last_update` |
| `server_stats()` | `server_stats` | `ServerStats`: downloaded bytes in total, this month, week and day, by server |
| `full_status(dashboard=False)` | `fullstatus` | `FullStatus`: the state and setup of SABnzbd, such as its news servers, the messages of the status window and a newer release it found. The dashboard (public addresses, DNS check) only with `dashboard=True`, since SABnzbd looks them up on the internet |
| `release_check_enabled()` | `get_config` `misc` `check_new_rel` | Whether SABnzbd checks for new releases (Config → General → Check for New Release) |
| `pause()`, `pause(timedelta(minutes=30))` | `pause`, `config` `set_pause` | Pauses the downloader, with a duration it resumes after it |
| `resume()` | `resume` | Resumes the downloader, also during a timed pause |
| `add_url("https://example.com/file.nzb", name=, category=, priority=)` | `addurl` | Adds an NZB that SABnzbd fetches from the URL and returns the ID of the job |
| `set_speed_limit(50)` | `config` `speedlimit` | Limits the speed to a percentage of the maximum line speed set in SABnzbd; `0` removes the limit |

The API key is sent as the `apikey` parameter, as SABnzbd expects it. It never appears in log messages or in
the messages of the errors the client raises. `version` and `auth` are called without it. The client does not
follow redirects, so the key is not sent to another server.

The message of the error for an unexpected response names the field, but not its value, since jobs have passwords
and the URLs of their NZB files.

## Models

| Model | Content |
| --- | --- |
| `Queue` | The state of the downloader, its totals, the disks, quota and article cache, and the jobs (`QueueJob`) |
| `QueueJob` | A job: status, priority, category, script, post-processing, password, labels, sizes, progress, time left, Direct Unpack, average age of the articles and when it was added |
| `History` | The jobs in the history (`HistoryJob`), and `last_update`, the number to ask for changes with |
| `HistoryJob` | A finished job or one in post-processing: status, what the post-processing is doing, category, script, sizes, durations, folders, the error of a failed job and what SABnzbd did in each stage (`HistoryStage`) |
| `ServerStats` | Downloaded bytes in total, this month, week and day, and by server (`ServerStatistics`) with bytes and tried and failed articles by day |
| `FullStatus` | The fields of `StatusHeader` that it shares with `Queue`, plus uptime, language, folders, log files, orphaned folders, the messages of the status window (`StatusWarning`), the last performance test, the news servers (`ServerStatus` with their busy connections, `ServerConnection`) and the dashboard |

`Queue` and `FullStatus` share the fields of `StatusHeader`. The models hold every field that SABnzbd 4.0 to 5.2
send, with these exceptions:

- texts that only format a number the model already has, such as `size` `"6.3 GB"` next to `mb`,
- the totals in `history`, which are such texts too and exact in `ServerStats`, and `downloaded` of its jobs, which
  is the same as `bytes`,
- fields of the history that only SABnzbd 4 sends and that have no use for a client, such as `completeness`,
- the API key that SABnzbd 4 sends in `fullstatus`.

SABnzbd sends most numbers as text and sizes in MiB or GiB. The models convert them:

- Sizes are `int` bytes, speeds `int` bytes per second. The quota, the article cache and the speed of a server
  only exist as texts for display, such as `"123.4 GB"`, so their bytes are as precise as SABnzbd rounds them.
- Durations, such as `time_left`, and ages, such as `average_age` and `uptime`, are `timedelta`; `time_added`
  is an aware `datetime` in UTC, or `None` for jobs that SABnzbd saved without it, before 4.5.3.
- Statuses, priorities, post-processing options and message levels are enums (`DownloaderStatus`, `JobStatus`,
  `HistoryStatus`, `JobPriority`, `PostProcessing`, `WarningLevel`). Values of newer SABnzbd versions become `UNKNOWN` instead
  of breaking the parsing.
- A job without category or script has `None`, where SABnzbd sends the text `"None"`, or `"*"` for the
  default category. Empty texts, such as a job without password, are `None` as well.
- Flags that SABnzbd sends as `1` and `0` are `bool`.
- Names that changed between versions are read under both: the help URL (`helpuri` in 4.0) and the failed
  articles (`articles_success` in SABnzbd 4). SABnzbd 4.0 sends the warning of a server instead of its number of
  connections; it becomes `warning`, with 0 connections.
- Passwords and the URLs of NZB files, which can have the API key of an indexer, are left out of `repr()`, so they
  do not end up in logs.
- Fields that newer versions add are ignored. Missing fields or values of the wrong type raise
  `SabnzbdResponseError`.

Some quirks of SABnzbd stay visible:

- `Queue.size`, `size_left` and `time_left` leave out paused jobs, and `Queue.pending_jobs` counts the jobs
  that are not paused.
- A job in the history has its final status shortly before its post-processing ends. It is done once `active` is
  `False` too.
- `HistoryJob.name` of a job whose NZB could not be fetched (`url_fetch`) contains the URL.
- SABnzbd 4.0 ignores `statuses` in `history()`.
- `Queue.matched_jobs` only reflects `search` and `nzo_ids`. The other filters change the jobs returned, but
  not this number.

## Errors

All errors derive from `SabnzbdError`, which has the HTTP `status` and the reason of the server in `detail`.

| Error | Cause |
| --- | --- |
| `SabnzbdConnectionError` | The server cannot be reached; `SabnzbdTimeoutError` if it did not answer in time, `SabnzbdCertificateError` if its certificate is not valid |
| `SabnzbdAuthenticationError` | Wrong or missing API key; `SabnzbdNzbKeyError` if the NZB key was given |
| `SabnzbdForbiddenError` | SABnzbd denied access for another reason; `reason` is an `AccessDenial`: `EXTERNAL_ACCESS` (the option "External internet access"), `HOSTNAME` (the hostname check) or `UNKNOWN`. Also raised with status 401 for a proxy that asks for HTTP authentication |
| `SabnzbdUnsupportedVersionError` | SABnzbd is older than 4.0; `version` holds its version |
| `SabnzbdApiError` | SABnzbd refused the call and said why in `detail`; `SabnzbdConfigLockedError` if the option `config_lock` forbids changes. `SabnzbdNzbRejectedError` has no `detail`, since SABnzbd gives no reason when it does not add an NZB |
| `SabnzbdResponseError` | Any other HTTP error, a redirect or an unexpected response |

SABnzbd only says why it denies a request with HTTP 403 if the option "API warnings" is enabled, which is the
default. For a denial without a reason, the client asks the `auth` mode whether the key is right, so a wrong
API key still raises `SabnzbdAuthenticationError`. Otherwise the reason is `UNKNOWN`.

## Tests

The tests run the client against a local aiohttp server that answers like SABnzbd, including its key checks.
The fixtures in `tests/fixtures` follow the responses of SABnzbd 5.2 and 4.0.

```shell
pytest -c lib/aiosab/pyproject.toml lib/aiosab/tests
```
