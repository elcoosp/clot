#!/usr/bin/env python3
"""In-memory mock of the Blood Bank JSON API for demos and frontend checks.

    python3 mock_api.py [--port 8080]

Implements the endpoint contract documented in README.md with CORS enabled, the standard blood
compatibility matrix, and a small seed dataset. Restart to reset state.
"""
from __future__ import annotations

from argparse import ArgumentParser
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock
from urllib.parse import parse_qs, urlparse
import json

GROUPS = ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"]
COMPONENTS = ["whole", "plasma", "platelets"]
STATUSES = ["available", "reserved", "transfused", "expired"]
DAY_MS = 86_400_000
MAX_BODY = 1_048_576


def now_ms() -> int:
    return int(datetime.now(timezone.utc).timestamp() * 1000)


def antigens(group: str) -> tuple[frozenset[str], bool]:
    abo = "".join(ch for ch in group if ch in "AB")
    return frozenset(abo), group.endswith("+")


def compatible(donor_group: str, recipient_group: str) -> bool:
    donor_abo, donor_rh = antigens(donor_group)
    recipient_abo, recipient_rh = antigens(recipient_group)
    return donor_abo <= recipient_abo and (donor_rh <= recipient_rh)


class Store:
    def __init__(self) -> None:
        self.lock = Lock()
        self.donors: list[dict] = []
        self.units: list[dict] = []
        self.patients: list[dict] = []
        self.transfusions: list[dict] = []
        self.seed()

    def seed(self) -> None:
        self.donors = [
            self._donor(1, "Ada Lovelace", "ada@example.org", "O-", "+33 6 00 00 00 01"),
            self._donor(2, "Grace Hopper", "grace@example.org", "A+", "+33 6 00 00 00 02"),
            self._donor(3, "Alan Turing", "alan@example.org", "AB+", None),
        ]
        self.patients = [
            self._patient(1, "Linus Pauling", "AB+", "City Hospital"),
            self._patient(2, "Rosalind Franklin", "A+", "City Hospital"),
        ]
        base = now_ms()
        self.units = [
            self._unit(1, "BU-0001", 1, "O-", "whole", 450, base - 2 * DAY_MS, base + 33 * DAY_MS, "available"),
            self._unit(2, "BU-0002", 2, "A+", "whole", 450, base - 4 * DAY_MS, base + 3 * DAY_MS, "available"),
            self._unit(3, "BU-0003", 1, "O-", "plasma", 200, base - 1 * DAY_MS, base + 55 * DAY_MS, "available"),
        ]

    @staticmethod
    def _donor(ident, name, email, group, phone, stamp=None):
        stamp = stamp or now_ms()
        return {
            "id": ident, "name": name, "email": email, "blood_group": group, "phone": phone,
            "last_donation_at": None, "created_at": stamp, "updated_at": stamp, "version": 1,
            "deleted_at": None,
        }

    @staticmethod
    def _patient(ident, name, group, hospital):
        stamp = now_ms()
        return {
            "id": ident, "name": name, "blood_group": group, "hospital": hospital,
            "created_at": stamp, "updated_at": stamp, "deleted_at": None,
        }

    @staticmethod
    def _unit(ident, code, donor_id, group, component, volume, collected_at, expires_at, status):
        stamp = now_ms()
        return {
            "id": ident, "code": code, "donor_id": donor_id, "blood_group": group,
            "component": component, "volume_ml": volume, "collected_at": collected_at,
            "expires_at": expires_at, "status": status, "created_at": stamp,
            "updated_at": stamp, "version": 1,
        }

    def stock(self) -> list[dict]:
        now = now_ms()
        rows = []
        for group in GROUPS:
            available = [
                u for u in self.units
                if u["blood_group"] == group and u["status"] == "available" and u["expires_at"] > now
            ]
            rows.append({
                "blood_group": group, "units": len(available),
                "volume_ml": sum(u["volume_ml"] for u in available),
            })
        return rows

    def expiring(self, days: int) -> list[dict]:
        now = now_ms()
        limit = now + days * DAY_MS
        return sorted(
            (
                u for u in self.units
                if u["status"] == "available" and now < u["expires_at"] <= limit
            ),
            key=lambda u: u["expires_at"],
        )


STORE = Store()


def has_control(value: str) -> bool:
    return any(ord(ch) < 32 or ord(ch) == 127 for ch in value)


def text_field(body: dict, name: str, required: bool = True, limit: int = 200) -> str | None:
    value = body.get(name)
    if value is None:
        if required:
            raise ValueError(f"field `{name}` is required")
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"field `{name}` must be a non-empty string")
    if has_control(value):
        raise ValueError(f"field `{name}` must not contain control characters")
    value = value.strip()
    if len(value.encode("utf-8")) > limit:
        raise ValueError(f"field `{name}` is too long")
    return value


