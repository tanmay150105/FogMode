import asyncio
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from uuid import uuid4
from fastapi import FastAPI, HTTPException, Query
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from backend.monitor import (MONITOR_INTERVAL_SECONDS,run_monitoring_cycle,record_risk_evaluation)
from backend.risk_engine import calculate_connection_risk
from backend.storage import load_journeys, save_journeys
from backend.train_data import get_connection_data
from backend.alternatives import evaluate_alternatives


# Load previously saved journeys when the API starts.
MONITORED_JOURNEYS = load_journeys()
MONITOR_DIAGNOSTICS = {
    "running": False,
    "last_cycle_at": None,
    "last_checked": 0,
    "last_transitions": 0,
    "total_cycles": 0,
    "last_error": None,
}


async def tracked_monitor_loop(interval_seconds=MONITOR_INTERVAL_SECONDS):
    MONITOR_DIAGNOSTICS["running"] = True

    try:
        while True:
            try:
                result = run_monitoring_cycle(MONITORED_JOURNEYS)

                MONITOR_DIAGNOSTICS.update({
                    "last_cycle_at": datetime.now(timezone.utc).isoformat(),
                    "last_checked": result["checked"],
                    "last_transitions": result["transitions"],
                    "total_cycles": MONITOR_DIAGNOSTICS["total_cycles"] + 1,
                    "last_error": None,
                })

            except Exception as exc:
                MONITOR_DIAGNOSTICS["last_error"] = str(exc)

            await asyncio.sleep(interval_seconds)

    except asyncio.CancelledError:
        raise

    finally:
        MONITOR_DIAGNOSTICS["running"] = False


@asynccontextmanager
async def lifespan(app: FastAPI):
    monitor_task = asyncio.create_task(
        tracked_monitor_loop(MONITOR_INTERVAL_SECONDS)
    )

    try:
        yield
    finally:
        monitor_task.cancel()

        try:
            await monitor_task
        except asyncio.CancelledError:
            pass

app = FastAPI(
    title="Fog Mode API",
    description="Smart train connection protection assistant",
    version="1.1",
    lifespan=lifespan,
)


class FirstTrainInput(BaseModel):
    train_number: str
    name: str
    scheduled_arrival: datetime
    delay_minutes: int = Field(default=0, ge=0, le=600)


class ConnectingTrainInput(BaseModel):
    train_number: str
    name: str
    scheduled_departure: datetime
    delay_minutes: int = Field(default=0, ge=0, le=600)


class JourneyRequest(BaseModel):
    journey_date: date
    first_train: FirstTrainInput
    connecting_train: ConnectingTrainInput
    transfer_minutes: int = Field(ge=0)
    uncertainty_minutes: int = Field(default=5, ge=0)


class TrainUpdate(BaseModel):
    journey_date: date
    train_type: str = Field(pattern="^(first|connecting)$")
    estimated_time: datetime | None = None
    delay_minutes: int | None = Field(default=None, ge=0, le=600)


class CandidateTrainInput(BaseModel):
    train_number: str
    name: str
    scheduled_departure: datetime
    delay_minutes: int = Field(default=0, ge=0, le=600)
    estimated_departure: datetime | None = None


class AlternativeRankRequest(BaseModel):
    estimated_arrival: datetime
    transfer_minutes: int = Field(ge=0)
    uncertainty_minutes: int = Field(default=5, ge=0)
    candidates: list[CandidateTrainInput]
    current_connecting_train_number: str | None = None


class JourneyAlternativesInput(BaseModel):
    candidates: list[CandidateTrainInput]


@app.get("/")
def home():
    return {
        "message": "Fog Mode API is running",
        "data_source": "user_provided",
        "background_monitoring": True,
        "monitor_interval_seconds": MONITOR_INTERVAL_SECONDS,
    }

@app.get("/monitor/health")
def monitor_health():
    return {
        **MONITOR_DIAGNOSTICS,
        "interval_seconds": MONITOR_INTERVAL_SECONDS,
        "monitored_journeys": sum(
            1 for journey in MONITORED_JOURNEYS.values()
            if journey.get("monitoring", True)
        ),
    }

