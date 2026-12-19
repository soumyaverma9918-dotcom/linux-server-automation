#!/usr/bin/env python3
"""
Server Health Monitor (zero external dependencies).

Monitors:
  - Host info, uptime, and load average
  - CPU usage (Linux /proc/stat, with Windows CIM fallback for local testing)
  - Memory usage (Linux /proc/meminfo, with Windows CIM fallback for local testing)
  - Disk space (shutil.disk_usage)
  - System logs (configurable log files, with journalctl fallback on Linux)

Exit codes (standard monitoring convention):
  0 = OK
  1 = WARNING
  2 = CRITICAL
"""

from __future__ import annotations

import argparse
from collections import deque
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import re
import shutil
import socket
import subprocess
import sys
import time
from typing import Any

STATUS_OK = "OK"
STATUS_WARNING = "WARNING"
STATUS_CRITICAL = "CRITICAL"
STATUS_UNKNOWN = "UNKNOWN"

STATUS_SEVERITY = {
    STATUS_OK: 0,
    STATUS_UNKNOWN: 0,
    STATUS_WARNING: 1,
    STATUS_CRITICAL: 2,
}

DEFAULT_CONFIG: dict[str, Any] = {
    "cpu": {
        "warning_percent": 75,
        "critical_percent": 90,
        "sample_interval_seconds": 0.5,
    },
    "memory": {
        "warning_percent": 80,
        "critical_percent": 92,
    },
    "disk": {
        "warning_percent": 80,
        "critical_percent": 90,
        "paths": ["auto"],
    },
    "logs": {
        "paths": [
            "/var/log/syslog",
            "/var/log/auth.log",
            "/var/log/messages",
        ],
        "max_lines": 500,
        "warning_matches": 5,
        "critical_matches": 20,
        "keywords": [
            "ERROR",
            "CRITICAL",
            "FAILED",
            "Failed password",
            "Out of memory",
            "Segfault",
            "WARNING",
        ],
    },
}


def deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    """Recursively merge override values into a copy of base."""
    merged = json.loads(json.dumps(base))
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def load_config(config_path: str | None) -> dict[str, Any]:
    """Load threshold configuration from JSON, falling back to defaults."""
    if not config_path:
        return json.loads(json.dumps(DEFAULT_CONFIG))

    path = Path(config_path)
    if not path.is_file():
        raise FileNotFoundError(f"Config file not found: {config_path}")

    with path.open("r", encoding="utf-8") as fh:
        user_cfg = json.load(fh)
    return deep_merge(DEFAULT_CONFIG, user_cfg)


def evaluate_threshold(value: float | None, warning: float, critical: float) -> str:
    """Map a numeric metric value to OK, WARNING, CRITICAL, or UNKNOWN."""
    if value is None:
        return STATUS_UNKNOWN
    if value >= critical:
        return STATUS_CRITICAL
    if value >= warning:
        return STATUS_WARNING
    return STATUS_OK


def worst_status(statuses: list[str]) -> str:
    """Return the highest-severity status from a list."""
    if not statuses:
        return STATUS_OK
    return max(statuses, key=lambda s: STATUS_SEVERITY.get(s, 0))


def bytes_to_gb(num_bytes: int | float) -> float:
    """Convert bytes to gibibytes rounded to 2 decimal places."""
    return round(num_bytes / (1024 ** 3), 2)


