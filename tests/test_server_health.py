#!/usr/bin/env python3
"""Unit tests for python/server_health.py using Python's standard unittest module."""

from pathlib import Path
import sys
import tempfile
import unittest

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "python"))

import server_health as sh  # noqa: E402


class TestServerHealth(unittest.TestCase):
    def test_evaluate_threshold(self) -> None:
        self.assertEqual(sh.evaluate_threshold(40.0, 75, 90), sh.STATUS_OK)
        self.assertEqual(sh.evaluate_threshold(75.0, 75, 90), sh.STATUS_WARNING)
        self.assertEqual(sh.evaluate_threshold(92.5, 75, 90), sh.STATUS_CRITICAL)
        self.assertEqual(sh.evaluate_threshold(None, 75, 90), sh.STATUS_UNKNOWN)

    def test_worst_status(self) -> None:
        self.assertEqual(sh.worst_status([sh.STATUS_OK, sh.STATUS_UNKNOWN]), sh.STATUS_OK)
        self.assertEqual(sh.worst_status([sh.STATUS_OK, sh.STATUS_WARNING]), sh.STATUS_WARNING)
        self.assertEqual(
            sh.worst_status([sh.STATUS_OK, sh.STATUS_WARNING, sh.STATUS_CRITICAL]),
            sh.STATUS_CRITICAL,
        )

    def test_parse_proc_stat(self) -> None:
        sample = (
            "cpu  100 10 40 800 50 0 0 0 0 0\n"
            "cpu0 50 5 20 400 25 0 0 0 0 0\n"
        )
        idle, total = sh.parse_proc_stat(sample)
        self.assertEqual(idle, 850)
        self.assertEqual(total, 1000)

    def test_parse_proc_meminfo_with_available(self) -> None:
        sample = (
            "MemTotal:       16384000 kB\n"
            "MemFree:         2048000 kB\n"
            "MemAvailable:    8192000 kB\n"
        )
        mem = sh.parse_proc_meminfo(sample)
        self.assertEqual(mem["used_percent"], 50.0)
        self.assertAlmostEqual(mem["total_gb"], 15.62, places=2)
        self.assertAlmostEqual(mem["available_gb"], 7.81, places=2)

    def test_parse_proc_meminfo_fallback_without_available(self) -> None:
        sample = (
            "MemTotal:       10000000 kB\n"
            "MemFree:         2000000 kB\n"
            "Buffers:         1000000 kB\n"
            "Cached:          1000000 kB\n"
        )
        mem = sh.parse_proc_meminfo(sample)
        self.assertEqual(mem["used_percent"], 60.0)

    def test_parse_log_lines(self) -> None:
        lines = [
            "INFO: Service started",
            "WARNING: Disk cache nearing limit",
            "ERROR: Failed to connect to database",
            "sshd: Failed password for root",
        ]
        result = sh.parse_log_lines(
            lines,
            keywords=["ERROR", "WARNING", "Failed password"],
            source_name="test.log",
        )
        self.assertEqual(result["total_lines_scanned"], 4)
        self.assertEqual(result["matched_count"], 3)
        self.assertEqual(result["counts_by_keyword"]["ERROR"], 1)
        self.assertEqual(result["counts_by_keyword"]["WARNING"], 1)
        self.assertEqual(result["counts_by_keyword"]["Failed password"], 1)

    def test_check_system_logs_with_sample_file(self) -> None:
        sample_log = PROJECT_ROOT / "sample_data" / "sample_syslog.log"
        res = sh.check_system_logs(
            log_paths=[str(sample_log)],
            max_lines=100,
            keywords=["ERROR", "WARNING", "Failed password", "Out of memory"],
            warning_matches=3,
            critical_matches=10,
        )
        self.assertEqual(res["sources_checked"], [str(sample_log)])
        self.assertEqual(res["matched_count"], 5)
        self.assertEqual(res["status"], sh.STATUS_WARNING)

    def test_get_disk_usage_temp_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            disks = sh.get_disk_usage([tmp], warning=99.0, critical=99.9)
            self.assertEqual(len(disks), 1)
            self.assertIsNotNone(disks[0]["used_percent"])
            self.assertGreater(disks[0]["total_gb"], 0)

    def test_format_duration(self) -> None:
        self.assertEqual(sh.format_duration(90060), "1d 1h 1m")
        self.assertEqual(sh.format_duration(3600), "1h 0m")
        self.assertEqual(sh.format_duration(None), "unavailable")


if __name__ == "__main__":
    unittest.main()
