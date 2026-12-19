# Linux Server Automation using Python and Bash

A lightweight, zero-dependency foundation project for monitoring Linux server health and automating routine sysadmin tasks using **Python 3** (standard library only) and **Bash**, complete with a live **GitHub Pages** monitoring dashboard updated automatically by GitHub Actions.

**Live Dashboard:** https://soumyaverma9918-dotcom.github.io/linux-server-automation/

> **Why zero external dependencies?** You can drop this project onto any Linux server or VM with Python 3 and Bash installed—no `pip install` or virtual environment required.

---

## Features

### Python Server Health Monitor (`python/server_health.py`)
- **System info**: hostname, OS/kernel, architecture, CPU cores, uptime, and load average.
- **CPU monitoring**: reads Linux `/proc/stat` over a configurable sampling interval (with a Windows CIM fallback so you can test locally).
- **Memory monitoring**: reads Linux `/proc/meminfo` (`MemTotal`, `MemAvailable`, with fallback to `MemFree + Buffers + Cached`).
- **Disk space monitoring**: checks configured mount points using `shutil.disk_usage`.
- **System log inspection**: scans trailing lines of `/var/log/syslog`, `/var/log/auth.log`, `/var/log/messages` (or a custom `--log-file`) for error/warning keywords (`ERROR`, `CRITICAL`, `FAILED`, `Failed password`, `Out of memory`, `Segfault`, `WARNING`), falling back to `journalctl` on Linux if no log file is readable.
- **Configurable thresholds & exit codes**: driven by `config/thresholds.json`, returning standard monitoring exit codes:
  - `0` — `OK`
  - `1` — `WARNING`
  - `2` — `CRITICAL`
- **Output formats**: human-readable plain text or structured `--json`, optionally written to `--output`.

### Bash Automation Scripts (`bash/`)
| Script | Purpose |
| --- | --- |
| `bash/run_health_check.sh` | Runs `server_health.py`, saves timestamped `.txt` and `.json` reports, prints the status summary, and prunes old reports beyond `--keep`. |
| `bash/cleanup_logs.sh` | Compresses `.log` files older than N days with `gzip` and deletes `.gz` archives older than M days (supports `--dry-run`). |
| `bash/backup_configs.sh` | Creates timestamped `.tar.gz` backups with SHA-256 checksums and retains only the latest N archives (supports `--dry-run`). |
| `bash/setup_cron.sh` | Prints (`--print`, default) or installs (`--install`) crontab entries for automated scheduling. |

---

## Project Structure

```text
linux-server-automation/
├── .gitattributes              # Enforces LF line endings for scripts
├── .gitignore
├── README.md
├── config/
│   └── thresholds.json         # Warning/critical thresholds and log paths
├── python/
│   └── server_health.py        # Zero-dependency health monitor
├── bash/
│   ├── run_health_check.sh     # Orchestrates health check & report rotation
│   ├── cleanup_logs.sh         # Log compression & retention cleanup
│   ├── backup_configs.sh       # Timestamped backup archives + checksums
│   └── setup_cron.sh           # Cron schedule preview/installer
├── sample_data/
│   └── sample_syslog.log       # Sample Linux syslog for testing anywhere
├── .github/workflows/
│   └── deploy-pages.yml        # CI tests, live Ubuntu scan & GitHub Pages deploy
├── docs/
│   ├── index.html              # Static monitoring dashboard (GitHub Pages)
│   ├── styles.css
│   ├── app.js
│   └── data/                   # JSON snapshots (latest report, history, thresholds)
├── reports/
│   └── .gitkeep                # Generated reports (gitignored)
└── tests/
    └── test_server_health.py   # Unit tests (stdlib unittest)
```

---

## How It Works

```mermaid
flowchart LR
    Cron["Cron Scheduler<br/>(setup_cron.sh)"] --> HC["run_health_check.sh"]
    Cron --> LC["cleanup_logs.sh"]
    Cron --> BC["backup_configs.sh"]
    HC --> Py["python/server_health.py"]
    Cfg["config/thresholds.json"] --> Py
    Py --> Sys["CPU / Memory / Disk / Logs"]
    Py --> Rep["reports/health_*.{txt,json}"]
    LC --> Logs["Compress & Prune Old Logs"]
    BC --> Bak["backups/*.tar.gz + .sha256"]
```

