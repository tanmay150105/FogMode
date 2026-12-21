# FogMode — Train Connection Risk & Protection System

FogMode is a train connection monitoring system designed to help passengers understand whether they are likely to make a connecting train when their incoming train is delayed.

It evaluates connecting journeys using estimated arrival times, connecting train departure times, transfer duration, and uncertainty in train estimates. Based on this information, FogMode calculates connection risk, tracks changes in journey conditions, and identifies alternative connecting trains.

The system is designed around a simple idea:

**A train delay is not just a delay. It can affect every connection that depends on that train arriving on time.**

FogMode focuses on identifying that risk early enough for passengers to understand their situation and consider alternatives.

---

## 1. Problem Statement

Passengers travelling through multiple trains often depend on one train arriving before another train departs.

For example:

- A passenger travels from Station A to Station B.
- At Station B, the passenger must transfer to another train.
- The connecting train departs at a scheduled time.
- The incoming train becomes delayed.

A delay does not automatically mean that the passenger will miss the connection. The actual outcome depends on several factors:

- Estimated arrival time of the incoming train.
- Departure time of the connecting train.
- Time required to transfer between trains.
- Uncertainty in the arrival estimate.
- Remaining time available before the connection departs.

A system that only compares scheduled arrival and departure times may not provide a sufficiently useful picture of the connection.

FogMode evaluates the available transfer time and its uncertainty to identify connections that may become difficult or impossible to make.

### What FogMode aims to achieve

1. Evaluate the risk of missing a connecting train.
2. Identify changes in connection risk as estimates change.
3. Monitor journeys in the background.
4. Maintain a history of monitoring events.
5. Generate notifications when relevant risk changes occur.
6. Rank alternative connecting trains when the original connection becomes risky.

---

## 2. Core Concept

FogMode treats a connecting journey as a time-dependent risk evaluation problem.

The system needs to understand how much time remains between the incoming train's estimated arrival and the connecting train's departure.

The basic relationship is:

**Available transfer time**

`Connecting departure time - Estimated incoming arrival time`

**Transfer buffer**

`Available transfer time - Required transfer duration`

A positive buffer means some time remains after accounting for the required transfer duration. A negative buffer means the estimated arrival is later than the time needed to make the connection.

However, an estimated arrival time is not always certain. Therefore, FogMode considers best-case and worst-case transfer conditions rather than relying on only one estimate.

### Example

Consider the following hypothetical journey:

| Parameter | Value |
|---|---:|
| Connecting station | Station B |
| Incoming train estimated arrival | 10:30 AM |
| Connecting train departure | 11:15 AM |
| Required transfer duration | 15 minutes |
| Available transfer time | 45 minutes |
| Transfer buffer | 30 minutes |

The passenger has 30 minutes remaining after accounting for the required transfer duration.

If the incoming train's estimated arrival changes, the transfer buffer also changes. FogMode evaluates these changes to determine whether the connection remains safe.

---

## 3. Risk Evaluation Engine

The risk evaluation engine is the central part of FogMode.

It takes journey information and train estimates as input and evaluates whether the passenger is likely to make the connection.

### Inputs

| Input | Description |
|---|---|
| Estimated arrival | Current estimated arrival time of the incoming train |
| Connecting departure | Departure time of the connecting train |
| Transfer duration | Time required to transfer between trains |
| Uncertainty | Possible variation in the estimated arrival |
| Estimate timestamp | When the train estimate was last updated |

### Best-case and worst-case evaluation

FogMode considers two possible arrival conditions:

- **Best case:** The incoming train arrives earlier than the central estimate.
- **Worst case:** The incoming train arrives later than the central estimate.

This provides a range of possible transfer conditions.

Instead of treating one estimated arrival as guaranteed, the system evaluates how much transfer time could remain under different conditions.

### Risk statuses

FogMode uses three primary risk statuses:

| Status | Meaning |
|---|---|
| `safe` | The connection currently has sufficient transfer time. |
| `at_risk` | The worst-case transfer buffer falls below the configured 20-minute threshold. |
| `likely_missed` | The evaluated conditions indicate that the passenger is likely to miss the connection. |

