"""Regression tests for the library and its public command-line interface."""

import io
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest
from ipaddress import IPv4Network

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from netconfig_scanner import PlanError, audit, prefix_length  # noqa: E402

VALID = ROOT / "data" / "samples" / "valid.csv"
INVALID = VALID.with_name("invalid.csv")


def check(body, lang="id"):
    return audit(io.StringIO(body), lang)


def codes(body):
    return [problem["code"] for problem in check(body)["issues"]]


def run_cli(*args):
    return subprocess.run(
        [sys.executable, "-X", "utf8", str(ROOT / "src" / "netconfig_scanner.py"), *args],
        text=True, capture_output=True, encoding="utf-8", timeout=10,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
    )


class CsvTests(unittest.TestCase):
    def test_header_aliases_bom_spaces_and_semicolons(self):
        data = "\ufeff Nama Perangkat ; Alamat IP ; Subnet Mask ; Default Gateway ; Segmen ; Lingkup\r\n"
        data += "PC 1; 192.168.4.3 ;255.255.255.0;192.168.4.1;A;Kampus\r\n"
        self.assertEqual(check(data), {"status": "ok", "rows": 1, "issues": []})

    def test_quoted_fields_unknown_columns_and_line_numbers(self):
        data = 'device,ip,notes\n\n"PC, 1",10.0.0.2/24,"a,b"\nPC2,10.0.0.2/24,\n'
        issue, = check(data)["issues"]
        self.assertEqual((issue["line"], issue["related_line"]), (4, 3))

    def test_tab_delimiter(self):
        self.assertEqual(codes("ip\tmask\n10.0.0.9\t24\n"), [])

    def test_reject_bad_schema_or_malformed_data(self):
        for data in ("", "ip\n", "device,mask\nPC,24\n", "ip,,mask\n1,2,3\n",
                     "IP,alamat_ip\na,b\n", "ip,mask\n1\n", "ip\n1,2\n",
                     'ip,mask\n"10.0.0.1,24\n', "device,ip\nPC\x1b,10.0.0.1/24\n"):
            with self.subTest(data=data), self.assertRaises(PlanError):
                check(data)

    def test_language_validation(self):
        with self.assertRaises(ValueError):
            check("ip\n10.0.0.1/24\n", "unknown")


class IPv4Tests(unittest.TestCase):
    def test_all_mask_forms(self):
        for n in range(33):
            for mask in (str(n), f"/{n}", str(IPv4Network((0, n)).netmask)):
                with self.subTest(mask=mask):
                    self.assertEqual(prefix_length(mask), n)

    def test_bad_mask_and_wildcards(self):
        for mask in ("255.0.255.0", "0.0.0.255", "-1", "/33", "1.2.3.4", "024", "33"):
            with self.subTest(mask=mask):
                self.assertEqual(codes(f"ip,mask\n10.0.0.1,{mask}\n"), ["INVALID_MASK"])

    def test_invalid_ip(self):
        for ip in ("300.2.3.4", "192.168.1", "2001:db8::1", "", "192.168.001.1"):
            with self.subTest(ip=ip):
                self.assertEqual(codes(f"device,ip,mask\nPC,{ip},24\n"), ["INVALID_IP"])

    def test_inline_cidr(self):
        self.assertEqual(codes("ip,mask\n10.0.0.1/24,255.255.255.0\n"), [])
        self.assertEqual(codes("ip,mask\n10.0.0.1/24,25\n"), ["MASK_MISMATCH"])
        self.assertEqual(codes("ip\n10.0.0.1\n"), ["MISSING_MASK"])
        for suffix in ("//24", "/", "/255.255.255.0", "/24/24", "/64"):
            self.assertEqual(codes("ip\n10.0.0.1" + suffix + "\n"), ["INVALID_MASK"])

    def test_host_network_and_broadcast(self):
        for last in (64, 127):
            self.assertEqual(codes(f"ip\n192.168.1.{last}/26\n"), ["RESERVED_HOST"])

    def test_valid_boundaries(self):
        self.assertEqual(codes("ip,gateway\n192.168.1.65/26,192.168.1.126\n"), [])

    def test_gateway_cases(self):
        cases = {"10.0.0.1": "GATEWAY_OUTSIDE", "192.168.10.70": "GATEWAY_SELF",
                 "192.168.10.64": "GATEWAY_RESERVED", "192.168.10.127": "GATEWAY_RESERVED",
                 "not-an-ip": "INVALID_GATEWAY"}
        for gw, code in cases.items():
            with self.subTest(gateway=gw):
                self.assertEqual(codes(f"ip,gateway\n192.168.10.70/26,{gw}\n"), [code])

    def test_point_to_point_and_host_route(self):
        data = "ip,gateway\n10.0.0.0/31,10.0.0.1\n10.0.0.1/31,10.0.0.0\n10.0.0.2/32,\n"
        self.assertEqual(codes(data), [])
        self.assertEqual(codes("ip,gateway\n10.0.0.2/32,10.0.0.1\n"), ["GATEWAY_OUTSIDE"])

    def test_duplicate_when_second_mask_is_bad(self):
        data = "ip,mask\n10.0.0.7,24\n10.0.0.7,33\n"
        self.assertEqual(codes(data), ["DUPLICATE_IP", "INVALID_MASK"])

    def test_devices_can_share_a_gateway(self):
        data = "ip,gateway\n10.0.0.2/24,10.0.0.1\n10.0.0.3/24,10.0.0.1\n"
        self.assertEqual(codes(data), [])

    def test_both_languages(self):
        data = "ip,gateway\n192.168.10.70/26,192.168.10.1\n"
        messages = [check(data, lang)["issues"][0] for lang in ("id", "en")]
        self.assertIn("di luar 192.168.10.64/26", messages[0]["message"])
        self.assertIn("outside 192.168.10.64/26", messages[1]["message"])
        self.assertEqual(messages[0]["code"], messages[1]["code"])