@app.post("/check-connection")
def check_connection(journey: JourneyRequest):
    try:
        train_data = get_connection_data(
            journey.first_train.model_dump(mode="json"),
            journey.connecting_train.model_dump(mode="json"),
        )

        risk = calculate_connection_risk(
            estimated_arrival=train_data["estimated_arrival"],
            connecting_departure=train_data["connecting_departure"],
            transfer_minutes=journey.transfer_minutes,
            uncertainty_minutes=journey.uncertainty_minutes,
        )

        return {
            "journey": {
                "first_train": train_data["first_train"],
                "connecting_train": train_data["connecting_train"],
                "estimated_arrival": train_data["estimated_arrival"],
                "connecting_departure": train_data["connecting_departure"],
                "delay_minutes": train_data["delay_minutes"],
                "connecting_delay_minutes": train_data["connecting_delay_minutes"],
            },
            "risk": risk,
            "data_source": train_data["data_source"],
            "simulated": train_data["simulated"],
        }

    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error))


@app.post("/journeys/monitor")
def start_monitoring(journey: JourneyRequest):
    try:
        created_at = datetime.now(timezone.utc).isoformat()
        first_train = journey.first_train.model_dump(mode="json")
        connecting_train = journey.connecting_train.model_dump(mode="json")
        first_train["estimated_arrival"] = (
            datetime.fromisoformat(first_train["scheduled_arrival"])
            + timedelta(minutes=first_train["delay_minutes"])
        ).isoformat()
        connecting_train["estimated_departure"] = (
            datetime.fromisoformat(connecting_train["scheduled_departure"])
            + timedelta(minutes=connecting_train["delay_minutes"])
        ).isoformat()

        train_data = get_connection_data(
            first_train,
            connecting_train,
            last_updated_at=created_at,
        )

        risk = calculate_connection_risk(
            estimated_arrival=train_data["estimated_arrival"],
            connecting_departure=train_data["connecting_departure"],
            transfer_minutes=journey.transfer_minutes,
            uncertainty_minutes=journey.uncertainty_minutes,
        )

        journey_id = str(uuid4())
        new_journey = {
            "journey_date": journey.journey_date.isoformat(),
            "first_train": first_train,
            "connecting_train": connecting_train,
            "transfer_minutes": journey.transfer_minutes,
            "uncertainty_minutes": journey.uncertainty_minutes,
            "history": [],
            "events": [],
            "notifications": [],
            "update_logs": [],
            "monitoring": True,
            "created_at": created_at,
        }

        record_risk_evaluation(
            journey_id=journey_id,
            journey=new_journey,
            train_data=train_data,
            risk=risk,
            triggered_by="initial_assessment",
            checked_at=created_at,
        )

        MONITORED_JOURNEYS[journey_id] = new_journey
        save_journeys(MONITORED_JOURNEYS)

        return {
            "message": "Journey monitoring started",
            "journey_id": journey_id,
            "first_train": train_data["first_train"],
            "connecting_train": train_data["connecting_train"],
            "monitoring": True,
            "initial_status": risk["status"],
            "risk": risk,
            "data_source": train_data["data_source"],
        }

    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error))

@app.get("/journeys")
def list_journeys():
    result = []

    for journey_id, journey in MONITORED_JOURNEYS.items():
        first_train = journey["first_train"]
        connecting_train = journey["connecting_train"]

        if isinstance(first_train, dict):
            first_train_name = first_train["name"]
            first_train_number = first_train["train_number"]
            connecting_train_name = connecting_train["name"]
            connecting_train_number = connecting_train["train_number"]
        else:
            first_train_name = first_train
            first_train_number = first_train
            connecting_train_name = connecting_train
            connecting_train_number = connecting_train

        latest_status = (
            journey["history"][-1]["status"]
            if journey["history"]
            else "not_checked"
        )

        result.append({
            "journey_id": journey_id,
            "first_train": first_train_name,
            "first_train_number": first_train_number,
            "connecting_train": connecting_train_name,
            "connecting_train_number": connecting_train_number,
            "created_at": journey["created_at"],
            "latest_status": latest_status,
            "monitoring": journey.get("monitoring", True),
            "history_entries": len(journey["history"]),
            "event_entries": len(journey.get("events", [])),
            "notification_entries": len(journey.get("notifications", [])),
            "update_entries": len(journey.get("update_logs", [])),
        })

    return {
        "total_journeys": len(result),
        "journeys": result,
    }


