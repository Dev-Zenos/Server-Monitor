# Server Monitor

Server Monitor has two independent Python programs. [SysInfo.py](SysInfo.py) serves host metrics over HTTP and WebSocket. [Repository Observer.py](Repository%20Observer.py) polls local Git checkouts and restarts their systemd services after updates.

## Setup

Run the commands below from the repository root. Use Python 3.11 or newer for this setup.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

The requirements file contains Rich, which both programs use. Install the additional packages for the program you want to run.

## System metrics

```sh
python -m pip install fastapi psutil 'uvicorn[standard]'
mkdir -p Logs
python -m uvicorn SysInfo:app --host 127.0.0.1 --port 8000
```

In a second terminal, fetch the latest sample.

```sh
curl http://127.0.0.1:8000/stats
```

Each sample includes CPU usage per core, RAM and swap usage, disk usage for `/`, disk and network I/O counters, uptime in seconds, and a Unix timestamp. The server appends each sample to `Logs/system_stats.jsonl`.

`GET /stats` returns the cached sample. For live updates, connect to `ws://127.0.0.1:8000/ws/stats`. The sampling interval drops from 30 seconds to 10 seconds while a client is connected. The first message arrives on the next sample.

The API also exposes crawl controls without authentication. Keep it on localhost unless you have access controls in place.

## Repository observer

The observer runs `git pull` in each configured checkout. Use a trusted repository with an upstream branch and credentials that work without a prompt. The account running the observer also needs permission to run `sudo systemctl restart` for the configured service.

**Before starting**, replace the existing entry in [main_config.json](main_config.json). The interactive setup appends a new entry and immediately starts every configured observer. To start with an empty list, set the file contents to the following.

```json
{
  "observers": []
}
```

For Python projects, install `pipreqs` with `python -m pip install pipreqs`. The observer scans imports and runs `pip install` when the generated requirements change or the cache is missing. Check that `pip` on the observer's PATH points to the environment your service uses.

For Node.js projects, make sure `npm` is on PATH. The observer runs `npm install` when `node_modules` is missing or the pull output mentions `package.json` or `package-lock.json`.

Run the interactive setup to add a checkout.

```sh
python "Repository Observer.py"
```

Enter the checkout's absolute path, systemd service name, polling interval in seconds (default 60), optional command prefix, and environment (`python` or `nodejs`). The prefix applies to Git and package commands. Service restarts always use `sudo systemctl restart`.

To run the saved configuration without adding another entry, pass `false`.

```sh
python "Repository Observer.py" false
```

Each observer needs a unique `observerId` and `repoPath`. The first check runs immediately. If a pull or dependency installation fails, the observer skips the restart and tries again at the next interval.

## Optional web crawler

The API runs [crawl.sh](Browsertrick-Crawler/crawl.sh) through `/usr/local/bin/crawl`. The script uses Docker to run Browsertrix, uploads the resulting WACZ file, then deletes the local WACZ and archive directory after a successful upload.

Before installing the script, adjust `TARGET_DIR`, review the browser profile, and configure your own upload destination. Remove the embedded token and load a new credential at runtime. The API account needs access to Docker, `flock`, `curl`, and a writable `/var/lock/crawl-script` directory.

```sh
sudo install -m 755 Browsertrick-Crawler/crawl.sh /usr/local/bin/crawl
```

| Request | Result |
| --- | --- |
| `POST /web-crawl/` | Queues a crawl and returns a job ID. Pass `url`, `collection_name`, and optional `depth` (default 0) as query parameters. |
| `GET /crawl-status/{job_id}` | Returns the status and any recorded output or error for one job. |
| `GET /crawl-status/` | Lists all jobs in the current API process. |

The script runs one crawl at a time. Job records live in memory and disappear when the API restarts.
