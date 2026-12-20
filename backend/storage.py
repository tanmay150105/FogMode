import json
from pathlib import Path


# Keep storage location independent of the terminal's working directory.
DATA_FILE = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "journeys.json"
)


def load_journeys():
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


def save_journeys(journeys):
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)

    # Write to a temporary file first, then replace the original.
    # This reduces the chance of leaving a partially written JSON file.
    temporary_file = DATA_FILE.with_suffix(".tmp")

    with temporary_file.open("w", encoding="utf-8") as file:
        json.dump(journeys, file, indent=4)

    temporary_file.replace(DATA_FILE)
