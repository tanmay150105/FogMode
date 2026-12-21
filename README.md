# FogMode — Train Connection Risk & Protection System

FogMode is a train-connection monitoring system that evaluates whether a passenger is likely to make a connecting train when the incoming train is delayed.

It calculates connection risk using estimated arrival time, connecting departure time, transfer duration, and uncertainty. It can monitor journeys in the background, detect changes in risk, maintain event history, generate notifications, and rank alternative connecting trains.

## The Problem

A delayed train can put a passenger's onward connection at risk. Passengers need more than a delay estimate: they need to understand whether they still have enough time to transfer and whether an alternative connection may be safer.

FogMode addresses this by continuously evaluating connection risk and presenting changes in a structured way.

## Features

- **Connection risk calculation:** Evaluates the available transfer buffer under best-case and worst-case arrival scenarios.
- **Three risk levels:** Classifies connections as `safe`, `at_risk`, or `likely_missed`.
- **Background monitoring:** Rechecks active monitored journeys at a configurable interval.
- **Data freshness protection:** Tracks estimate timestamps and avoids changing risk based on stale estimates.
- **Explicit data sources:** Supports stored user-provided estimates and explicitly simulated estimates.
- **Risk transition history:** Records changes in risk status and avoids duplicate entries when the status remains unchanged.
- **In-app notifications:** Generates warning and critical notifications when risk transitions occur.
- **Alternative connection ranking:** Ranks candidate trains using risk status and transfer-buffer criteria, with explanations for recommendations.
- **Journey controls:** Supports starting, stopping, and resuming monitoring.
- **Persistent storage:** Saves journeys, history, events, and notifications in a JSON file.
- **Storage reset:** Provides a way to clear all persisted journeys.

## How Risk Is Calculated

FogMode calculates two transfer buffers:

- **Best-case buffer:** The remaining transfer time if the incoming train arrives earlier within the uncertainty range.
- **Worst-case buffer:** The remaining transfer time if it arrives later within the uncertainty range.

The risk classification is:

| Condition | Risk status |
|---|---|
| Best-case buffer is zero or negative | `likely_missed` |
| Best-case buffer is positive, but worst-case buffer is below 20 minutes | `at_risk` |
| Worst-case buffer is at least 20 minutes | `safe` |

The calculation considers the passenger's required transfer duration and the uncertainty around the estimated arrival time.

## Background Monitoring and Data Freshness

Active journeys are evaluated by a background monitoring loop. The default monitoring interval is 15 seconds and can be configured using the `MONITOR_INTERVAL_SECONDS` environment variable.

Each evaluation checks the estimate's freshness. Estimates older than the configured stale threshold (30 minutes by default) are marked stale and skipped for risk-transition evaluation.

**Important:** Background monitoring currently reevaluates stored estimates. It does not retrieve live train-running information from a railway API. Fresh estimates must be supplied by the user or generated through the explicitly simulated data source.

## Alternative Connection Ranking

FogMode evaluates candidate connecting trains and ranks them using:

1. Risk status: safe candidates are preferred over at-risk candidates, which are preferred over likely-missed candidates.
2. Worst-case transfer buffer.
3. Best-case transfer buffer.
4. Earlier departure time as a subsequent tie-breaker.
5. Train number for deterministic ordering.

The result includes a rank, recommendation label, and explanation.

Alternative ranking is advisory. FogMode does not verify live train availability, reserve seats, or book or rebook tickets.

## Technology Stack

- **Backend:** Python, FastAPI
- **Frontend:** HTML, CSS, JavaScript
- **Storage:** JSON file persistence
- **Testing:** Python `unittest` and API integration scripts

## Project Structure

```text
FogMode/
├── backend/
│   ├── __init__.py
│   ├── main.py
│   ├── monitor.py
│   ├── risk_engine.py
│   ├── storage.py
│   ├── train_data.py
│   └── alternatives.py
├── data/
│   └── journeys.json
├── frontend/
│   └── index.html
├── tests/
│   ├── __init__.py
│   ├── fogmode_scenario.py
│   ├── fogmode_verification.py
│   ├── test_alternatives_ranking.py
│   ├── test_integrate_pipeline.py
│   ├── test_monitor_freshness.py
│   └── test_train_data_providers.py
├── README.md
└── requirements.txt
```

## Getting Started

### Requirements

- Python 3.10 or newer
- pip

### 1. Clone or download the project

Navigate to the project directory:

```bash
cd FogMode
```

### 2. Create a virtual environment

```bash
python3 -m venv .venv
```

Activate it:

