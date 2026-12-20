#!/usr/bin/env python3
"""
FogMode end-to-end disruption scenario runner.

Usage:
    python3 fogmode_scenario.py

Optional:
    python3 fogmode_scenario.py --base-url http://127.0.0.1:8000

The script creates a NEW monitored journey. It does NOT delete journeys or
change monitoring state. It writes fogmode_scenario_report.json in the
current directory.
"""

import argparse
import json
import sys
import urllib.error
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path


def iso_time(day, hour, minute):
    """Return an ISO-8601 timestamp with India Standard Time offset."""
    return f"{day}T{hour:02d}:{minute:02d}:00+05:30"


def find_journey_id(data):
    """Try common response shapes without assuming one exact response schema."""
    if isinstance(data, dict):
        for key in ("journey_id", "journeyId"):
            value = data.get(key)
            if value is not None:
                return str(value)

        # Common FastAPI response shape: {"journey": {"id": "..."}}
        for key in ("journey", "data", "result"):
            if key in data:
                found = find_journey_id(data[key])
                if found:
                    return found

        # A top-level id is a reasonable fallback for a create response.
        value = data.get("id")
        if value is not None:
            return str(value)

    if isinstance(data, list):
        for item in data:
            found = find_journey_id(item)
            if found:
                return found

    return None