class PlanTests(unittest.TestCase):
    def test_equal_subnets_not_an_overlap(self):
        self.assertEqual(codes("ip\n10.0.0.1/25\n10.0.0.2/25\n"), [])

    def test_same_cidr_and_different_segment_names(self):
        self.assertEqual(codes("ip,segment\n10.0.0.1/25,A\n10.0.0.2/25,B\n"), ["OVERLAP"])

    def test_inconsistent_named_segment(self):
        self.assertEqual(codes("ip,segment\n10.0.0.1/25,A\n10.0.0.129/25,A\n"), ["SEGMENT_MISMATCH"])

    def test_independent_scopes(self):
        data = "ip,scope,segment\n10.0.0.1/24,A,Lab\n10.0.0.1/25,B,Lab\n"
        self.assertEqual(codes(data), [])

    def test_adjacent_subnets(self):
        self.assertEqual(codes("ip\n10.0.0.1/25\n10.0.0.129/25\n"), [])

    def test_nested_subnets_independent_of_order(self):
        records = ["10.1.0.1/16", "10.1.1.3/24", "10.1.1.8/28"]
        for order in (records, records[::-1]):
            self.assertEqual(codes("ip\n" + "\n".join(order)), ["OVERLAP"] * 3)

    def test_overlap_report_does_not_repeat_for_each_host(self):
        self.assertEqual(codes("ip\n10.0.0.1/24\n10.0.0.2/24\n10.0.0.65/26\n10.0.0.66/26\n"),
                         ["OVERLAP"])

    def test_against_brute_force_reference(self):
        rng = random.Random(17)
        ips = [f"10.0.{rng.randrange(16)}.{rng.randrange(256)}/{rng.randrange(12, 33)}"
               for _ in range(120)]
        nets = list({IPv4Network(ip, strict=False) for ip in ips})
        expected = sum(net.overlaps(other) for i, net in enumerate(nets) for other in nets[:i])
        self.assertEqual(codes("ip\n" + "\n".join(ips)).count("OVERLAP"), expected)


class CliTests(unittest.TestCase):
    def test_clean_example(self):
        result = run_cli(VALID)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("7 baris diperiksa, 0 temuan.", result.stdout)

    def test_problem_example_json(self):
        result = run_cli(INVALID, "--lang", "en", "--json")
        self.assertEqual(result.returncode, 1, result.stderr)
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "issues")
        self.assertEqual([(i["line"], i["code"]) for i in report["issues"]],
                         [(3, "GATEWAY_OUTSIDE"), (4, "DUPLICATE_IP"),
                          (5, "OVERLAP"), (6, "INVALID_MASK")])
        self.assertIn("outside", report["issues"][0]["message"])

    def test_related_lines_in_text(self):
        result = run_cli(INVALID, "--lang", "en")
        self.assertIn("[DUPLICATE_IP] line 4 / line 3 (PC-B)", result.stdout)
        self.assertIn("7 rows checked, 4 issues.", result.stdout)

    def test_missing_path(self):
        with tempfile.TemporaryDirectory() as d:
            result = run_cli(Path(d) / "missing.csv", "--json")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout)["status"], "error")

    def test_bad_encoding_and_empty_template(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "other.csv"
            path.write_bytes(b"ip\n\xff\n")
            result = run_cli(path, "--lang", "en")
            self.assertEqual(result.returncode, 2)
            self.assertIn("UTF-8", result.stderr)
        result = run_cli(ROOT / "data" / "template.csv")
        self.assertEqual(result.returncode, 2)
        self.assertIn("tidak berisi data", result.stderr)


if __name__ == "__main__":
    unittest.main()