```bash
source .venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Start the application

```bash
uvicorn backend.main:app --reload
```

### 5. Open FogMode

- **Frontend:** http://127.0.0.1:8000/app/
- **API root:** http://127.0.0.1:8000/
- **API documentation:** http://127.0.0.1:8000/docs
- **Monitor health:** http://127.0.0.1:8000/monitor/health

## API Overview

| Endpoint | Method | Purpose |
|---|---|---|
| `/` | GET | API information and monitoring configuration |
| `/monitor/health` | GET | Background monitor diagnostics |
| `/check-connection` | POST | Calculate connection risk without starting monitoring |
| `/journeys/monitor` | POST | Create and monitor a journey |
| `/journeys` | GET | List monitored journeys |
| `/journeys/{journey_id}` | GET | Retrieve journey details |
| `/journeys/{journey_id}/status` | GET | Evaluate and retrieve journey status |
| `/journeys/{journey_id}/stop` | POST | Stop monitoring |
| `/journeys/{journey_id}/resume` | POST | Resume monitoring |
| `/journeys/{journey_id}` | DELETE | Delete a journey |
| `/storage` | DELETE | Clear all persisted journeys |
| `/trains/{train_number}/update` | PATCH | Update a train estimate |
| `/journeys/{journey_id}/events` | GET | Retrieve journey events |
| `/notifications` | GET | Retrieve notifications |
| `/notifications/{notification_id}/read` | POST | Mark a notification as read |
| `/alternatives/rank` | POST | Rank candidate connecting trains |
| `/journeys/{journey_id}/alternatives` | POST | Evaluate alternatives for a journey |
| `/journeys/{journey_id}/alternatives` | GET | Retrieve journey alternatives |

## Running the Tests

### Unit tests

Run from the project root:

```bash
python3 -m unittest discover -v
```

These tests cover:

- Alternative ranking and recommendation labels.
- Risk-transition handling and stale-data protection.
- User-provided and simulated train-data providers.

### API integration test

Start the application in one terminal:

```bash
uvicorn backend.main:app --reload
```

Run the integration test in another terminal:

```bash
python3 tests/test_integrate_pipeline.py
```

The integration test exercises the API workflow, including journey creation, risk transitions, event history, notifications, monitoring controls, and cleanup.

## Storage and Deployment Considerations

Journey data is persisted in:

```text
data/journeys.json
```

The current implementation uses shared JSON storage. It does not include user registration, login, or per-user data isolation.

The **Clear All Storage** control deletes all persisted journeys and their associated history, events, and notifications. This operation is global.

**Security note:** This version is intended for local demonstration and evaluation. Do not expose it as a public multi-user service without implementing authentication, access control, and appropriate storage isolation.

## Current Limitations and Future Scope

- Integration with a reliable live railway data provider.
- Automated ingestion and validation of real-time train estimates.
- User accounts and isolated journey storage.
- Deployment and production-grade persistence.
- Verified live availability of alternative trains.

The provider interface in `backend/train_data.py` establishes a common contract that can support a future live railway data adapter without requiring changes to the core risk calculation.

## Project Goal

FogMode aims to move beyond simply displaying train delays. It evaluates the consequences of those delays for connecting journeys, tracks changing risk, and helps passengers understand safer alternatives.


## AWS Serverless Monitoring

FogMode includes an AWS serverless monitoring integration using four AWS services:

| AWS service | FogMode responsibility |
|---|---|
| Amazon EventBridge | Triggers scheduled monitoring every minute. |
| AWS Lambda (`FogModeMonitor`) | Evaluates monitored journeys, checks data freshness, updates risk history and generates notifications. |
| Amazon DynamoDB (`FogModeJourneys`) | Stores journey records and their monitoring information. |
| Amazon SNS (`FogModeRiskAlerts`) | Publishes warning and risk notifications generated by the monitor. |

### Monitoring workflow

1. EventBridge invokes the `FogModeMonitor` Lambda function every minute.
2. Lambda reads monitored journeys from DynamoDB.
3. It evaluates connection risk using the existing FogMode risk engine.
4. It updates journey history, events, freshness information and notifications in DynamoDB.
5. Newly generated notifications are published to the SNS topic.

### AWS verification

The AWS integration was tested with a synthetic journey:

- Lambda successfully checked one journey.
- Risk evaluation identified an `at_risk` connection.
- DynamoDB was updated with the evaluation, event and notification.
- SNS successfully accepted one notification for publishing.
- The Lambda invocation completed without errors.

### Limitations and future work

- Train estimates currently come from stored, user-provided or simulated data. A live railway data provider is not integrated.
- EventBridge invokes the AWS monitor every minute; the local development monitor uses a shorter interval.
- SNS notifications are published to a topic. Email or other delivery requires a confirmed SNS subscription.
- The FastAPI application is not deployed as a public AWS web application. The AWS deployment currently demonstrates the serverless monitoring components.
- Production deployment would require stronger concurrency handling, user authentication and isolated user data.