These statuses allow the application to communicate connection conditions in a straightforward way.

The `at_risk` status is particularly important because a connection may still be possible even when the available transfer time becomes tight.

### Risk transitions

A journey's risk status can change as new estimates become available.

For example:

```text
safe
  |
  | Incoming train delay increases
  v
at_risk
  |
  | Estimated arrival becomes too late
  v
likely_missed
```

The monitoring system evaluates these changes so that relevant transitions can be recorded and notifications can be generated.

---

## 4. Estimate Freshness and Stale Data Handling

Train estimates are useful only when they are sufficiently recent.

An old estimate may no longer represent the actual train situation. Continuing to evaluate a connection using outdated information could produce misleading results.

FogMode therefore includes stale-estimate handling.

### Current behavior

- Estimates older than 30 minutes are considered stale.
- Stale estimates are identified by the system.
- Stale estimates are skipped for risk-transition evaluation.

This prevents outdated information from being treated as a reliable basis for detecting new risk transitions.

### Why this matters

Consider an incoming train estimate that was last updated a long time ago.

Even if the previous estimate indicated a safe connection, the actual train situation may have changed.

Instead of treating that old status as current, FogMode recognizes that the information needs to be refreshed.

---

## 5. Journey Monitoring

FogMode supports background monitoring so that journeys can be evaluated periodically without requiring users to refresh the application manually.

### Local monitoring

The local FastAPI application includes a background monitoring process.

Its default monitoring interval is 15 seconds.

The interval can be configured using:

```bash
MONITOR_INTERVAL_SECONDS=15
```

The monitoring process periodically evaluates stored journeys and detects relevant changes.

### Monitoring lifecycle

```text
Stored Journeys
      |
      v
Background Monitor
      |
      v
Read Journey Information
      |
      v
Check Estimate Freshness
      |
      v
Evaluate Connection Risk
      |
      v
Compare Previous Risk Status
      |
      v
Record Relevant Events
      |
      v
Generate Notifications
```

The monitoring process provides the foundation for continuously tracking changes in connection conditions.

### Event history

FogMode maintains monitoring-related event information.

This makes it possible to track changes in a journey rather than looking only at its latest risk status.

An event history is useful for understanding:

- When a risk evaluation occurred.
- Whether a journey's risk status changed.
- What monitoring activity was recorded.
- Whether a notification was generated.

---

## 6. Alternative Connecting Train Ranking

When a connection becomes risky, passengers may need to consider another connecting train.

FogMode includes an alternative train ranking capability to help identify other possible connections.

Instead of treating alternatives as an unstructured list, the system ranks them according to their suitability for the journey.

The purpose is to help passengers identify alternatives that may provide a more practical connection.

### Why alternative ranking matters

Suppose the original connecting train departs too soon after the incoming train's estimated arrival.

Another train departing later may provide more transfer time and reduce the risk of missing the connection.

FogMode can evaluate available alternative connection information and rank the alternatives.

**Important:** Alternative ranking does not mean that FogMode books a replacement ticket or guarantees that a passenger can board another train. It provides recommendations based on the information available to the system.

---

## 7. Notifications

Monitoring a journey is useful only if relevant changes can be communicated to the passenger.

FogMode includes notification-related functionality in its monitoring workflow.

Notifications are associated with monitoring and risk events.

The system can use risk changes to identify situations where the passenger should be informed.

### Notification flow

```text
Journey Evaluation
       |
       v
Risk Status Change
       |
       v
Event Recorded
       |
       v
Notification Generated
       |
       v
Notification Delivery Mechanism
```

The local and AWS implementations have different execution environments and persistence mechanisms.

The AWS implementation uses Amazon SNS as its notification publishing service.

A successful SNS publish operation confirms that SNS accepted the message for publishing. It does not independently confirm delivery to an email recipient. An email endpoint requires a confirmed SNS subscription.

---

## 8. System Architecture

FogMode has two monitoring execution paths:

1. Local application architecture.
2. AWS serverless monitoring architecture.

They serve the same broader goal of evaluating journey risk, but they do not share the same persistence mechanism.

### 8.1 Local Application Architecture

