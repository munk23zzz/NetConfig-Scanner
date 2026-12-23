"""Offline IPv4 address-plan checks. All row numbers refer to the source CSV."""

import argparse
import csv
import json
import re
import sys
from dataclasses import asdict, dataclass
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path
from typing import TextIO

ALIASES = {
    "ip": ("ip", "address", "ip_address", "alamat_ip"),
    "mask": ("mask", "netmask", "subnet_mask", "prefix", "prefix_length", "masker"),
    "device": ("device", "name", "hostname", "perangkat", "nama_perangkat"),
    "gateway": ("gateway", "default_gateway", "gw", "gerbang"),
    "segment": ("segment", "segmen", "lan"),
    "scope": ("scope", "vrf", "domain", "lingkup"),
}
HEADERS = {alias: key for key, names in ALIASES.items() for alias in names}
# A dotted wildcard such as 0.0.0.255 must not be interpreted as a netmask.
MASKS = {str(IPv4Network((0, n)).netmask): n for n in range(33)}


class PlanError(ValueError):
    """An unreadable CSV or invalid schema, distinct from an addressing issue."""


@dataclass(frozen=True)
class Issue:
    code: str
    line: int
    device: str
    message: str
    related_line: int | None = None


@dataclass(frozen=True)
class Entry:
    line: int
    device: str
    scope: str
    segment: str
    network: IPv4Network


def prefix_length(text: str) -> int:
    if text in MASKS:
        return MASKS[text]
    if re.fullmatch(r"/?(0|[1-9][0-9]?)", text):
        value = int(text.removeprefix("/"))
        if value <= 32:
            return value
    raise ValueError(text)


def reserved(ip: IPv4Address, net: IPv4Network) -> bool:
    """On /31 links both ends are usable. A /32 describes an individual host."""
    return net.prefixlen < 31 and ip in (net.network_address, net.broadcast_address)


def parse_rows(stream: TextIO, lang: str):
    """Yield (physical line number, normalized fields) for each nonempty record."""
    def local(id_text, en_text):
        return id_text if lang == "id" else en_text

    header = stream.readline().removeprefix("\ufeff")
    if not header.strip():
        raise PlanError(local("Header CSV kosong.", "Empty CSV header."))
    sep = max((",", ";", "\t"), key=header.count)
    try:
        names = next(csv.reader([header], delimiter=sep, strict=True))
        names = [re.sub(r"[\s-]+", "_", item.strip().lower()) for item in names]
        names = [HEADERS.get(item, item) for item in names]
        if "" in names or len(names) != len(set(names)):
            raise PlanError(local("Nama kolom kosong atau ganda.", "Empty or duplicate column name."))
        if "ip" not in names:
            raise PlanError(local("Kolom ip wajib ada.", "Missing required column: ip."))
        reader = csv.reader(stream, delimiter=sep, strict=True)
        for values in reader:
            line = reader.line_num + 1
            if any(any(ord(c) < 32 or ord(c) == 127 for c in field) for field in values):
                raise PlanError(local(f"Karakter kontrol di baris {line}.", f"Control character on line {line}."))
            if not values or (len(values) == 1 and not values[0].strip() and len(names) > 1):
                continue
            if len(values) != len(names):
                raise PlanError(local(f"Baris {line}: jumlah kolom tidak sesuai header.",
                                      f"Line {line}: field count does not match the header."))
            yield line, dict(zip(names, (v.strip() for v in values)))
    except csv.Error as exc:
        raise PlanError(local("Format CSV tidak valid.", "Malformed CSV.")) from exc


def check_overlaps(entries: list[Entry], lang: str) -> list[Issue]:
    """Compare distinct CIDRs within each routing domain in at most 32 lookups each."""
    networks = {}
    labels = {}
    segments = {}
    findings = []

    def compare(code, row, other, id_text, en_text):
        findings.append(Issue(code, row.line, row.device,
                              id_text if lang == "id" else en_text, other.line))

    for row in entries:
        key = (row.scope, row.network)
        networks.setdefault(key, row)
        if not row.segment:
            continue
        first = segments.setdefault((row.scope, row.segment), row)
        if first.network != row.network:
            compare("SEGMENT_MISMATCH", row, first,
                    f"Segmen {row.segment} memakai {row.network} dan {first.network}. Periksa IP dan mask.",
                    f"Segment {row.segment} uses {row.network} and {first.network}. Check the IP and mask.")
        owner = labels.setdefault(key, row)
        if owner.segment != row.segment:
            compare("OVERLAP", row, owner,
                    f"{row.network} dipakai oleh segmen {owner.segment} dan {row.segment}.",
                    f"{row.network} is assigned to both {owner.segment} and {row.segment}.")

    # Two aligned IPv4 prefixes overlap only if equal or one contains the other.
    for (scope, net), child in networks.items():
        for prefix in range(net.prefixlen):
            parent = networks.get((scope, net.supernet(new_prefix=prefix)))
            if parent:
                compare("OVERLAP", child, parent,
                        f"{net} berada di dalam {parent.network}. Pisahkan alokasi subnet.",
                        f"{net} is inside {parent.network}. Assign disjoint subnets.")
    return findings


