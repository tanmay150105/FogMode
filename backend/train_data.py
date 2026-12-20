"""Train estimate providers and connection-data normalization.

The API and monitoring loop consume one stable get_connection_data() shape.
Today, stored user-provided and explicitly simulated estimates are supported.
A live railway adapter can implement TrainDataProvider later without changing
risk calculation or the monitoring loop.
"""

from datetime import datetime, timedelta, timezone
from typing import Protocol

DEFAULT_STALE_AFTER_MINUTES = 30
SUPPORTED_DATA_SOURCES = {"user_provided", "simulated"}


class TrainDataProvider(Protocol):
    """Contract for adapters that supply estimates for a pair of trains."""

    name: str

    def get_connection_data(
        self,
        first_train: dict,
        connecting_train: dict,
        last_updated_at: str | None = None,
        stale_after_minutes: int = DEFAULT_STALE_AFTER_MINUTES,
    ) -> dict:
        ...


def _parse_iso(timestamp: str | None) -> datetime | None:
    if not timestamp:
        return None
    try:
        dt = datetime.fromisoformat(timestamp)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except (TypeError, ValueError):
        return None


def _build_connection_data(
    first_train: dict,
    connecting_train: dict,
    last_updated_at: str | None,
    stale_after_minutes: int,
    provider_name: str,
) -> dict:
    scheduled_arrival = datetime.fromisoformat(first_train["scheduled_arrival"])
    scheduled_departure = datetime.fromisoformat(connecting_train["scheduled_departure"])

    estimated_arrival = (
        datetime.fromisoformat(first_train["estimated_arrival"])
        if first_train.get("estimated_arrival")
        else scheduled_arrival + timedelta(minutes=first_train["delay_minutes"])
    )
    estimated_departure = (
        datetime.fromisoformat(connecting_train["estimated_departure"])
        if connecting_train.get("estimated_departure")
        else scheduled_departure + timedelta(minutes=connecting_train["delay_minutes"])
    )

    first_source = first_train.get("data_source") or "user_provided"
    connecting_source = connecting_train.get("data_source") or "user_provided"
    sources = {first_source, connecting_source}
    if not sources.issubset(SUPPORTED_DATA_SOURCES):
        unsupported = sorted(sources - SUPPORTED_DATA_SOURCES)
        raise ValueError(f"Unsupported train data source(s): {', '.join(unsupported)}")

    data_source = next(iter(sources)) if len(sources) == 1 else "mixed"
    parsed_updated = _parse_iso(last_updated_at)
    now_utc = datetime.now(timezone.utc)
    if parsed_updated is None:
        is_stale = False
        age_minutes = None
    else:
        age_minutes = round((now_utc - parsed_updated).total_seconds() / 60, 1)
        is_stale = age_minutes > stale_after_minutes

    return {
        "first_train": first_train["name"],
        "connecting_train": connecting_train["name"],
        "first_train_number": first_train["train_number"],
        "connecting_train_number": connecting_train["train_number"],
        "estimated_arrival": estimated_arrival,
        "connecting_departure": estimated_departure,
        "delay_minutes": first_train["delay_minutes"],
        "connecting_delay_minutes": connecting_train["delay_minutes"],
        "simulated": "simulated" in sources,
        "data_source": data_source,
        "data_sources": {
            "first_train": first_source,
            "connecting_train": connecting_source,
        },
        "provider": provider_name,
        "last_updated_at": last_updated_at,
        "data_age_minutes": age_minutes,
        "is_stale": is_stale,
        "stale_after_minutes": stale_after_minutes,
    }


class StoredEstimateProvider:
    """Reads estimates already stored on the journey (no external polling)."""

    name = "stored_estimates"

    def get_connection_data(self, first_train, connecting_train,
                            last_updated_at=None,
                            stale_after_minutes=DEFAULT_STALE_AFTER_MINUTES):
        return _build_connection_data(
            first_train, connecting_train, last_updated_at,
            stale_after_minutes, self.name,
        )


class SimulatedEstimateProvider:
    """Reads estimates explicitly marked as simulated; it invents no updates."""

    name = "simulated_estimates"

    def get_connection_data(self, first_train, connecting_train,
                            last_updated_at=None,
                            stale_after_minutes=DEFAULT_STALE_AFTER_MINUTES):
        sources = {
            first_train.get("data_source", "user_provided"),
            connecting_train.get("data_source", "user_provided"),
        }
        if "simulated" not in sources:
            raise ValueError("SimulatedEstimateProvider requires a simulated train estimate")
        return _build_connection_data(
            first_train, connecting_train, last_updated_at,
            stale_after_minutes, self.name,
        )


_STORED_PROVIDER = StoredEstimateProvider()
_SIMULATED_PROVIDER = SimulatedEstimateProvider()


def get_connection_data(
    first_train,
    connecting_train,
    last_updated_at: str | None = None,
    stale_after_minutes: int = DEFAULT_STALE_AFTER_MINUTES,
):
    """Compatibility facade used by API, monitoring and alternatives code."""
    sources = {
        first_train.get("data_source", "user_provided"),
        connecting_train.get("data_source", "user_provided"),
    }
    provider = _SIMULATED_PROVIDER if "simulated" in sources else _STORED_PROVIDER
    return provider.get_connection_data(
        first_train,
        connecting_train,
        last_updated_at=last_updated_at,
        stale_after_minutes=stale_after_minutes,
    )