def int_field(body: dict, name: str, required: bool = True, positive: bool = False) -> int | None:
    value = body.get(name)
    if value is None:
        if required:
            raise ValueError(f"field `{name}` is required")
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"field `{name}` must be an integer")
    if positive and value <= 0:
        raise ValueError(f"field `{name}` must be positive")
    return value


def group_field(body: dict, name: str = "blood_group") -> str:
    value = text_field(body, name, limit=8)
    if value not in GROUPS:
        raise ValueError(f"field `{name}` must be one of {', '.join(GROUPS)}")
    return value


def email_field(body: dict) -> str:
    value = text_field(body, "email", limit=254)
    parts = value.split("@")
    if len(parts) != 2 or not parts[0] or not parts[1] or "." not in parts[1] or " " in value:
        raise ValueError("field `email` must be a valid address")
    return value


class TooLarge(Exception):
    pass


class Handler(BaseHTTPRequestHandler):
    server_version = "BloodBankMock/1.0"

    def cors(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Accept")

    def reply(self, status: int, payload=None, headers: dict | None = None) -> None:
        data = b"" if payload is None else json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.cors()
        if payload is not None:
            self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def error(self, status: int, message: str, headers: dict | None = None) -> None:
        self.reply(status, {"error": message}, headers)

    def body(self) -> dict:
        raw_length = self.headers.get("Content-Length") or "0"
        try:
            length = int(raw_length)
        except ValueError:
            raise ValueError("invalid Content-Length") from None
        if length < 0:
            raise ValueError("invalid Content-Length")
        if length > MAX_BODY:
            raise TooLarge()
        raw = self.rfile.read(length) if length else b""
        if not raw:
            return {}
        try:
            parsed = json.loads(raw)
        except (json.JSONDecodeError, UnicodeDecodeError):
            raise ValueError("request body is not valid JSON") from None
        if not isinstance(parsed, dict):
            raise ValueError("request body must be a JSON object")
        return parsed

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.cors()
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def method_not_allowed(self) -> None:
        self.error(405, "method not allowed", {"Allow": "GET, POST, OPTIONS"})

    def do_PUT(self) -> None:
        self.method_not_allowed()

    def do_PATCH(self) -> None:
        self.method_not_allowed()

    def do_DELETE(self) -> None:
        self.method_not_allowed()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path, query = parsed.path.rstrip("/") or "/", parse_qs(parsed.query)
        with STORE.lock:
            if path == "/donors":
                group = (query.get("blood_group") or [None])[0]
                if group is not None and group not in GROUPS:
                    return self.error(422, f"blood_group must be one of {', '.join(GROUPS)}")
                donors = [d for d in STORE.donors if d["deleted_at"] is None]
                if group is not None:
                    donors = [d for d in donors if d["blood_group"] == group]
                return self.reply(200, sorted(donors, key=lambda d: d["id"]))
            if path == "/patients":
                patients = [p for p in STORE.patients if p["deleted_at"] is None]
                return self.reply(200, sorted(patients, key=lambda p: p["id"]))
            if path == "/units":
                units = list(STORE.units)
                status = (query.get("status") or [None])[0]
                if status is not None:
                    if status not in STATUSES:
                        return self.error(422, f"status must be one of {', '.join(STATUSES)}")
                    units = [u for u in units if u["status"] == status]
                group = (query.get("blood_group") or [None])[0]
                if group is not None:
                    if group not in GROUPS:
                        return self.error(422, f"blood_group must be one of {', '.join(GROUPS)}")
                    units = [u for u in units if u["blood_group"] == group]
                return self.reply(200, sorted(units, key=lambda u: u["id"]))
            if path == "/stock":
                return self.reply(200, STORE.stock())
            if path == "/expiring":
                try:
                    days = int((query.get("days") or ["7"])[0])
                except ValueError:
                    return self.error(422, "days must be an integer")
                if not 0 < days <= 365:
                    return self.error(422, "days must be between 1 and 365")
                return self.reply(200, STORE.expiring(days))
            if path == "/transfusions":
                return self.reply(200, sorted(STORE.transfusions, key=lambda t: t["id"], reverse=True))
            if path == "/health":
                return self.reply(200, {"status": "ok"})
        self.error(404, f"unknown endpoint GET {path}")

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        media = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
        if media != "application/json":
            return self.error(415, "Content-Type must be application/json")
        try:
            body = self.body()
        except TooLarge:
            return self.error(413, "request body is too large")
        except ValueError as error:
            return self.error(400, str(error))

        with STORE.lock:
            if path == "/donors":
                return self.create_donor(body)
            if path == "/patients":
                return self.create_patient(body)
            if path == "/units":
                return self.create_unit(body)
            if path == "/transfusions":
                return self.create_transfusion(body)
        self.error(404, f"unknown endpoint POST {path}")

    def create_donor(self, body: dict) -> None:
        try:
            name = text_field(body, "name", limit=200)
            email = email_field(body)
            group = group_field(body)
            phone = text_field(body, "phone", required=False, limit=40)
            stamp = now_ms()
            donor = STORE._donor(len(STORE.donors) + 1, name, email, group, phone, stamp)
        except ValueError as error:
            return self.error(422, str(error))
        if any(d["email"].lower() == donor["email"].lower() for d in STORE.donors):
            return self.error(409, "a donor with this email already exists")
        STORE.donors.append(donor)
        self.reply(201, donor)

    def create_patient(self, body: dict) -> None:
        try:
            name = text_field(body, "name", limit=200)
            group = group_field(body)
            hospital = text_field(body, "hospital", required=False, limit=120)
        except ValueError as error:
            return self.error(422, str(error))
        patient = STORE._patient(len(STORE.patients) + 1, name, group, hospital)
        STORE.patients.append(patient)
        self.reply(201, patient)

    def create_unit(self, body: dict) -> None:
        try:
            code = text_field(body, "code", limit=60)
            donor_id = int_field(body, "donor_id", positive=True)
            group = group_field(body)
            component = text_field(body, "component", limit=20)
            if component not in COMPONENTS:
                raise ValueError(f"field `component` must be one of {', '.join(COMPONENTS)}")
            volume = int_field(body, "volume_ml", positive=True)
            collected_at = int_field(body, "collected_at")
            expires_at = int_field(body, "expires_at")
            if expires_at <= collected_at:
                raise ValueError("expires_at must be after collected_at")
        except ValueError as error:
            return self.error(422, str(error))
        if any(u["code"] == code for u in STORE.units):
            return self.error(409, "a unit with this code already exists")
        donor = next((d for d in STORE.donors if d["id"] == donor_id), None)
        if donor is None:
            return self.error(422, "donor_id does not name an existing donor")
        if donor["deleted_at"] is not None:
            return self.error(422, "donor is soft-deleted")
        if donor["blood_group"] != group:
            return self.error(422, "blood_group must match the donor's blood group")
        stamp = now_ms()
        unit = STORE._unit(len(STORE.units) + 1, code, donor_id, group, component, volume, collected_at, expires_at, "available")
        unit["created_at"] = unit["updated_at"] = stamp
        STORE.units.append(unit)
        if donor["last_donation_at"] is None or collected_at > donor["last_donation_at"]:
            donor["last_donation_at"] = collected_at
        donor["updated_at"] = stamp
        self.reply(201, unit)

    def create_transfusion(self, body: dict) -> None:
        try:
            unit_id = int_field(body, "unit_id", positive=True)
            patient_id = int_field(body, "patient_id", positive=True)
            notes = text_field(body, "notes", required=False, limit=500)
            # `transfused_at` is accepted for contract compatibility and ignored: the server stamps it.
            int_field(body, "transfused_at", required=False)
            transfused_at = now_ms()
        except ValueError as error:
            return self.error(422, str(error))
        unit = next((u for u in STORE.units if u["id"] == unit_id), None)
        if unit is None:
            return self.error(404, "unit not found")
        if unit["status"] != "available":
            return self.error(409, f"unit {unit['code']} is {unit['status']}, not available")
        if unit["expires_at"] <= now_ms():
            return self.error(409, f"unit {unit['code']} is expired")
        patient = next((p for p in STORE.patients if p["id"] == patient_id), None)
        if patient is None:
            return self.error(404, "patient not found")
        if patient["deleted_at"] is not None:
            return self.error(422, "patient is soft-deleted")
        if not compatible(unit["blood_group"], patient["blood_group"]):
            return self.error(422, f"{unit['blood_group']} unit is incompatible with {patient['blood_group']} patient")
        transfusions = STORE.transfusions
        transfusion = {
            "id": (max((t["id"] for t in transfusions), default=0) + 1),
            "unit_id": unit_id, "patient_id": patient_id, "transfused_at": transfused_at, "notes": notes,
            "created_at": transfused_at, "updated_at": transfused_at,
        }
        transfusions.append(transfusion)
        unit["status"] = "transfused"
        unit["updated_at"] = now_ms()
        unit["version"] += 1
        self.reply(201, transfusion)

    def log_message(self, fmt: str, *args) -> None:
        print(f"[mock_api] {self.address_string()} {fmt % args}", flush=True)


def main() -> None:
    parser = ArgumentParser(description="Blood Bank in-memory mock API")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"Blood Bank mock API on http://{args.host}:{args.port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