@app.get("/journeys/{journey_id}")
def get_journey(journey_id: str):
    journey = MONITORED_JOURNEYS.get(journey_id)

    if journey is None:
        raise HTTPException(status_code=404, detail="Journey not found")

    return {
        "journey_id": journey_id,
        **journey,
    }


@app.post("/journeys/{journey_id}/stop")
def stop_monitoring(journey_id: str):
    journey = MONITORED_JOURNEYS.get(journey_id)

    if journey is None:
        raise HTTPException(status_code=404, detail="Journey not found")

    if not journey.get("monitoring", True):
        raise HTTPException(
            status_code=409,
            detail="Monitoring is already stopped",
        )

    journey["monitoring"] = False
    journey["stopped_at"] = datetime.now(timezone.utc).isoformat()

    save_journeys(MONITORED_JOURNEYS)

    return {
        "message": "Journey monitoring stopped",
        "journey_id": journey_id,
        "monitoring": False,
        "stopped_at": journey["stopped_at"],
    }


@app.post("/journeys/{journey_id}/resume")
def resume_monitoring(journey_id: str):
    journey = MONITORED_JOURNEYS.get(journey_id)

    if journey is None:
        raise HTTPException(status_code=404, detail="Journey not found")

    if journey.get("monitoring", True):
        raise HTTPException(
            status_code=409,
            detail="Journey is already being monitored",
        )

    journey["monitoring"] = True
    journey["resumed_at"] = datetime.now(timezone.utc).isoformat()

    save_journeys(MONITORED_JOURNEYS)

    return {
        "message": "Journey monitoring resumed",
        "journey_id": journey_id,
        "monitoring": True,
        "resumed_at": journey["resumed_at"],
    }


@app.delete("/journeys/{journey_id}")
def delete_journey(journey_id: str):
    journey = MONITORED_JOURNEYS.get(journey_id)

    if journey is None:
        raise HTTPException(status_code=404, detail="Journey not found")

    del MONITORED_JOURNEYS[journey_id]
    save_journeys(MONITORED_JOURNEYS)

    return {
        "message": "Journey deleted successfully",
        "journey_id": journey_id,
    }

@app.delete("/storage")
def clear_storage():
    deleted_count = len(MONITORED_JOURNEYS)

    MONITORED_JOURNEYS.clear()
    save_journeys(MONITORED_JOURNEYS)

    return {
        "message": "All storage cleared successfully",
        "deleted_journeys": deleted_count,
        "remaining_journeys": len(MONITORED_JOURNEYS),
    }

