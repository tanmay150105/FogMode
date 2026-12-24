import asyncio
import os
from datetime import datetime, timezone
from uuid import uuid4
from backend.risk_engine import calculate_connection_risk
from backend.storage import load_journeys, get_journey, update_journey
from backend.train_data import get_connection_data

MONITOR_INTERVAL_SECONDS = int(os.getenv("MONITOR_INTERVAL_SECONDS", "15"))

def _latest_update_timestamp(journey: dict) -> str | None:
    update_logs = journey.get("update_logs", [])
    if update_logs:
        return update_logs[-1].get("updated_at")
    return journey.get("created_at")


def _build_notification_message(
    journey: dict,
    previous_status: str | None,
    new_status: str,
    risk: dict,
) -> tuple[str, str]:
    first_name = journey["first_train"]["name"]
    conn_name = journey["connecting_train"]["name"]
    best = risk["best_case_buffer"]
    worst = risk["worst_case_buffer"]

    if new_status == "likely_missed":
        severity = "critical"
        message = (
            f"LIKELY MISSED: {first_name} -> {conn_name}. "
            f"Best-case buffer is {best:.1f} min, worst-case is {worst:.1f} min. "
            f"Check alternative connections immediately."
        )
    elif new_status == "at_risk":
        severity = "warning"
        transition = (
            f"{previous_status} -> at_risk" if previous_status else "at_risk"
        )
        message = (
            f"AT RISK ({transition}): {first_name} -> {conn_name}. "
            f"Buffers: best {best:.1f} min / worst {worst:.1f} min."
        )
    else:
        severity = "info"
        message = (
            f"SAFE: {first_name} -> {conn_name} recovered "
            f"({previous_status} -> safe). "
            f"Buffers: best {best:.1f} min / worst {worst:.1f} min."
        )

    return severity, message


def record_risk_evaluation(
    journey_id: str,
    journey: dict,
    train_data: dict,
    risk: dict,
    triggered_by: str,
    checked_at: str | None = None,
) -> tuple[bool, dict | None]:
    """
    Records a risk transition event and notification ONLY when the journey
    status is evaluated for the first time or meaningfully changes.

    Returns (changed_or_initialized, event_or_none).
    """
    timestamp = checked_at or datetime.now(timezone.utc).isoformat()
    current_status = risk["status"]

    history = journey.setdefault("history", [])
    events = journey.setdefault("events", [])
    notifications = journey.setdefault("notifications", [])

    previous_status = history[-1]["status"] if history else None
    is_initial = previous_status is None
    status_changed = previous_status is not None and previous_status != current_status

    journey["last_checked_at"] = timestamp
    journey["data_freshness"] = {
        "data_source": train_data["data_source"],
        "simulated": train_data["simulated"],
        "last_updated_at": train_data["last_updated_at"],
        "data_age_minutes": train_data["data_age_minutes"],
        "is_stale": train_data["is_stale"],
    }

    if not is_initial and not status_changed:
        return False, None

    snapshot = {
        "checked_at": timestamp,
        "status": current_status,
        "best_case_buffer": risk["best_case_buffer"],
        "worst_case_buffer": risk["worst_case_buffer"],
        "delay_minutes": train_data["delay_minutes"],
        "connecting_delay_minutes": train_data["connecting_delay_minutes"],
        "triggered_by": triggered_by,
    }
    history.append(snapshot)

    event = {
        "event_id": str(uuid4()),
        "journey_id": journey_id,
        "occurred_at": timestamp,
        "event_type": "initial_check" if is_initial else "risk_transition",
        "previous_status": previous_status,
        "new_status": current_status,
        "best_case_buffer": risk["best_case_buffer"],
        "worst_case_buffer": risk["worst_case_buffer"],
        "delay_minutes": train_data["delay_minutes"],
        "connecting_delay_minutes": train_data["connecting_delay_minutes"],
        "triggered_by": triggered_by,
        "is_stale": train_data["is_stale"],
    }
    events.append(event)

    # Emit notification for transitions into at_risk / likely_missed,
    # or recovery back to safe. Avoid spamming on initial safe check.
    if status_changed or current_status in ("at_risk", "likely_missed"):
        severity, message = _build_notification_message(
            journey=journey,
            previous_status=previous_status,
            new_status=current_status,
            risk=risk,
        )
        notification = {
            "notification_id": str(uuid4()),
            "journey_id": journey_id,
            "event_id": event["event_id"],
            "created_at": timestamp,
            "severity": severity,
            "previous_status": previous_status,
            "new_status": current_status,
            "message": message,
            "read": False,
        }
        notifications.append(notification)

    return True, event



def run_monitoring_cycle(monitored_journeys: dict | None = None) -> dict:
    """Evaluate and persist active journeys independently."""
    checked = 0
    transitions = 0
    stale_skipped = 0

    # Always load the latest journeys from storage.
    journeys = load_journeys()

    for journey_id in journeys:
        journey, version = get_journey(journey_id)

        if journey is None:
            continue

        if not journey.get("monitoring", True):
            continue

        if not isinstance(journey.get("first_train"), dict):
            continue

        if not isinstance(journey.get("connecting_train"), dict):
            continue

        try:
            train_data = get_connection_data(
                journey["first_train"],
                journey["connecting_train"],
                last_updated_at=_latest_update_timestamp(journey),
            )

            checked += 1

            if train_data["is_stale"]:
                timestamp = datetime.now(timezone.utc).isoformat()

                journey["last_checked_at"] = timestamp
                journey["data_freshness"] = {
                    "data_source": train_data["data_source"],
                    "simulated": train_data["simulated"],
                    "last_updated_at": train_data["last_updated_at"],
                    "data_age_minutes": train_data["data_age_minutes"],
                    "is_stale": True,
                }

                stale_skipped += 1
                update_journey(journey_id, journey, version)
                continue

            risk = calculate_connection_risk(
                estimated_arrival=train_data["estimated_arrival"],
                connecting_departure=train_data["connecting_departure"],
                transfer_minutes=journey["transfer_minutes"],
                uncertainty_minutes=journey["uncertainty_minutes"],
            )

            changed, event = record_risk_evaluation(
                journey_id=journey_id,
                journey=journey,
                train_data=train_data,
                risk=risk,
                triggered_by="background_monitor",
            )

            if changed:
                update_journey(journey_id, journey, version)

                if event and event["event_type"] == "risk_transition":
                    transitions += 1

        except (ValueError, KeyError):
            continue

    return {
        "checked": checked,
        "transitions": transitions,
        "stale_skipped": stale_skipped,
    }

async def monitor_loop(monitored_journeys: dict, interval_seconds: int = MONITOR_INTERVAL_SECONDS):
    """Lightweight asyncio background loop running while the FastAPI server is alive."""
    try:
        while True:
            run_monitoring_cycle(monitored_journeys)
            await asyncio.sleep(interval_seconds)
    except asyncio.CancelledError:
        return
