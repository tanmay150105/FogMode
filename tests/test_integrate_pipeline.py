import json
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

BASE_URL = "http://127.0.0.1:8000"

PASSED = 0
FAILED = 0


def request_json(method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    url = f"{BASE_URL}{path}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    headers = {"Content-Type": "application/json"} if body is not None else {}
    req = urllib.request.Request(url, data=data, headers=headers, method=method)

    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as err:
        raw = err.read().decode("utf-8")
        try:
            return err.code, json.loads(raw)
        except json.JSONDecodeError:
            return err.code, {"raw": raw}


def check(name: str, condition: bool, detail: str = "") -> None:
    global PASSED, FAILED
    if condition:
        PASSED += 1
        print(f"  [PASS] {name}")
    else:
        FAILED += 1
        suffix = f" -> {detail}" if detail else ""
        print(f"  [FAIL] {name}{suffix}")


def main() -> None:
    print("=== Fog Mode Integrated Pipeline Test ===")
    print(f"Target: {BASE_URL}\n")

    # 1. Health & background monitor metadata
    print("1. API Health & Background Monitor")
    status, data = request_json("GET", "/")
    check("GET / returns 200", status == 200, f"got {status}")
    check(
        "background_monitoring is True",
        data.get("background_monitoring") is True,
        str(data),
    )
    check(
        "monitor_interval_seconds present",
        isinstance(data.get("monitor_interval_seconds"), int),
        str(data),
    )
    check("data_source is exposed", "data_source" in data, str(data))

    # Build a unique journey far enough in the future so test runs never collide
    journey_date = (datetime.now(timezone.utc) + timedelta(days=7)).date().isoformat()
    first_num = "99001"
    conn_num = "99002"
    scheduled_arr = f"{journey_date}T10:00:00+00:00"
    scheduled_dep = f"{journey_date}T11:00:00+00:00"

    payload = {
        "journey_date": journey_date,
        "first_train": {
            "train_number": first_num,
            "name": "Test Express A",
            "scheduled_arrival": scheduled_arr,
            "delay_minutes": 0,
        },
        "connecting_train": {
            "train_number": conn_num,
            "name": "Test Connection B",
            "scheduled_departure": scheduled_dep,
            "delay_minutes": 0,
        },
        "transfer_minutes": 15,
        "uncertainty_minutes": 5,
    }

    journey_id = None
    try:
        # 2. Stateless check-connection
        print("\n2. Stateless /check-connection")
        status, data = request_json("POST", "/check-connection", payload)
        check("POST /check-connection returns 200", status == 200, f"got {status}")
        check(
            "Initial stateless risk is safe",
            data.get("risk", {}).get("status") == "safe",
            str(data.get("risk")),
        )
        check("simulated flag present", "simulated" in data, str(data))

        # 3. Start monitoring
        print("\n3. Start Monitoring")
        status, data = request_json("POST", "/journeys/monitor", payload)
        check("POST /journeys/monitor returns 200", status == 200, f"got {status}")
        journey_id = data.get("journey_id")
        check("journey_id returned", bool(journey_id), str(data))
        check("monitoring is True", data.get("monitoring") is True, str(data))

        # 4. Initial status & data freshness
        print("\n4. Initial Status Check & Freshness Metadata")
        status, data = request_json("GET", f"/journeys/{journey_id}/status")
        check("GET /status returns 200", status == 200, f"got {status}")
        check(
            "Initial monitored risk is safe",
            data.get("risk", {}).get("status") == "safe",
            str(data.get("risk")),
        )
        freshness = data.get("freshness", {})
        check("freshness.data_source present", "data_source" in freshness, str(freshness))
        check("freshness.is_stale is False", freshness.get("is_stale") is False, str(freshness))
        check("freshness.last_updated_at present", bool(freshness.get("last_updated_at")), str(freshness))

        # 5. Polling must NOT create duplicate history or events when unchanged
        print("\n5. Deduplication on Repeated Polling")
        history_before = len(data.get("history", []))
        events_before = len(data.get("events", []))
        status, data2 = request_json("GET", f"/journeys/{journey_id}/status")
        check("Second GET /status returns 200", status == 200, f"got {status}")
        check(
            "History did not duplicate on unchanged status",
            len(data2.get("history", [])) == history_before,
            f"{history_before} -> {len(data2.get('history', []))}",
        )
        check(
            "Events did not duplicate on unchanged status",
            len(data2.get("events", [])) == events_before,
            f"{events_before} -> {len(data2.get('events', []))}",
        )

        # 6. Transition: safe -> at_risk (delay 30 min: arr 10:30, dep 11:00, transfer 15, uncert 5 => best 20, worst 10)
        print("\n6. Transition: safe -> at_risk")
        update_at_risk = {
            "journey_date": journey_date,
            "train_type": "first",
            "delay_minutes": 30,
        }
        status, data = request_json("PATCH", f"/trains/{first_num}/update", update_at_risk)
        check("PATCH train update (30m) returns 200", status == 200, f"got {status}")
        affected = data.get("journeys", [])
        matching = next((j for j in affected if j["journey_id"] == journey_id), None)
        check("Journey included in affected list", matching is not None, str(affected))
        check(
            "Status transitioned to at_risk",
            matching is not None and matching.get("status") == "at_risk",
            str(matching),
        )
        check(
            "status_changed is True",
            matching is not None and matching.get("status_changed") is True,
            str(matching),
        )

        # 7. Transition: at_risk -> likely_missed (delay 60 min: arr 11:00, dep 11:00, transfer 15, uncert 5 => best -10)
        print("\n7. Transition: at_risk -> likely_missed")
        update_missed = {
            "journey_date": journey_date,
            "train_type": "first",
            "delay_minutes": 60,
        }
        status, data = request_json("PATCH", f"/trains/{first_num}/update", update_missed)
        check("PATCH train update (60m) returns 200", status == 200, f"got {status}")
        affected = data.get("journeys", [])
        matching = next((j for j in affected if j["journey_id"] == journey_id), None)
        check(
            "Status transitioned to likely_missed",
            matching is not None and matching.get("status") == "likely_missed",
            str(matching),
        )

        # 8. Events endpoint
        print("\n8. Risk-Transition Events")
        status, ev_data = request_json("GET", f"/journeys/{journey_id}/events")
        check("GET /events returns 200", status == 200, f"got {status}")
        events = ev_data.get("events", [])
        transitions = [e for e in events if e.get("event_type") == "risk_transition"]
        check("At least 2 risk transitions recorded", len(transitions) >= 2, str(events))
        pairs = [(e["previous_status"], e["new_status"]) for e in transitions]
        check(
            "Recorded safe -> at_risk",
            ("safe", "at_risk") in pairs,
            f"pairs={pairs}",
        )
        check(
            "Recorded at_risk -> likely_missed",
            ("at_risk", "likely_missed") in pairs,
            f"pairs={pairs}",
        )

        # 9. Notifications endpoint + mark as read
        print("\n9. In-App Notifications")
        status, n_data = request_json("GET", f"/notifications?journey_id={journey_id}")
        check("GET /notifications returns 200", status == 200, f"got {status}")
        notes = n_data.get("notifications", [])
        check("At least 2 notifications generated", len(notes) >= 2, str(notes))
        severities = {n.get("severity") for n in notes}
        check(
            "Both warning and critical notifications exist",
            {"warning", "critical"}.issubset(severities),
            f"severities={severities}",
        )

        unread_before = n_data.get("unread_count", 0)
        note_id = notes[0]["notification_id"]
        status, r_data = request_json("POST", f"/notifications/{note_id}/read")
        check("POST /notifications/{id}/read returns 200", status == 200, f"got {status}")
        check("Notification marked read=True", r_data.get("read") is True, str(r_data))

        status, n_after = request_json(
            "GET", f"/notifications?journey_id={journey_id}&unread_only=true"
        )
        check("GET /notifications?unread_only=true returns 200", status == 200, f"got {status}")
        check(
            "unread_count decremented by 1",
            n_after.get("unread_count") == max(0, unread_before - 1),
            f"before={unread_before}, after={n_after.get('unread_count')}",
        )

        # 10. Stop & Resume monitoring
        print("\n10. Stop & Resume Protection")
        status, s_data = request_json("POST", f"/journeys/{journey_id}/stop")
        check("POST /stop returns 200", status == 200, f"got {status}")
        check("monitoring is False", s_data.get("monitoring") is False, str(s_data))

        status, _ = request_json("GET", f"/journeys/{journey_id}/status")
        check("GET /status blocked (409) when stopped", status == 409, f"got {status}")

        status, _ = request_json("POST", f"/journeys/{journey_id}/stop")
        check("Duplicate POST /stop rejected (409)", status == 409, f"got {status}")

        status, res_data = request_json("POST", f"/journeys/{journey_id}/resume")
        check("POST /resume returns 200", status == 200, f"got {status}")
        check("monitoring is True after resume", res_data.get("monitoring") is True, str(res_data))

        # 11. List journeys includes new counters
        print("\n11. List Journeys Counters")
        status, l_data = request_json("GET", "/journeys")
        check("GET /journeys returns 200", status == 200, f"got {status}")
        entry = next(
            (j for j in l_data.get("journeys", []) if j["journey_id"] == journey_id),
            None,
        )
        check("Journey appears in list", entry is not None, str(l_data))
        check(
            "event_entries and notification_entries present",
            entry is not None
            and "event_entries" in entry
            and "notification_entries" in entry,
            str(entry),
        )

    finally:
        # 12. Cleanup test journey so journeys.json stays clean
        if journey_id:
            print("\n12. Cleanup")
            status, d_data = request_json("DELETE", f"/journeys/{journey_id}")
            check("DELETE test journey returns 200", status == 200, f"got {status}")

    print(f"\n=== Summary: {PASSED} passed, {FAILED} failed ===")
    if FAILED > 0:
        sys.exit(1)


if __name__ == "__main__":
    main()