def format_duration(seconds: float | None) -> str:
    """Format seconds into a compact human-readable uptime string."""
    if seconds is None:
        return "unavailable"
    total = int(seconds)
    days, rem = divmod(total, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, _ = divmod(rem, 60)
    parts = []
    if days:
        parts.append(f"{days}d")
    parts.append(f"{hours}h")
    parts.append(f"{minutes}m")
    return " ".join(parts)


def run_powershell(command: str, timeout: int = 8) -> str | None:
    """Run a short PowerShell command on Windows for local fallback metrics."""
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", command],
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if result.returncode == 0:
            return result.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return None


def parse_proc_stat(content: str) -> tuple[int, int]:
    """Parse aggregate CPU idle and total jiffies from Linux /proc/stat text."""
    for line in content.splitlines():
        if line.startswith("cpu "):
            parts = line.split()[1:]
            values = [int(p) for p in parts]
            idle = values[3] + (values[4] if len(values) > 4 else 0)
            total = sum(values)
            return idle, total
    raise ValueError("Aggregate 'cpu ' line not found in /proc/stat content")


def parse_proc_meminfo(content: str) -> dict[str, Any]:
    """Parse memory statistics (in bytes) from Linux /proc/meminfo text."""
    fields_kb: dict[str, int] = {}
    for line in content.splitlines():
        if ":" not in line:
            continue
        key, rest = line.split(":", 1)
        tokens = rest.strip().split()
        if tokens and tokens[0].isdigit():
            fields_kb[key.strip()] = int(tokens[0])

    if "MemTotal" not in fields_kb:
        raise ValueError("'MemTotal' not found in /proc/meminfo content")

    total_kb = fields_kb["MemTotal"]
    if "MemAvailable" in fields_kb:
        available_kb = fields_kb["MemAvailable"]
    else:
        available_kb = (
            fields_kb.get("MemFree", 0)
            + fields_kb.get("Buffers", 0)
            + fields_kb.get("Cached", 0)
        )

    used_kb = max(total_kb - available_kb, 0)
    used_percent = round((used_kb / total_kb) * 100, 1) if total_kb > 0 else 0.0

    return {
        "total_gb": bytes_to_gb(total_kb * 1024),
        "used_gb": bytes_to_gb(used_kb * 1024),
        "available_gb": bytes_to_gb(available_kb * 1024),
        "used_percent": used_percent,
    }


def get_system_info() -> dict[str, Any]:
    """Collect basic host metadata, uptime, and load average."""
    uptime_seconds: float | None = None
    load_avg: list[float] | None = None

    proc_uptime = Path("/proc/uptime")
    if proc_uptime.is_file():
        try:
            uptime_seconds = float(proc_uptime.read_text(encoding="utf-8").split()[0])
        except (OSError, ValueError, IndexError):
            uptime_seconds = None
    elif os.name == "nt":
        raw = run_powershell(
            "(New-TimeSpan -Start (Get-CimInstance Win32_OperatingSystem).LastBootUpTime -End (Get-Date)).TotalSeconds"
        )
        if raw:
            try:
                uptime_seconds = float(raw)
            except ValueError:
                uptime_seconds = None

    if hasattr(os, "getloadavg"):
        try:
            load_avg = [round(x, 2) for x in os.getloadavg()]
        except OSError:
            load_avg = None

    return {
        "hostname": socket.gethostname(),
        "os": f"{platform.system()} {platform.release()}",
        "architecture": platform.machine(),
        "python_version": platform.python_version(),
        "cpu_cores": os.cpu_count(),
        "uptime_seconds": round(uptime_seconds, 1) if uptime_seconds is not None else None,
        "uptime_human": format_duration(uptime_seconds),
        "load_average_1m_5m_15m": load_avg,
    }


def get_cpu_usage(interval: float = 0.5) -> dict[str, Any]:
    """Measure CPU utilization percentage."""
    proc_stat = Path("/proc/stat")
    if proc_stat.is_file():
        try:
            idle1, total1 = parse_proc_stat(proc_stat.read_text(encoding="utf-8"))
            time.sleep(max(interval, 0.05))
            idle2, total2 = parse_proc_stat(proc_stat.read_text(encoding="utf-8"))
            delta_total = total2 - total1
            delta_idle = idle2 - idle1
            if delta_total <= 0:
                return {"used_percent": 0.0, "source": "/proc/stat"}
            usage = round((1.0 - (delta_idle / delta_total)) * 100, 1)
            return {"used_percent": max(0.0, min(100.0, usage)), "source": "/proc/stat"}
        except (OSError, ValueError) as exc:
            return {"used_percent": None, "source": "/proc/stat", "error": str(exc)}

    if os.name == "nt":
        raw = run_powershell(
            "(Get-CimInstance Win32_Processor | Measure-Object -Property LoadPercentage -Average).Average"
        )
        if raw:
            try:
                return {
                    "used_percent": round(float(raw), 1),
                    "source": "Win32_Processor",
                }
            except ValueError:
                pass

    return {
        "used_percent": None,
        "source": "unavailable",
        "error": "No supported CPU metric source found on this platform.",
    }


def get_memory_usage() -> dict[str, Any]:
    """Measure system RAM usage."""
    proc_meminfo = Path("/proc/meminfo")
    if proc_meminfo.is_file():
        try:
            stats = parse_proc_meminfo(proc_meminfo.read_text(encoding="utf-8"))
            stats["source"] = "/proc/meminfo"
            return stats
        except (OSError, ValueError) as exc:
            return {"used_percent": None, "source": "/proc/meminfo", "error": str(exc)}

    if os.name == "nt":
        raw = run_powershell(
            "$os = Get-CimInstance Win32_OperatingSystem; "
            "Write-Output \"$($os.TotalVisibleMemorySize),$($os.FreePhysicalMemory)\""
        )
        if raw and "," in raw:
            try:
                total_str, free_str = raw.split(",", 1)
                total_kb = int(total_str.strip())
                free_kb = int(free_str.strip())
                used_kb = max(total_kb - free_kb, 0)
                return {
                    "total_gb": bytes_to_gb(total_kb * 1024),
                    "used_gb": bytes_to_gb(used_kb * 1024),
                    "available_gb": bytes_to_gb(free_kb * 1024),
                    "used_percent": round((used_kb / total_kb) * 100, 1) if total_kb else 0.0,
                    "source": "Win32_OperatingSystem",
                }
            except ValueError:
                pass

    return {
        "used_percent": None,
        "source": "unavailable",
        "error": "No supported memory metric source found on this platform.",
    }


def resolve_disk_paths(configured_paths: list[str]) -> list[str]:
    """Resolve 'auto' to the appropriate root filesystem path."""
    resolved: list[str] = []
    for entry in configured_paths:
        if entry == "auto":
            if os.name == "nt":
                drive = Path.cwd().anchor or "C:\\"
                resolved.append(drive)
            else:
                resolved.append("/")
        else:
            resolved.append(entry)
    return resolved


def get_disk_usage(paths: list[str], warning: float, critical: float) -> list[dict[str, Any]]:
    """Check disk space usage for each target mount/path."""
    results: list[dict[str, Any]] = []
    for target in paths:
        try:
            usage = shutil.disk_usage(target)
            used_percent = round((usage.used / usage.total) * 100, 1) if usage.total else 0.0
            results.append(
                {
                    "path": target,
                    "total_gb": bytes_to_gb(usage.total),
                    "used_gb": bytes_to_gb(usage.used),
                    "free_gb": bytes_to_gb(usage.free),
                    "used_percent": used_percent,
                    "status": evaluate_threshold(used_percent, warning, critical),
                }
            )
        except OSError as exc:
            results.append(
                {
                    "path": target,
                    "used_percent": None,
                    "status": STATUS_UNKNOWN,
                    "error": str(exc),
                }
            )
    return results


def parse_log_lines(
    lines: list[str],
    keywords: list[str],
    source_name: str = "log",
    max_recent: int = 10,
) -> dict[str, Any]:
    """Scan log lines for configured error/warning keywords."""
    patterns = {kw: re.compile(re.escape(kw), re.IGNORECASE) for kw in keywords}
    counts: dict[str, int] = {kw: 0 for kw in keywords}
    matches: list[dict[str, Any]] = []

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        matched_keywords = [kw for kw, pat in patterns.items() if pat.search(stripped)]
        if matched_keywords:
            for kw in matched_keywords:
                counts[kw] += 1
            matches.append(
                {
                    "source": source_name,
                    "keywords": matched_keywords,
                    "line": stripped[:240],
                }
            )

    return {
        "total_lines_scanned": len(lines),
        "matched_count": len(matches),
        "counts_by_keyword": {k: v for k, v in counts.items() if v > 0},
        "recent_matches": matches[-max_recent:],
    }


def read_tail_lines(file_path: Path, max_lines: int) -> list[str]:
    """Efficiently read the last N lines of a text file."""
    with file_path.open("r", encoding="utf-8", errors="replace") as fh:
        return list(deque(fh, maxlen=max_lines))


def check_system_logs(
    log_paths: list[str],
    max_lines: int,
    keywords: list[str],
    warning_matches: int,
    critical_matches: int,
) -> dict[str, Any]:
    """Inspect configured system log files (or journalctl on Linux)."""
    sources_checked: list[str] = []
    skipped_sources: list[dict[str, str]] = []
    total_lines = 0
    total_matches = 0
    combined_counts: dict[str, int] = {}
    recent_matches: list[dict[str, Any]] = []

    for raw_path in log_paths:
        path = Path(raw_path)
        if not path.is_file():
            skipped_sources.append({"path": raw_path, "reason": "not found"})
            continue
        try:
            lines = read_tail_lines(path, max_lines)
        except PermissionError:
            skipped_sources.append({"path": raw_path, "reason": "permission denied (try sudo)"})
            continue
        except OSError as exc:
            skipped_sources.append({"path": raw_path, "reason": str(exc)})
            continue

        parsed = parse_log_lines(lines, keywords, source_name=raw_path)
        sources_checked.append(raw_path)
        total_lines += parsed["total_lines_scanned"]
        total_matches += parsed["matched_count"]
        for kw, count in parsed["counts_by_keyword"].items():
            combined_counts[kw] = combined_counts.get(kw, 0) + count
        recent_matches.extend(parsed["recent_matches"])

    # Fallback to journalctl on Linux when no log file could be read
    if not sources_checked and shutil.which("journalctl"):
        try:
            res = subprocess.run(
                ["journalctl", "-n", str(max_lines), "--no-pager"],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )
            if res.returncode == 0 and res.stdout.strip():
                lines = res.stdout.splitlines()
                parsed = parse_log_lines(lines, keywords, source_name="journalctl")
                sources_checked.append("journalctl")
                total_lines += parsed["total_lines_scanned"]
                total_matches += parsed["matched_count"]
                for kw, count in parsed["counts_by_keyword"].items():
                    combined_counts[kw] = combined_counts.get(kw, 0) + count
                recent_matches.extend(parsed["recent_matches"])
        except (OSError, subprocess.SubprocessError) as exc:
            skipped_sources.append({"path": "journalctl", "reason": str(exc)})

    if not sources_checked:
        status = STATUS_UNKNOWN
        note = "No readable log source found. Pass --log-file to scan a specific log."
    else:
        status = evaluate_threshold(total_matches, warning_matches, critical_matches)
        note = None

    result: dict[str, Any] = {
        "status": status,
        "sources_checked": sources_checked,
        "skipped_sources": skipped_sources,
        "total_lines_scanned": total_lines,
        "matched_count": total_matches,
        "counts_by_keyword": combined_counts,
        "recent_matches": recent_matches[-10:],
    }
    if note:
        result["note"] = note
    return result


def run_health_check(
    config: dict[str, Any],
    disk_override: list[str] | None = None,
    log_override: list[str] | None = None,
    log_lines_override: int | None = None,
    cpu_interval_override: float | None = None,
) -> dict[str, Any]:
    """Run all server health checks and build a structured report dict."""
    cpu_cfg = config["cpu"]
    mem_cfg = config["memory"]
    disk_cfg = config["disk"]
    log_cfg = config["logs"]

    cpu_interval = (
        cpu_interval_override
        if cpu_interval_override is not None
        else float(cpu_cfg.get("sample_interval_seconds", 0.5))
    )
    disk_paths = resolve_disk_paths(disk_override if disk_override else disk_cfg["paths"])
    log_paths = log_override if log_override else log_cfg["paths"]
    log_lines = log_lines_override if log_lines_override is not None else int(log_cfg["max_lines"])

    system = get_system_info()
    cpu = get_cpu_usage(interval=cpu_interval)
    cpu["status"] = evaluate_threshold(
        cpu.get("used_percent"),
        float(cpu_cfg["warning_percent"]),
        float(cpu_cfg["critical_percent"]),
    )

    memory = get_memory_usage()
    memory["status"] = evaluate_threshold(
        memory.get("used_percent"),
        float(mem_cfg["warning_percent"]),
        float(mem_cfg["critical_percent"]),
    )

    disks = get_disk_usage(
        disk_paths,
        float(disk_cfg["warning_percent"]),
        float(disk_cfg["critical_percent"]),
    )

    logs = check_system_logs(
        log_paths=log_paths,
        max_lines=log_lines,
        keywords=log_cfg["keywords"],
        warning_matches=int(log_cfg["warning_matches"]),
        critical_matches=int(log_cfg["critical_matches"]),
    )

    all_statuses = [cpu["status"], memory["status"], logs["status"]] + [
        d["status"] for d in disks
    ]
    overall_status = worst_status(all_statuses)

    return {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "overall_status": overall_status,
        "system": system,
        "cpu": cpu,
        "memory": memory,
        "disks": disks,
        "logs": logs,
    }


def format_text_report(report: dict[str, Any]) -> str:
    """Format a structured health report as readable plain text."""
    sys_info = report["system"]
    cpu = report["cpu"]
    mem = report["memory"]
    disks = report["disks"]
    logs = report["logs"]

    lines = [
        "=" * 64,
        f"SERVER HEALTH REPORT  |  STATUS: {report['overall_status']}",
        "=" * 64,
        f"Timestamp (UTC) : {report['timestamp_utc']}",
        f"Host            : {sys_info['hostname']} ({sys_info['os']}, {sys_info['architecture']})",
        f"CPU Cores       : {sys_info['cpu_cores']}  |  Python: {sys_info['python_version']}",
        f"Uptime          : {sys_info['uptime_human']}",
    ]
    if sys_info.get("load_average_1m_5m_15m") is not None:
        load_str = ", ".join(str(x) for x in sys_info["load_average_1m_5m_15m"])
        lines.append(f"Load Average    : {load_str} (1m, 5m, 15m)")

    lines.append("-" * 64)
    if cpu.get("used_percent") is not None:
        lines.append(f"CPU Usage       : {cpu['used_percent']:>5.1f}%  [{cpu['status']}]  (source: {cpu['source']})")
    else:
        lines.append(f"CPU Usage       :   N/A   [{cpu['status']}]  ({cpu.get('error', 'unavailable')})")

    if mem.get("used_percent") is not None:
        lines.append(
            f"Memory Usage    : {mem['used_percent']:>5.1f}%  [{mem['status']}]  "
            f"({mem['used_gb']:.2f} / {mem['total_gb']:.2f} GiB, avail {mem['available_gb']:.2f} GiB)"
        )
    else:
        lines.append(f"Memory Usage    :   N/A   [{mem['status']}]  ({mem.get('error', 'unavailable')})")

    lines.append("-" * 64)
    lines.append("Disk Usage:")
    for disk in disks:
        if disk.get("used_percent") is not None:
            lines.append(
                f"  {disk['path']:<12}  : {disk['used_percent']:>5.1f}%  [{disk['status']}]  "
                f"({disk['used_gb']:.2f} / {disk['total_gb']:.2f} GiB, free {disk['free_gb']:.2f} GiB)"
            )
        else:
            lines.append(
                f"  {disk['path']:<12}  :   N/A   [{disk['status']}]  ({disk.get('error', 'unavailable')})"
            )

    lines.append("-" * 64)
    lines.append(
        f"System Logs     : {logs['matched_count']} matches in {logs['total_lines_scanned']} lines  [{logs['status']}]"
    )
    if logs["sources_checked"]:
        lines.append(f"  Sources       : {', '.join(logs['sources_checked'])}")
    if logs.get("note"):
        lines.append(f"  Note          : {logs['note']}")
    if logs["counts_by_keyword"]:
        counts_str = ", ".join(f"{k}={v}" for k, v in sorted(logs["counts_by_keyword"].items()))
        lines.append(f"  By keyword    : {counts_str}")
    if logs["recent_matches"]:
        lines.append("  Recent matches:")
        for match in logs["recent_matches"][-5:]:
            tags = ",".join(match["keywords"])
            lines.append(f"    [{tags}] {match['line']}")

    lines.append("=" * 64)
    return "\n".join(lines)


def build_parser() -> argparse.ArgumentParser:
    """Create the command-line argument parser."""
    default_cfg = Path(__file__).resolve().parent.parent / "config" / "thresholds.json"
    parser = argparse.ArgumentParser(
        description="Check Linux server health (CPU, memory, disk, uptime, system logs)."
    )
    parser.add_argument(
        "--config",
        default=str(default_cfg) if default_cfg.is_file() else None,
        help="Path to thresholds JSON config file.",
    )
    parser.add_argument(
        "--disk",
        action="append",
        dest="disks",
        help="Disk path/mount to check (repeatable, e.g. --disk / --disk /var).",
    )
    parser.add_argument(
        "--log-file",
        action="append",
        dest="log_files",
        help="System log file to scan (repeatable, overrides config paths).",
    )
    parser.add_argument(
        "--log-lines",
        type=int,
        default=None,
        help="Number of trailing lines to read per log file.",
    )
    parser.add_argument(
        "--cpu-interval",
        type=float,
        default=None,
        help="Sampling interval in seconds when reading /proc/stat.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output report in JSON format.",
    )
    parser.add_argument(
        "--output",
        default=None,
        help="Optional file path to save the rendered report.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        config = load_config(args.config)
    except (FileNotFoundError, json.JSONDecodeError) as exc:
        print(f"Error loading config: {exc}", file=sys.stderr)
        return STATUS_SEVERITY[STATUS_CRITICAL]

    report = run_health_check(
        config=config,
        disk_override=args.disks,
        log_override=args.log_files,
        log_lines_override=args.log_lines,
        cpu_interval_override=args.cpu_interval,
    )

    output_text = (
        json.dumps(report, indent=2) if args.json else format_text_report(report)
    )
    print(output_text)

    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(output_text + "\n", encoding="utf-8")

    return STATUS_SEVERITY.get(report["overall_status"], 0)


if __name__ == "__main__":
    raise SystemExit(main())