The local application uses FastAPI, a frontend built with HTML, CSS, and JavaScript, and JSON file persistence.

```text
        User
         |
         v
    Frontend
 HTML / CSS / JS
         |
         v
    FastAPI Backend
         |
         v
   Journey Evaluation
         |
         v
    Risk Engine
         |
         v
   JSON Persistence
         |
         v
 Background Monitor
         |
         v
 Event History /
 Notifications
```

The local application is intended for running and testing FogMode as a conventional application.

Its background monitor periodically evaluates stored journey information.

### 8.2 AWS Serverless Architecture

FogMode also includes a serverless monitoring implementation using AWS services.

```text
       Amazon EventBridge
                |
                | Scheduled trigger
                | Every minute
                v
          AWS Lambda
         FogModeMonitor
                |
                v
        Journey Evaluation
                |
                v
         Amazon DynamoDB
         FogModeJourneys
                |
                v
         Risk Alert Logic
                |
                v
             Amazon SNS
          FogModeRiskAlerts
```

The AWS workflow uses a scheduled Lambda invocation rather than relying on the local application's background process.

### AWS service responsibilities

| AWS Service | Responsibility |
|---|---|
| Amazon EventBridge | Triggers monitoring on a scheduled basis. |
| AWS Lambda | Executes the serverless monitoring function. |
| Amazon DynamoDB | Stores journey and monitoring records. |
| Amazon SNS | Publishes risk alert notifications. |
| Amazon CloudWatch | Stores Lambda execution logs. |
| AWS IAM | Controls permissions between AWS services. |

### Important architecture distinction

The local application and AWS monitor are separate execution paths.

| Component | Local implementation | AWS implementation |
|---|---|---|
| Execution | FastAPI application | AWS Lambda |
| Scheduling | Background monitor | EventBridge |
| Storage | JSON file | DynamoDB |
| Notifications | Local application workflow | SNS publishing |
| Logging | Local application output | CloudWatch Logs |

The AWS monitor does not automatically use the local JSON file. It reads and writes journey records through DynamoDB.

The AWS integration also does not mean that the FastAPI application is deployed publicly.

---

## 9. AWS Implementation and Testing

The AWS serverless monitoring workflow was tested using a synthetic journey.

The purpose of this test was to verify that the scheduled monitoring infrastructure could invoke the Lambda function, evaluate a journey, store the result, and publish a notification.

### Tested AWS workflow

1. EventBridge triggers the monitoring Lambda function.
2. Lambda reads journey information from DynamoDB.
3. The journey is evaluated using the risk evaluation logic.
4. The evaluation identifies a journey as `at_risk`.
5. Monitoring and event information is written to DynamoDB.
6. SNS accepts the notification for publishing.
7. Lambda completes without execution errors.

### Test outcome

| Test area | Result |
|---|---|
| EventBridge scheduling | Configured |
| Lambda invocation | Successful |
| Journey evaluation | Successful |
| Risk detection | `at_risk` detected |
| DynamoDB persistence | Successful |
| SNS publishing | Accepted |
| Lambda execution | Completed without errors |

These tests demonstrate that the AWS monitoring workflow is operational for the tested synthetic journey.

They do not establish that the system receives live railway information or that notifications have been delivered to a passenger's email inbox.

---

## 10. Data Persistence

FogMode uses different persistence mechanisms depending on the execution environment.

### Local persistence

The local application stores journey information using JSON file persistence.

The project's local data directory contains the journey data file:

```text
data/
└── journeys.json
```

This allows the local application to retain journey information between application operations.

### AWS persistence

The AWS monitoring workflow uses the DynamoDB table:

```text
FogModeJourneys
```

The Lambda function uses this table to read and update journey and monitoring records.

The AWS implementation therefore does not depend on the local `data/journeys.json` file.

---

## 11. Technology Stack

| Technology | Purpose |
|---|---|
| Python | Main application and risk evaluation logic |
| FastAPI | Backend API framework |
| HTML | Frontend structure |
| CSS | Frontend styling |
| JavaScript | Frontend behavior |
| JSON | Local journey persistence |
| AWS Lambda | Serverless monitoring execution |
| Amazon EventBridge | Scheduled monitoring |
| Amazon DynamoDB | AWS journey persistence |
| Amazon SNS | Notification publishing |
| Amazon CloudWatch | AWS execution logging |
| AWS IAM | Service permissions and access control |
| Pytest | Automated testing |

