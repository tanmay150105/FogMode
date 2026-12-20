
"""Evaluate and rank caller-supplied alternative connecting trains.

Ranking is based on connection safety first, then the transfer buffer that
remains in the worst-case arrival scenario. No live railway data, seat
availability, or booking capability is implied by these results.
"""

from datetime import datetime, timedelta, timezone

from backend.risk_engine import calculate_connection_risk


_STATUS_RANK = {
    "safe": 0,
    "at_risk": 1,
    "likely_missed": 2,
}


def _parse_datetime(value: str) -> datetime:
    """Parse ISO time and normalize naive values to UTC for stable ordering."""
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _recommendation_for(status: str) -> str:
    return {
        "safe": "recommend",
        "at_risk": "warn",
        "likely_missed": "reject",
    }.get(status, "reject")


def _reason_for(status: str, best: float, worst: float,
                transfer_minutes: int) -> str:
    if status == "safe":
        return (
            f"Safer transfer: even in the worst-case arrival scenario, "
            f"{worst:.1f} min remain after the {transfer_minutes} min transfer. "
            f"Best-case buffer is {best:.1f} min."
        )
    if status == "at_risk":
        return (
            f"Tight transfer: best-case buffer is {best:.1f} min and "
            f"worst-case buffer is {worst:.1f} min after the "
            f"{transfer_minutes} min transfer. A delay could cause a miss."
        )
    return (
        f"Insufficient transfer time: even the best-case buffer is "
        f"{best:.1f} min after the {transfer_minutes} min transfer."
    )


def _ranking_reason(item: dict, position: int, previous: dict | None) -> str:
    if position == 1:
        if item["status"] == "safe":
            return "Top option: safe status with the strongest worst-case transfer buffer."
        if item["status"] == "at_risk":
            return "Best available option, but the transfer remains at risk."
        return "Highest-ranked of the supplied options, but none has a safe transfer."

    if item["status"] != previous["status"]:
        return (
            f"Ranked below the previous option because its connection status "
            f"is {item['status']} rather than {previous['status']}."
        )

    buffer_difference = previous["worst_case_buffer"] - item["worst_case_buffer"]
    if buffer_difference > 0:
        return (
            f"Same risk category as the option above, but has "
            f"{buffer_difference:.1f} min less worst-case transfer buffer."
        )

    return "Same risk category and buffer; ranked later by departure time."


def evaluate_alternatives(
    estimated_arrival: datetime,
    transfer_minutes: int,
    uncertainty_minutes: int,
    candidates: list[dict],
    current_connecting_train_number: str | None = None,
) -> dict:
    """Evaluate candidates and rank the safest options first.

    Ordering:
      1. Connection status: safe, at_risk, then likely_missed.
      2. Larger worst-case transfer buffer.
      3. Larger best-case transfer buffer.
      4. Earlier estimated departure as a deterministic tie-breaker.

    The current connecting train is excluded when its number is supplied.
    """
    if transfer_minutes < 0 or uncertainty_minutes < 0:
        raise ValueError("Time values cannot be negative")

    if estimated_arrival.tzinfo is None:
        estimated_arrival = estimated_arrival.replace(tzinfo=timezone.utc)
    else:
        estimated_arrival = estimated_arrival.astimezone(timezone.utc)

    evaluated = []

    for candidate in candidates:
        train_number = str(candidate["train_number"])

        if (
            current_connecting_train_number
            and train_number == str(current_connecting_train_number)
        ):
            continue

        scheduled_dep = _parse_datetime(candidate["scheduled_departure"])
        delay_minutes = candidate.get("delay_minutes", 0)

        if candidate.get("estimated_departure"):
            effective_dep = _parse_datetime(candidate["estimated_departure"])
        else:
            effective_dep = scheduled_dep + timedelta(minutes=delay_minutes)

        risk = calculate_connection_risk(
            estimated_arrival=estimated_arrival,
            connecting_departure=effective_dep,
            transfer_minutes=transfer_minutes,
            uncertainty_minutes=uncertainty_minutes,
        )

        status = risk["status"]
        best = risk["best_case_buffer"]
        worst = risk["worst_case_buffer"]

        evaluated.append({
            "train_number": train_number,
            "name": candidate["name"],
            "scheduled_departure": scheduled_dep.isoformat(),
            "estimated_departure": effective_dep.isoformat(),
            "delay_minutes": delay_minutes,
            "recommendation": _recommendation_for(status),
            "best_case_buffer": best,
            "worst_case_buffer": worst,
            "status": status,
            "feasible": status in ("safe", "at_risk"),
            "reason": _reason_for(status, best, worst, transfer_minutes),
            "availability_confirmed": False,
            "_departure_sort": effective_dep,
        })

    # Prefer the strongest transfer margin within each risk category.
    # Earlier departure is only a tie-breaker.
    evaluated.sort(key=lambda item: (
        _STATUS_RANK.get(item["status"], 99),
        -item["worst_case_buffer"],
        -item["best_case_buffer"],
        item["_departure_sort"],
        item["train_number"],
    ))

    previous = None
    for position, item in enumerate(evaluated, start=1):
        item["rank"] = position
        item["ranking_reason"] = _ranking_reason(
            item, position, previous
        )
        item.pop("_departure_sort", None)
        previous = item

    feasible_count = sum(1 for item in evaluated if item["feasible"])

    return {
        "total_candidates": len(evaluated),
        "feasible_count": feasible_count,
        "data_source": "user_provided",
        "booking_supported": False,
        "ranking_method": [
            "connection_status: safe, at_risk, likely_missed",
            "largest_worst_case_transfer_buffer",
            "largest_best_case_transfer_buffer",
            "earliest_estimated_departure_as_tiebreaker",
        ],
        "note": (
            "Suggestions are dynamically ranked from supplied train times only. "
            "Seat availability and booking are not confirmed."
        ),
        "alternatives": evaluated,
    }