@app.patch("/trains/{train_number}/update")
def update_train(train_number: str, update: TrainUpdate):
    updated_at = datetime.now(timezone.utc).isoformat()
    affected = []

    for journey_id, journey in MONITORED_JOURNEYS.items():
        if not journey.get("monitoring", True):
            continue

        if journey.get("journey_date") != update.journey_date.isoformat():
            continue

        train = journey.get(f"{update.train_type}_train")
        if not isinstance(train, dict):
            continue

        if train["train_number"] != train_number:
            continue

        estimated_key = (
            "estimated_arrival"
            if update.train_type == "first"
            else "estimated_departure"
        )
        scheduled_key = (
            "scheduled_arrival"
            if update.train_type == "first"
            else "scheduled_departure"
        )

        previous_estimate = train.get(estimated_key)
        previous_delay = train["delay_minutes"]
        scheduled_time = datetime.fromisoformat(train[scheduled_key])

        if update.delay_minutes is not None:
            train["delay_minutes"] = update.delay_minutes

        if update.estimated_time is not None:
            new_estimate = update.estimated_time
        else:
            new_estimate = scheduled_time + timedelta(
                minutes=train["delay_minutes"]
            )

        train[estimated_key] = new_estimate.isoformat()

        train_data = get_connection_data(
            journey["first_train"],
            journey["connecting_train"],
            last_updated_at=updated_at,
        )

        risk = calculate_connection_risk(
            estimated_arrival=train_data["estimated_arrival"],
            connecting_departure=train_data["connecting_departure"],
            transfer_minutes=journey["transfer_minutes"],
            uncertainty_minutes=journey["uncertainty_minutes"],
        )

        previous_status = (
            journey["history"][-1]["status"]
            if journey["history"]
            else None
        )
        status_changed = (
            previous_status is not None
            and previous_status != risk["status"]
        )

        update_log = {
            "updated_at": updated_at,
            "train_number": train_number,
            "train_type": update.train_type,
            "previous_estimate": previous_estimate,
            "new_estimate": new_estimate.isoformat(),
            "previous_delay": previous_delay,
            "new_delay": train["delay_minutes"],
            "source": "user",
        }
        journey.setdefault("update_logs", []).append(update_log)

        # Record transition event + notification if status changed or initial
        changed, _event = record_risk_evaluation(
            journey_id=journey_id,
            journey=journey,
            train_data=train_data,
            risk=risk,
            triggered_by="train_update",
            checked_at=updated_at,
        )

        # Keep existing test behavior: always append snapshot on explicit train_update
        if not changed:
            snapshot = {
                "checked_at": updated_at,
                "status": risk["status"],
                "best_case_buffer": risk["best_case_buffer"],
                "worst_case_buffer": risk["worst_case_buffer"],
                "delay_minutes": train_data["delay_minutes"],
                "connecting_delay_minutes": train_data["connecting_delay_minutes"],
                "triggered_by": "train_update",
            }
            journey["history"].append(snapshot)

        affected.append({
            "journey_id": journey_id,
            "status": risk["status"],
            "status_changed": status_changed,
            "risk": risk,
        })

    if not affected:
        raise HTTPException(
            status_code=404,
            detail="No active journeys found for this train, date and train type",
        )

    save_journeys(MONITORED_JOURNEYS)

    return {
        "message": "Train updated and affected journeys recalculated",
        "train_number": train_number,
        "journey_date": update.journey_date.isoformat(),
        "updated_at": updated_at,
        "affected_journeys": len(affected),
        "journeys": affected,
    }


@app.get("/journeys/{journey_id}/status")
def get_monitoring_status(journey_id: str):
    journey = MONITORED_JOURNEYS.get(journey_id)

    if journey is None:
        raise HTTPException(
            status_code=404,
            detail="Monitored journey not found",
        )

    if not journey.get("monitoring", True):
        raise HTTPException(
            status_code=409,
            detail="Monitoring is stopped for this journey",
        )

    try:
        if isinstance(journey["first_train"], str):
            raise HTTPException(
                status_code=409,
                detail="This is an older journey format. Its train data is no longer available.",
            )

        update_logs = journey.get("update_logs", [])
        last_updated_at = (
            update_logs[-1]["updated_at"]
            if update_logs
            else journey.get("created_at")
        )

        train_data = get_connection_data(
            journey["first_train"],
            journey["connecting_train"],
            last_updated_at=last_updated_at,
        )

        risk = calculate_connection_risk(
            estimated_arrival=train_data["estimated_arrival"],
            connecting_departure=train_data["connecting_departure"],
            transfer_minutes=journey["transfer_minutes"],
            uncertainty_minutes=journey["uncertainty_minutes"],
        )

        current_status = risk["status"]
        previous_status = (
            journey["history"][-1]["status"]
            if journey["history"]
            else None
        )
        status_changed = (
            previous_status is not None
            and previous_status != current_status
        )

        checked_at = datetime.now(timezone.utc).isoformat()
        changed, _event = record_risk_evaluation(
            journey_id=journey_id,
            journey=journey,
            train_data=train_data,
            risk=risk,
            triggered_by="status_check",
            checked_at=checked_at,
        )
        if changed:
            save_journeys(MONITORED_JOURNEYS)

        return {
            "journey_id": journey_id,
            "monitoring": True,
            "status_changed": status_changed,
            "journey": {
                "first_train": train_data["first_train"],
                "connecting_train": train_data["connecting_train"],
                "estimated_arrival": train_data["estimated_arrival"],
                "connecting_departure": train_data["connecting_departure"],
                "delay_minutes": train_data["delay_minutes"],
                "connecting_delay_minutes": train_data["connecting_delay_minutes"],
            },
            "risk": risk,
            "freshness": {
                "data_source": train_data["data_source"],
                "simulated": train_data["simulated"],
                "last_updated_at": train_data["last_updated_at"],
                "data_age_minutes": train_data["data_age_minutes"],
                "is_stale": train_data["is_stale"],
            },
            "history": journey["history"],
            "events": journey.get("events", []),
            "data_source": train_data["data_source"],
        }

    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error))


