import json
import os
from decimal import Decimal
from pathlib import Path
from threading import RLock
from botocore.exceptions import ClientError

DATA_FILE = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "journeys.json"
)

_json_lock = RLock()


def _storage_mode():
    return os.getenv("FOGMODE_STORAGE", "json").lower()

def _get_dynamodb_table():
    import boto3

    region = (
        os.getenv("AWS_REGION")
        or os.getenv("AWS_DEFAULT_REGION")
        or "ap-south-1"
    )

    table_name = os.getenv(
        "DYNAMODB_TABLE_NAME",
        "FogModeJourneys",
    )

    dynamodb = boto3.resource("dynamodb", region_name=region)
    return dynamodb.Table(table_name)

def _to_dynamodb(value):
    if isinstance(value, float):
        return Decimal(str(value))

    if isinstance(value, dict):
        return {
            key: _to_dynamodb(item)
            for key, item in value.items()
        }

    if isinstance(value, list):
        return [_to_dynamodb(item) for item in value]

    return value

def _from_dynamodb(value):
    if isinstance(value, Decimal):
        if value % 1 == 0:
            return int(value)
        return float(value)

    if isinstance(value, dict):
        return {
            key: _from_dynamodb(item)
            for key, item in value.items()
        }

    if isinstance(value, list):
        return [_from_dynamodb(item) for item in value]

    return value

# ---------- JSON storage ----------

def _load_from_json():
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)

    if not DATA_FILE.exists():
        return {}

    try:
        with DATA_FILE.open("r", encoding="utf-8") as file:
            return json.load(file)

    except json.JSONDecodeError as error:
        raise RuntimeError(
            f"Invalid journey JSON: {error}"
        )

def _save_to_json(journeys):
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)

    temporary_file = DATA_FILE.with_suffix(".tmp")

    with temporary_file.open("w", encoding="utf-8") as file:
        json.dump(journeys, file, indent=4)

    temporary_file.replace(DATA_FILE)

# ---------- Common storage operations ----------

def load_journeys():
    """Load all journeys."""

    if _storage_mode() == "dynamodb":
        table = _get_dynamodb_table()
        journeys = {}

        response = table.scan()

        while True:
            for item in response.get("Items", []):
                journeys[item["journey_id"]] = _from_dynamodb(
                    item["journey"]
                )

            last_key = response.get("LastEvaluatedKey")

            if not last_key:
                break

            response = table.scan(
                ExclusiveStartKey=last_key
            )

        return journeys

    with _json_lock:
        return _load_from_json()

def get_journey(journey_id):
    """
    Return (journey, version).
    Return (None, None) if the journey does not exist.
    """

    if _storage_mode() == "dynamodb":
        table = _get_dynamodb_table()

        response = table.get_item(
            Key={"journey_id": journey_id}
        )

        item = response.get("Item")

        if not item:
            return None, None

        return (
            _from_dynamodb(item["journey"]),
            int(item.get("version", 0)),
        )

    with _json_lock:
        journeys = _load_from_json()
        journey = journeys.get(journey_id)

        if journey is None:
            return None, None

        return journey, 0


def create_journey(journey_id, journey):
    """Create a new journey without replacing an existing one."""

    if _storage_mode() == "dynamodb":
        table = _get_dynamodb_table()

        try:
            table.put_item(
                Item={
                    "journey_id": journey_id,
                    "journey": _to_dynamodb(journey),
                    "version": 1,
                },
                ConditionExpression="attribute_not_exists(journey_id)",
            )

        except ClientError as error:
            if error.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise ValueError("Journey already exists") from error
            raise

        return 1

    with _json_lock:
        journeys = _load_from_json()

        if journey_id in journeys:
            raise ValueError("Journey already exists")

        journeys[journey_id] = journey
        _save_to_json(journeys)

        return 0


def update_journey(journey_id, journey, expected_version):
    """
    Update a journey only if its version has not changed.

    Returns the new version.
    Raises ValueError if the journey changed or disappeared.
    """

    if _storage_mode() == "dynamodb":
        table = _get_dynamodb_table()
        new_version = expected_version + 1

        try:
            if expected_version == 0:
                condition = (
                    "attribute_exists(journey_id) AND attribute_not_exists(#version)"
                )
                values = None
            else:
                condition = "attribute_exists(journey_id) AND #version = :expected"
                values = {":expected": expected_version}

            kwargs = {
                "Key": {"journey_id": journey_id},
                "UpdateExpression": (
                    "SET #journey = :journey, #version = :new_version"
                ),
                "ConditionExpression": condition,
                "ExpressionAttributeNames": {
                    "#journey": "journey",
                    "#version": "version",
                },
                "ExpressionAttributeValues": {
                    ":journey": _to_dynamodb(journey),
                    ":new_version": new_version,
                },
            }

            if values:
                kwargs["ExpressionAttributeValues"].update(values)

            table.update_item(**kwargs)

        except ClientError as error:
            if error.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise ValueError(
                    "Journey was modified by another process. Reload and retry."
                ) from error
            raise

        return new_version

    with _json_lock:
        journeys = _load_from_json()

        if journey_id not in journeys:
            raise ValueError("Journey not found")

        journeys[journey_id] = journey
        _save_to_json(journeys)

        return 0


def delete_journey(journey_id, expected_version):
    """Delete only the expected version of a journey."""

    if _storage_mode() == "dynamodb":
        table = _get_dynamodb_table()

        try:
            if expected_version == 0:
                condition = (
                    "attribute_exists(journey_id) AND attribute_not_exists(#version)"
                )
                values = None
            else:
                condition = "attribute_exists(journey_id) AND #version = :expected"
                values = {":expected": expected_version}

            kwargs = {
                "Key": {"journey_id": journey_id},
                "ConditionExpression": condition,
                "ExpressionAttributeNames": {
                    "#version": "version"
                },
            }

            if values:
                kwargs["ExpressionAttributeValues"] = values

            table.delete_item(**kwargs)

        except ClientError as error:
            if error.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise ValueError(
                    "Journey changed or no longer exists."
                ) from error
            raise

        return

    with _json_lock:
        journeys = _load_from_json()

        if journey_id not in journeys:
            raise ValueError("Journey not found")

        del journeys[journey_id]
        _save_to_json(journeys)