---

## 12. Project Structure

The project is organized into backend, frontend, data, and test components.

```text
FogMode/
│
├── backend/
│   └── Backend application and monitoring logic
│
├── data/
│   └── journeys.json
│
├── frontend/
│   └── HTML, CSS, and JavaScript files
│
├── tests/
│   └── Automated tests
│
├── .gitignore
├── README.md
└── requirements.txt
```

The backend contains the application logic, including journey evaluation and monitoring functionality.

The frontend provides the user-facing interface.

The data directory contains local JSON persistence, while the tests directory contains automated tests for project functionality.

---

## 13. Running FogMode Locally

### Prerequisites

- Python installed.
- pip package manager.
- Git, if cloning the repository.

### Clone the repository

```bash
git clone https://github.com/tanmay150105/FogMode.git
```

Move into the project directory:

```bash
cd FogMode
```

### Install dependencies

```bash
pip install -r requirements.txt
```

### Start the application

```bash
uvicorn backend.main:app --reload
```

The application should become available at:

```text
http://127.0.0.1:8000
```

FastAPI's interactive API documentation is available at:

```text
http://127.0.0.1:8000/docs
```

### Configure the monitoring interval

The local background monitor defaults to 15 seconds.

You can configure the interval through the environment variable:

```bash
export MONITOR_INTERVAL_SECONDS=15
```

Then start the application.

---

## 14. Running Tests

FogMode includes automated tests for its application functionality.

Run the test suite from the project root:

```bash
pytest
```

The test suite is intended to validate the implemented journey and risk-monitoring behavior.

The AWS serverless workflow was also tested separately using a synthetic journey and the deployed AWS resources.

Running the local test suite does not itself invoke or validate the deployed AWS infrastructure.

---

## 15. Current Limitations

FogMode is a connection risk monitoring prototype. It is not currently a complete railway information or ticketing platform.

The following limitations are important:

### No live railway API integration

The project currently uses user-provided or simulated train estimates.

It does not independently retrieve real-time train-running information from a railway data provider.

### No automatic delay prediction

The current system evaluates available train estimates. It does not claim to predict train delays using a trained machine learning model.

### No ticket booking

FogMode does not book train tickets or manage passenger reservations.

### No seat availability verification

Alternative train recommendations do not guarantee that seats are available.

### No automatic rebooking

The system does not automatically move a passenger from one train to another.

### AWS monitoring uses stored estimates

The AWS Lambda function evaluates journey information stored in DynamoDB. It does not independently obtain live train estimates.

### AWS does not host the public application

The AWS integration covers scheduled monitoring and notifications. It does not deploy the FastAPI frontend and backend as a public web application.

---

## 16. Future Improvements

FogMode can be extended in several directions.

### Live railway data integration

Integrate a reliable railway data provider to replace simulated or manually supplied train estimates.

### Better estimate uncertainty

Improve the handling of uncertainty so that risk evaluation can account for different levels of confidence in train arrival estimates.

### Improved alternative recommendations

Extend alternative connection ranking with additional journey constraints and more comprehensive train information.

### More notification channels

Support additional notification delivery mechanisms and improve notification tracking.

### Monitoring reliability

Improve error handling, retry behavior, observability, and monitoring of scheduled executions.

### Passenger-oriented features

Provide clearer explanations of why a connection is risky and what alternatives may be practical.

---

## 17. Project Goals

FogMode explores how a system can monitor dependent train journeys and identify connection risks before a passenger misses a connecting train.

The project brings together:

- Time-based evaluation.
- Uncertainty-aware risk assessment.
- Background processing.
- Event history.
- Alternative recommendation ranking.
- Notification workflows.
- Cloud-based scheduled execution.
- Persistent journey monitoring.

The goal is to move beyond simply displaying train delays and toward evaluating how those delays affect a passenger's complete journey.

---

## 18. License

See the repository for licensing information.