@app.get("/journeys/{journey_id}/events")
def get_journey_events(journey_id: str):
    journey = MONITORED_JOURNEYS.get(journey_id)
    if journey is None:
        raise HTTPException(status_code=404, detail="Journey not found")

    events = journey.get("events", [])
    return {
        "journey_id": journey_id,
        "total_events": len(events),
        "events": events,
    }


@app.get("/notifications")
def list_notifications(
    journey_id: str | None = Query(default=None),
    unread_only: bool = Query(default=False),
):
    results = []

    for jid, journey in MONITORED_JOURNEYS.items():
        if journey_id and jid != journey_id:
            continue
        for note in journey.get("notifications", []):
            if unread_only and note.get("read", False):
                continue
            results.append(note)

    results.sort(key=lambda n: n["created_at"], reverse=True)
    return {
        "total_notifications": len(results),
        "unread_count": sum(1 for n in results if not n.get("read", False)),
        "notifications": results,
    }


@app.post("/notifications/{notification_id}/read")
def mark_notification_read(notification_id: str):
    for journey in MONITORED_JOURNEYS.values():
        for note in journey.get("notifications", []):
            if note["notification_id"] == notification_id:
                note["read"] = True
                save_journeys(MONITORED_JOURNEYS)
                return {
                    "message": "Notification marked as read",
                    "notification_id": notification_id,
                    "read": True,
                }

    raise HTTPException(status_code=404, detail="Notification not found")

@app.post("/alternatives/rank")
def rank_alternatives(payload: AlternativeRankRequest):
    """Stateless dynamic ranking of caller-supplied alternative connecting trains."""
    return evaluate_alternatives(
        estimated_arrival=payload.estimated_arrival,
        transfer_minutes=payload.transfer_minutes,
        uncertainty_minutes=payload.uncertainty_minutes,
        candidates=[c.model_dump(mode="json") for c in payload.candidates],
        current_connecting_train_number=payload.current_connecting_train_number,
    )


@app.post("/journeys/{journey_id}/alternatives")
def save_journey_alternatives(journey_id: str, payload: JourneyAlternativesInput):
    """Attach caller-supplied candidate connecting trains to a monitored journey."""
    journey = MONITORED_JOURNEYS.get(journey_id)
    if journey is None:
        raise HTTPException(status_code=404, detail="Journey not found")

    if not isinstance(journey.get("first_train"), dict):
        raise HTTPException(
            status_code=409,
            detail="Cannot attach alternatives to a legacy journey record.",
        )

    candidates = [c.model_dump(mode="json") for c in payload.candidates]
    journey["candidate_alternatives"] = candidates
    save_journeys(MONITORED_JOURNEYS)

    return {
        "message": "Candidate alternatives saved",
        "journey_id": journey_id,
        "total_candidates": len(candidates),
    }


@app.get("/journeys/{journey_id}/alternatives")
def get_journey_alternatives(journey_id: str):
    """
    Dynamically evaluate and rank candidate connecting trains attached to a journey
    against the first train's latest estimated arrival.
    """
    journey = MONITORED_JOURNEYS.get(journey_id)
    if journey is None:
        raise HTTPException(status_code=404, detail="Journey not found")

    if not isinstance(journey.get("first_train"), dict):
        raise HTTPException(
            status_code=409,
            detail="Legacy journey record does not contain structured train data.",
        )

    train_data = get_connection_data(
        journey["first_train"],
        journey["connecting_train"],
    )
    candidates = journey.get("candidate_alternatives", [])

    result = evaluate_alternatives(
        estimated_arrival=train_data["estimated_arrival"],
        transfer_minutes=journey["transfer_minutes"],
        uncertainty_minutes=journey["uncertainty_minutes"],
        candidates=candidates,
        current_connecting_train_number=train_data["connecting_train_number"],
    )

    return {
        "journey_id": journey_id,
        "first_train_estimated_arrival": train_data["estimated_arrival"].isoformat(),
        **result,
    }

app.mount(
    "/app",
    StaticFiles(directory="frontend", html=True),
    name="frontend",
)