---

## Quick Start

### 1. Clone the repository
```bash
git clone https://github.com/soumyaverma9918-dotcom/linux-server-automation.git
cd linux-server-automation
chmod +x bash/*.sh python/server_health.py
```

### 2. Run the Python health monitor
```bash
# Default check (uses config/thresholds.json)
python3 python/server_health.py

# Test log parsing anywhere using the included sample syslog
python3 python/server_health.py --log-file sample_data/sample_syslog.log

# Check specific mount points and output JSON
python3 python/server_health.py --disk / --disk /var --json

# Save a report to a file
python3 python/server_health.py --output reports/latest.txt
```

> On Windows (testing locally), use `py` instead of `python3`.

### 3. Run the Bash automation scripts
```bash
# Run health check + save text/JSON reports + prune older reports
./bash/run_health_check.sh --log-file sample_data/sample_syslog.log --keep 20

# Preview log cleanup safely (no files modified)
./bash/cleanup_logs.sh --dir /var/log --compress-days 7 --delete-days 30 --dry-run

# Create a timestamped backup of config/ and keep the latest 7 archives
./bash/backup_configs.sh --source config --dest backups --keep 7

# Preview cron schedule
./bash/setup_cron.sh --print

# Install cron schedule on a Linux server
./bash/setup_cron.sh --install
```

### 4. Run unit tests
```bash
python3 -m unittest discover -s tests -v
```

---

## Sample Output

```text
================================================================
SERVER HEALTH REPORT  |  STATUS: WARNING
================================================================
Timestamp (UTC) : 2026-12-19T12:27:22+00:00
Host            : web-server-01 (Linux 6.8, x86_64)
CPU Cores       : 4  |  Python: 3.12
Uptime          : 12d 11h 16m
Load Average    : 0.42, 0.38, 0.35 (1m, 5m, 15m)
----------------------------------------------------------------
CPU Usage       :  36.0%  [OK]  (source: /proc/stat)
Memory Usage    :  58.4%  [OK]  (4.67 / 8.00 GiB, avail 3.33 GiB)
----------------------------------------------------------------
Disk Usage:
  /             :  41.2%  [OK]  (20.60 / 50.00 GiB, free 29.40 GiB)
----------------------------------------------------------------
System Logs     : 5 matches in 14 lines  [WARNING]
  Sources       : sample_data/sample_syslog.log
  By keyword    : ERROR=1, FAILED=2, Failed password=2, Out of memory=1, WARNING=1
  Recent matches:
    [FAILED,Failed password] Dec 19 08:07:19 web-server-01 sshd[2104]: Failed password for invalid user admin from 203.0.113.42 port 44812 ssh2
    [WARNING] Dec 19 08:12:40 web-server-01 app[3310]: WARNING: Cache miss rate exceeded 40% in the last 5 minutes
    [ERROR] Dec 19 08:15:11 web-server-01 app[3310]: ERROR: Connection timeout while reaching redis://127.0.0.1:6379
    [Out of memory] Dec 19 08:18:45 web-server-01 kernel: [14822.104211] app[3310]: Out of memory: Killed process 3310 (worker)
================================================================
```

---

## Default Cron Schedule

| Schedule | Task |
| --- | --- |
| `*/15 * * * *` | Run server health check and record report |
| `0 2 * * *` | Compress logs older than 7 days & delete `.gz` archives older than 30 days |
| `0 3 * * *` | Create timestamped config backup & retain latest 7 archives |

---

## Configuration (`config/thresholds.json`)

Adjust warning/critical percentages, disk mount paths, log file locations, scan window, and keywords without editing code.

---

## Ideas to Extend This Project
- Send alerts via Slack, Discord, Telegram, or email when `overall_status` is `WARNING` or `CRITICAL`.
- Add systemd service checks (e.g., `nginx`, `ssh`, `docker`).
- Add a GitHub Actions workflow to run unit tests and `shellcheck` automatically on every push.
- Containerize or deploy on a free-tier Linux VM (AWS EC2 / Oracle Cloud / GCP) with real cron jobs.