class FogModeRunner:
    def __init__(self, base_url):
        self.base_url = base_url.rstrip("/")
        self.report = {
            "project": "Fog Mode API",
            "scenario": "Missed connection, alternative evaluation, and notifications",
            "started_at": datetime.now().astimezone().isoformat(),
            "base_url": self.base_url,
            "journey_date": None,
            "journey_id": None,
            "steps": [],
            "notes": [
                "Train names, numbers, and times are demonstration inputs, not live railway data.",
                "The script does not book or rebook tickets.",
                "The script does not delete the created journey."
            ]
        }

    def request(self, name, method, path, payload=None):
        url = self.base_url + path
        headers = {"Accept": "application/json"}
        body = None

        if payload is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(payload).encode("utf-8")

        entry = {
            "step": name,
            "method": method,
            "url": url,
            "request": payload,
        }

        req = urllib.request.Request(
            url=url,
            data=body,
            headers=headers,
            method=method
        )

        try:
            with urllib.request.urlopen(req, timeout=30) as response:
                raw = response.read().decode("utf-8", errors="replace")
                status = response.status
                content_type = response.headers.get("Content-Type", "")
                try:
                    parsed = json.loads(raw) if raw else None
                except json.JSONDecodeError:
                    parsed = {"raw_text": raw}

                entry.update({
                    "ok": 200 <= status < 300,
                    "status_code": status,
                    "content_type": content_type,
                    "response": parsed
                })

        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", errors="replace")
            try:
                parsed = json.loads(raw) if raw else None
            except json.JSONDecodeError:
                parsed = {"raw_text": raw}

            entry.update({
                "ok": False,
                "status_code": exc.code,
                "error": "HTTPError",
                "response": parsed
            })

        except Exception as exc:
            entry.update({
                "ok": False,
                "error": type(exc).__name__,
                "message": str(exc)
            })

        self.report["steps"].append(entry)

        status_text = (
            f"HTTP {entry['status_code']}"
            if "status_code" in entry
            else entry.get("error", "ERROR")
        )
        print(f"[{'PASS' if entry['ok'] else 'FAIL'}] {name}: {status_text}")

        return entry

    def run(self):
        journey_day = (date.today() + timedelta(days=1)).isoformat()
        self.report["journey_date"] = journey_day

        print("\n" + "=" * 68)
        print("FOGMODE END-TO-END DISRUPTION SCENARIO")
        print("=" * 68)
        print(f"API: {self.base_url}")
        print(f"Journey date: {journey_day}")
        print("Demo route: Delhi -> Rewari -> Jaipur")
        print("")

        # The scheduled arrival is 10:30, connection departure is 11:00.
        journey_request = {
            "journey_date": journey_day,
            "first_train": {
                "train_number": "12015",
                "name": "Delhi-Rewari Express (demo)",
                "scheduled_arrival": iso_time(journey_day, 10, 30),
                "delay_minutes": 0
            },
            "connecting_train": {
                "train_number": "19702",
                "name": "Rewari-Jaipur Express (demo)",
                "scheduled_departure": iso_time(journey_day, 11, 0),
                "delay_minutes": 0
            },
            "transfer_minutes": 30,
            "uncertainty_minutes": 5
        }

        # 1. Check the initial connection.
        self.request(
            "1. Check initial connection",
            "POST",
            "/check-connection",
            journey_request
        )

        # 2. Create a monitored journey.
        monitor_result = self.request(
            "2. Start journey monitoring",
            "POST",
            "/journeys/monitor",
            journey_request
        )

        journey_id = find_journey_id(monitor_result.get("response"))
        self.report["journey_id"] = journey_id

        # 3. Retrieve journey list, useful even if create response has an
        # unexpected shape.
        journeys_result = self.request(
            "3. List monitored journeys",
            "GET",
            "/journeys"
        )

        if not journey_id and journeys_result.get("ok"):
            journey_id = find_journey_id(journeys_result.get("response"))
            self.report["journey_id"] = journey_id

        if not journey_id:
            self.report["blocked"] = (
                "Could not identify journey_id from the monitoring response "
                "or journey list. Later journey-specific requests were not run."
            )
            print("\nSTOP: Could not identify journey_id.")
            print("Please upload the report; the create/list responses will help diagnose it.")
            self.finish()
            return

        print(f"\nJourney ID: {journey_id}\n")
        jid = urllib.parse.quote(journey_id, safe="")

        # 4. Read the created journey.
        self.request(
            "4. Get created journey",
            "GET",
            f"/journeys/{jid}"
        )

        # 5. Simulate first-train delay: arrival moves from 10:30 to 11:15.
        first_train_update = {
            "journey_date": journey_day,
            "train_type": "first",
            "estimated_time": iso_time(journey_day, 11, 15),
            "delay_minutes": 45
        }
        self.request(
            "5. Apply first-train delay update",
            "PATCH",
            "/trains/12015/update",
            first_train_update
        )

        # 6. Inspect status and event history after the disruption.
        self.request(
            "6. Get monitoring status after delay",
            "GET",
            f"/journeys/{jid}/status"
        )
        self.request(
            "7. Get journey event history",
            "GET",
            f"/journeys/{jid}/events"
        )

        # 7. Attach three caller-supplied candidate trains.
        candidates = [
            {
                "train_number": "19704",
                "name": "Rewari-Jaipur Express A (demo)",
                "scheduled_departure": iso_time(journey_day, 11, 30),
                "delay_minutes": 0
            },
            {
                "train_number": "19706",
                "name": "Rewari-Jaipur Express B (demo)",
                "scheduled_departure": iso_time(journey_day, 12, 0),
                "delay_minutes": 0
            },
            {
                "train_number": "19708",
                "name": "Rewari-Jaipur Express C (demo)",
                "scheduled_departure": iso_time(journey_day, 12, 15),
                "delay_minutes": 0
            }
        ]

        self.request(
            "8. Save alternative connecting trains",
            "POST",
            f"/journeys/{jid}/alternatives",
            {"candidates": candidates}
        )

        # 8. Ask the backend to evaluate the saved candidates against the
        # first train's latest estimated arrival.
        self.request(
            "9. Evaluate saved journey alternatives",
            "GET",
            f"/journeys/{jid}/alternatives"
        )

        # 9. Independently test stateless ranking with a delayed candidate.
        # This tests the documented /alternatives/rank contract without
        # assuming that /trains/{number}/update updates saved candidates.
        rank_request = {
            "estimated_arrival": iso_time(journey_day, 11, 15),
            "transfer_minutes": 30,
            "uncertainty_minutes": 5,
            "current_connecting_train_number": "19702",
            "candidates": [
                candidates[0],
                {
                    "train_number": "19706",
                    "name": "Rewari-Jaipur Express B (demo, delayed)",
                    "scheduled_departure": iso_time(journey_day, 12, 0),
                    "delay_minutes": 20
                },
                candidates[2]
            ]
        }
        self.request(
            "10. Rank alternatives with one delayed candidate",
            "POST",
            "/alternatives/rank",
            rank_request
        )

        # 10. Retrieve notifications, both all and unread-only.
        self.request(
            "11. List notifications for this journey",
            "GET",
            f"/notifications?journey_id={jid}"
        )
        self.request(
            "12. List unread notifications",
            "GET",
            f"/notifications?journey_id={jid}&unread_only=true"
        )

        print("\n" + "-" * 68)
        print("SCENARIO COMPLETE")
        print("The report contains every request, HTTP status, and response body.")
        print("No ticket was booked and no journey was deleted.")
        self.finish()

    def finish(self):
        self.report["finished_at"] = datetime.now().astimezone().isoformat()
        total = len(self.report["steps"])
        passed = sum(1 for step in self.report["steps"] if step.get("ok"))
        failed = total - passed
        self.report["summary"] = {
            "total_requests": total,
            "passed": passed,
            "failed": failed
        }

        output = Path("fogmode_scenario_report.json").resolve()
        output.write_text(
            json.dumps(self.report, indent=2, ensure_ascii=False),
            encoding="utf-8"
        )

        print(f"\nRequests: {passed} passed / {failed} failed / {total} total")
        print(f"Report saved to: {output}")
        print("Upload fogmode_scenario_report.json in this chat.")


def main():
    parser = argparse.ArgumentParser(
        description="Run a FogMode end-to-end train disruption scenario."
    )
    parser.add_argument(
        "--base-url",
        default="http://127.0.0.1:8000",
        help="FastAPI base URL (default: http://127.0.0.1:8000)"
    )
    args = parser.parse_args()

    runner = FogModeRunner(args.base_url)
    runner.run()


if __name__ == "__main__":
    # urllib.parse is imported here to keep the script's imports explicit.
    import urllib.parse
    main()
