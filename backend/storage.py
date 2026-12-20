
import json
import os
from decimal import Decimal
from pathlib import Path


DATA_FILE = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "journeys.json"
)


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


def _load_from_json():
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)

    if not DATA_FILE.exists():
        DATA_FILE.write_text("{}", encoding="utf-8")
        return {}

    try:
        with DATA_FILE.open("r", encoding="utf-8") as file:
            return json.load(file)

    except json.JSONDecodeError as error:
        raise RuntimeError(
            f"Journey storage file contains invalid JSON: {error}"
        )


def _save_to_json(journeys):
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)

    temporary_file = DATA_FILE.with_suffix(".tmp")

    with temporary_file.open("w", encoding="utf-8") as file:
        json.dump(journeys, file, indent=4)

    temporary_file.replace(DATA_FILE)


def _load_from_dynamodb():
    table = _get_dynamodb_table()
    journeys = {}

    response = table.scan()

    while True:
        for item in response.get("Items", []):
            journey_id = item["journey_id"]
            journeys[journey_id] = _from_dynamodb(item["journey"])

        last_key = response.get("LastEvaluatedKey")
        if not last_key:
            break

        response = table.scan(ExclusiveStartKey=last_key)

    return journeys


def _save_to_dynamodb(journeys):
    table = _get_dynamodb_table()

    # Find existing journey IDs so deleted local entries
    # can also be deleted from DynamoDB.
    existing_ids = set()
    response = table.scan(
        ProjectionExpression="journey_id"
    )

    while True:
        for item in response.get("Items", []):
            existing_ids.add(item["journey_id"])

        last_key = response.get("LastEvaluatedKey")
        if not last_key:
            break

        response = table.scan(
            ProjectionExpression="journey_id",
            ExclusiveStartKey=last_key,
        )

    current_ids = set(journeys.keys())

    with table.batch_writer(
        overwrite_by_pkeys=["journey_id"]
    ) as batch:
        for journey_id in existing_ids - current_ids:
            batch.delete_item(
                Key={"journey_id": journey_id}
            )

        for journey_id, journey in journeys.items():
            batch.put_item(
                Item={
                    "journey_id": journey_id,
                    "journey": _to_dynamodb(journey),
                }
            )


def load_journeys():
    if _storage_mode() == "dynamodb":
        return _load_from_dynamodb()

    return _load_from_json()


def save_journeys(journeys):
    if _storage_mode() == "dynamodb":
        _save_to_dynamodb(journeys)
    else:
        _save_to_json(journeys)