def audit(stream: TextIO, lang: str = "id") -> dict:
    """Read one plan and return a JSON-compatible report. No network access."""
    if lang not in ("id", "en"):
        raise ValueError("lang must be id or en")
    issues = []
    entries = []
    addresses = {}
    count = 0

    for line, row in parse_rows(stream, lang):
        count += 1
        device = row.get("device") or "-"
        scope = row.get("scope", "")
        host, slash, inline = row["ip"].partition("/")
        mask = row.get("mask", "")
        gateway = row.get("gateway", "")

        def flag(code, id_text, en_text, related=None):
            issues.append(Issue(code, line, device, id_text if lang == "id" else en_text, related))

        try:
            ip = IPv4Address(host)
        except ValueError:
            flag("INVALID_IP", "Alamat IPv4 tidak valid.", "Invalid IPv4 address.")
            continue
        previous = addresses.setdefault((scope, ip), line)
        if previous != line:
            flag("DUPLICATE_IP", f"IP {ip} sudah dipakai di lingkup yang sama.",
                 f"IP {ip} is already assigned within this scope.", previous)

        if not slash and not mask:
            flag("MISSING_MASK", "Tambahkan mask atau gunakan IP/prefix.",
                 "Provide a mask or use IP/prefix.")
            continue
        try:
            if slash and not re.fullmatch(r"(0|[1-9][0-9]?)", inline):
                raise ValueError(inline)
            prefix = prefix_length(inline if slash else mask)
            if slash and mask and prefix_length(mask) != prefix:
                flag("MASK_MISMATCH", "Prefix pada IP berbeda dari kolom mask.",
                     "The inline prefix differs from the mask column.")
                continue
        except ValueError:
            flag("INVALID_MASK", "Gunakan /0 sampai /32 atau mask desimal dengan bit 1 berurutan.",
                 "Use /0 through /32 or a contiguous dotted-decimal mask.")
            continue

        net = IPv4Network((ip, prefix), strict=False)
        entries.append(Entry(line, device, scope, row.get("segment", ""), net))
        if reserved(ip, net):
            flag("RESERVED_HOST", f"{ip} adalah alamat network atau broadcast untuk {net}.",
                 f"{ip} is the network or broadcast address of {net}.")
        if not gateway:
            continue
        try:
            gw = IPv4Address(gateway)
        except ValueError:
            flag("INVALID_GATEWAY", "Gateway harus berupa alamat IPv4.", "Gateway must be an IPv4 address.")
            continue
        if gw == ip:
            flag("GATEWAY_SELF", "Gateway sama dengan IP perangkat.",
                 "The gateway is the device's own IP.")
        elif gw not in net:
            flag("GATEWAY_OUTSIDE", f"Gateway {gw} di luar {net}. Periksa IP, mask, dan gateway.",
                 f"Gateway {gw} is outside {net}. Check the IP, mask and gateway.")
        elif reserved(gw, net):
            flag("GATEWAY_RESERVED", f"Gateway {gw} adalah alamat network atau broadcast untuk {net}.",
                 f"Gateway {gw} is the network or broadcast address of {net}.")

    if not count:
        raise PlanError("CSV tidak berisi data." if lang == "id" else "CSV contains no data rows.")
    issues.extend(check_overlaps(entries, lang))
    issues.sort(key=lambda item: (item.line, item.code, item.related_line or 0))
    return {"status": "issues" if issues else "ok", "rows": count,
            "issues": [asdict(issue) for issue in issues]}


def display(report: dict, lang: str) -> str:
    ind = lang == "id"
    label = "baris" if ind else "line"
    items = report["issues"]
    n = report["rows"]
    if ind:
        summary = f"{n} baris diperiksa, {len(items)} temuan."
    else:
        rows = "row" if n == 1 else "rows"
        noun = "issue" if len(items) == 1 else "issues"
        summary = f"{n} {rows} checked, {len(items)} {noun}."
    lines = [summary]
    for issue in items:
        ref = issue["related_line"]
        where = f"{label} {issue['line']}" + (f" / {label} {ref}" if ref else "")
        lines.append(f"[{issue['code']}] {where} ({issue['device']}) — {issue['message']}")
    return "\n".join(lines)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Periksa tabel IPv4 lokal / Check an offline IPv4 plan.")
    parser.add_argument("file", type=Path, help="CSV UTF-8")
    parser.add_argument("--lang", choices=("id", "en"), default="id", help="Bahasa / language")
    parser.add_argument("--json", action="store_true", help="Keluaran JSON / JSON output")
    args = parser.parse_args(argv)
    try:
        with args.file.open(encoding="utf-8-sig", newline="") as stream:
            report = audit(stream, args.lang)
    except (OSError, UnicodeError, PlanError) as exc:
        if isinstance(exc, PlanError):
            message = str(exc)
        elif isinstance(exc, UnicodeError):
            message = "Gunakan CSV UTF-8." if args.lang == "id" else "Use a UTF-8 CSV."
        else:
            message = (f"Tidak dapat membaca berkas: {args.file}" if args.lang == "id"
                       else f"Cannot read file: {args.file}")
        if args.json:
            print(json.dumps({"status": "error", "message": message}, ensure_ascii=False))
        else:
            print(message, file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2, ensure_ascii=False) if args.json else display(report, args.lang))
    return int(bool(report["issues"]))


if __name__ == "__main__":
    sys.exit(main())
