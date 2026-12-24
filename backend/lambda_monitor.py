import json
import os
from datetime import datetime, timezone

import boto3

from backend.monitor import (
    _latest_update_timestamp,
    record_risk_evaluation,
)
from backend.risk_engine import calculate_connection_risk
from backend.train_data import get_connection_data
from backend.storage import (
    load_journeys,
    get_journey,
    update_journey,
)


REGION = os.getenv("AWS_REGION", "ap-south-1")
TOPIC_ARN = os.environ["SNS_TOPIC_ARN"]

sns = boto3.client("sns", region_name=REGION)


def lambda_handler(event, context):
    checked = 0
    transitions = 0
    stale_skipped = 0
    notifications_sent = 0
    errors = []

    # Get journey IDs, then fetch each latest version before processing.
    journey_ids = list(load_journeys().keys())

    for journey_id in journey_ids:
        try:
            journey, version = get_journey(journey_id)

            if journey is None:
                continue

            if not journey.get("monitoring", True):
                continue

            if not isinstance(journey.get("first_train"), dict):
                continue

            if not isinstance(journey.get("connecting_train"), dict):
                continue

            train_data = get_connection_data(
                journey["first_train"],
                journey["connecting_train"],
                last_updated_at=_latest_update_timestamp(journey),
            )

            checked += 1

            # Capture existing notifications before risk evaluation.
            previous_notification_ids = {
                note["notification_id"]
                for note in journey.get("notifications", [])
            }

            if train_data["is_stale"]:
                journey["last_checked_at"] = (
                    datetime.now(timezone.utc).isoformat()
                )

                journey["data_freshness"] = {
                    "data_source": train_data["data_source"],
                    "simulated": train_data["simulated"],
                    "last_updated_at": train_data["last_updated_at"],
                    "data_age_minutes": train_data["data_age_minutes"],
                    "is_stale": True,
                }

                stale_skipped += 1

            else:
                risk = calculate_connection_risk(
                    estimated_arrival=train_data["estimated_arrival"],
                    connecting_departure=train_data["connecting_departure"],
                    transfer_minutes=journey["transfer_minutes"],
                    uncertainty_minutes=journey["uncertainty_minutes"],
                )

                changed, event_record = record_risk_evaluation(
                    journey_id=journey_id,
                    journey=journey,
                    train_data=train_data,
                    risk=risk,
                    triggered_by="aws_lambda_monitor",
                )

                if changed and event_record:
                    if event_record["event_type"] == "risk_transition":
                        transitions += 1

            # Identify newly created notifications.
            new_notifications = [
                note
                for note in journey.get("notifications", [])
                if note["notification_id"] not in previous_notification_ids
            ]

            # Save using conditional version update.
            # If the API changed the journey meanwhile, this fails safely.
            update_journey(
                journey_id,
                journey,
                version,
            )

            # Publish only after the journey update succeeds.
            for notification in new_notifications:
                sns.publish(
                    TopicArn=TOPIC_ARN,
                    Subject=f"FogMode: {notification['severity'].upper()}",
                    Message=json.dumps(notification),
                )

                notifications_sent += 1

        except Exception as error:
            errors.append({
                "journey_id": journey_id,
                "error": str(error),
            })

    return {
        "statusCode": 200,
        "body": {
            "checked": checked,
            "transitions": transitions,
            "stale_skipped": stale_skipped,
            "notifications_sent": notifications_sent,
            "errors": errors,
        },
    }

