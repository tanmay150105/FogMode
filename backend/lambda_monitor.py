
import json
import os
from datetime import datetime, timezone
from decimal import Decimal

import boto3

from backend.monitor import (
    _latest_update_timestamp,
    record_risk_evaluation,
)
from backend.risk_engine import calculate_connection_risk
from backend.train_data import get_connection_data


REGION = os.getenv("AWS_REGION", "ap-south-1")
TABLE_NAME = os.getenv("DYNAMODB_TABLE_NAME", "FogModeJourneys")
TOPIC_ARN = os.environ["SNS_TOPIC_ARN"]

dynamodb = boto3.resource("dynamodb", region_name=REGION)
table = dynamodb.Table(TABLE_NAME)

sns = boto3.client("sns", region_name=REGION)


def to_dynamodb(value):
    if isinstance(value, float):
        return Decimal(str(value))

    if isinstance(value, dict):
        return {
            key: to_dynamodb(item)
            for key, item in value.items()
        }

    if isinstance(value, list):
        return [to_dynamodb(item) for item in value]

    return value

def from_dynamodb(value):
    if isinstance(value, Decimal):
        if value % 1 == 0:
            return int(value)
        return float(value)

    if isinstance(value, dict):
        return {
            key: from_dynamodb(item)
            for key, item in value.items()
        }

    if isinstance(value, list):
        return [from_dynamodb(item) for item in value]

    return value


def load_all_journeys():
    journeys = []
    response = table.scan()

    while True:
        journeys.extend(response.get("Items", []))

        last_key = response.get("LastEvaluatedKey")
        if not last_key:
            break

        response = table.scan(
            ExclusiveStartKey=last_key
        )

    return journeys


def lambda_handler(event, context):
    checked = 0
    transitions = 0
    stale_skipped = 0
    notifications_sent = 0
    errors = []

    for item in load_all_journeys():
        journey_id = item["journey_id"]
        journey = from_dynamodb(item["journey"])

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
                previous_notification_ids = {
                    note["notification_id"]
                    for note in journey.get("notifications", [])
                }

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

                new_notifications = [
                    note
                    for note in journey.get("notifications", [])
                    if note["notification_id"] not in previous_notification_ids
                ]

                for notification in new_notifications:
                    sns.publish(
                        TopicArn=TOPIC_ARN,
                        Subject=f"FogMode: {notification['severity'].upper()}",
                        Message=json.dumps(notification),
                    )
                    notifications_sent += 1

            table.put_item(
                Item={
                    "journey_id": journey_id,
                    "journey": to_dynamodb(journey),
                }
            )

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

