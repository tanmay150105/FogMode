from datetime import datetime


def calculate_connection_risk(
    estimated_arrival: datetime,
    connecting_departure: datetime,
    transfer_minutes: int,
    uncertainty_minutes: int = 0
):
    if transfer_minutes < 0 or uncertainty_minutes < 0:
        raise ValueError("Time values cannot be negative")

    earliest_arrival = estimated_arrival.timestamp() - (
        uncertainty_minutes * 60
    )

    latest_arrival = estimated_arrival.timestamp() + (
        uncertainty_minutes * 60
    )

    departure = connecting_departure.timestamp()
    transfer_seconds = transfer_minutes * 60

    best_case_buffer = (
        departure - earliest_arrival - transfer_seconds
    ) / 60

    worst_case_buffer = (
        departure - latest_arrival - transfer_seconds
    ) / 60

    if best_case_buffer <= 0:
        status = "likely_missed"
    elif worst_case_buffer < 20:
        status = "at_risk"
    else:
        status = "safe"

    return {
        "best_case_buffer": best_case_buffer,
        "worst_case_buffer": worst_case_buffer,
        "status": status
    }
