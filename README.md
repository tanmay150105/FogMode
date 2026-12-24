# FogMode --- Train Connection Risk & Protection System

FogMode is a train-connection monitoring application that helps
passengers understand whether they are likely to make a connecting train
when their incoming train is delayed.

It evaluates a journey using the estimated arrival time of the incoming
train, the connecting train's departure time, the required transfer
duration, and uncertainty in the arrival estimate. It calculates
connection risk, records changes in risk status, generates
notifications, and can rank alternative connecting trains using the
information available to it.

> **A train delay is not just a delay. It can affect every connection
> that depends on that train arriving on time.**

## Live application

-   **Frontend:** https://fluffy-custard-5f177c.netlify.app/
-   **Backend API:** https://fogmode-api-ldtw.onrender.com/
-   **Interactive API documentation:**
    https://fogmode-api-ldtw.onrender.com/docs
-   **Source repository:** https://github.com/tanmay150105/FogMode

The frontend is served by Netlify. It sends API requests to the FastAPI
backend hosted on Render. The deployed API uses Amazon DynamoDB for
shared journey storage. AWS Lambda and EventBridge run the separate
scheduled monitoring worker.

## Public access and data policy

The deployed FogMode API is **publicly accessible and currently does not
require authentication**. This is an intentional choice for this
demonstration project: it is designed around non-sensitive train-journey
demonstration information and does not require users to submit
passwords, payment details, identity documents, or other confidential
personal information.

The public API can be accessed directly, independently of the frontend.
CORS is a browser access policy, not authentication; it does not prevent
someone from calling an API with another HTTP client.

Please keep submissions limited to non-sensitive demonstration or
journey information. Do not submit confidential personal details,
account credentials, payment information, or information that you would
not want stored in the application. Public accessibility does not
guarantee that every value entered by a user is itself public
information. The project owner may change access controls or data
handling as the project evolves.

## 1. Problem statement

Passengers travelling through multiple trains often depend on one train
arriving before another train departs. A delay to the incoming train can
reduce the time available to transfer.

Whether a connection can still be made depends on: - The incoming
train's estimated arrival. - The connecting train's departure. - The
time required to transfer. - Uncertainty in the arrival estimate. - The
remaining transfer buffer.

A simple comparison of scheduled arrival and departure times does not
fully represent this uncertainty. FogMode evaluates best-case and
worst-case transfer conditions to communicate the risk more usefully.

### What FogMode aims to achieve

1.  Evaluate the risk of missing a connecting train.
2.  Detect changes in connection risk as estimates change.
3.  Monitor stored journeys periodically.
4.  Maintain journey event history.
5.  Generate notifications for relevant risk changes.
6.  Rank possible alternative connecting trains.

## 2. Core concept

**Available transfer time**

`Connecting train departure - Estimated incoming train arrival`

**Transfer buffer**

`Available transfer time - Required transfer duration`

A positive buffer means time remains after accounting for the transfer
duration. A negative buffer means the estimated arrival leaves
insufficient time for the required transfer.

Because an arrival estimate is uncertain, FogMode evaluates a range of
possible conditions rather than treating one estimate as guaranteed.

## 3. Risk evaluation engine

The risk engine evaluates journey information and estimates to determine
the connection's current risk.

### Inputs

  Input                  Description
  ---------------------- -------------------------------------------------
  Estimated arrival      Current estimated arrival of the incoming train
  Connecting departure   Departure time of the connecting train
  Transfer duration      Time required to transfer
  Uncertainty            Possible variation in the arrival estimate
  Estimate timestamp     When the estimate was last updated

### Risk statuses

  -----------------------------------------------------------------------
  Status                              Meaning
  ----------------------------------- -----------------------------------
  `safe`                              The connection has sufficient
                                      transfer time under the configured
                                      evaluation rules.

  `at_risk`                           The worst-case transfer buffer
                                      falls below the configured
                                      20-minute threshold.

  `likely_missed`                     The evaluated conditions indicate
                                      that the passenger is likely to
                                      miss the connection.
  -----------------------------------------------------------------------

A connection marked `at_risk` may still be possible. The status
communicates that the available buffer has become tight; it is not a
guarantee of the eventual outcome.

### Risk transitions

A journey can move between statuses as train estimates or journey
information change. For example:

``` text
safe
  |
  | Incoming train delay increases
  v
at_risk
  |
  | Estimated arrival becomes too late
  v
likely_missed
  |
  | Updated estimate improves
  v
safe
```

FogMode records these transitions so that users can inspect how the
connection's risk changed over time.

### Demonstrated transition test

A train-update scenario using the Howrah Rajdhani → Mumbai Tejas
Rajdhani example produced the following sequence:

  Time         Transition / result             Best-case buffer   Worst-case buffer
  ------------ ----------------------------- ------------------ -------------------
  5:09:21 pm   Initial assessment: `safe`                   ---                 ---
  5:12:33 pm   `safe` → `at_risk`                        30 min              10 min
  5:13:14 pm   `at_risk` → `likely_missed`                0 min             -20 min
  5:13:49 pm   `likely_missed` → `safe`                  45 min              25 min

This test demonstrated deterioration, escalation, recovery, and
event-history recording. The events identified `train_update` as their
trigger. It validates the application's risk-transition behaviour for
the supplied test data; it does not validate a live railway feed or
guarantee the actual outcome of a journey.

## 4. Estimate freshness and stale-data handling

An old estimate may no longer represent the train's current situation.
FogMode treats estimates older than 30 minutes as stale and skips them
for risk-transition evaluation. This avoids treating outdated estimates
as a reliable basis for detecting new transitions.

Stale-data handling does not refresh train information. The estimate
must be updated by an available data source or supplied by the user.

## 5. Journey monitoring

FogMode supports periodic monitoring so stored journeys can be evaluated
without a user manually refreshing the application.

### Deployed monitoring

In the deployed architecture, the FastAPI service does not run its own
background monitoring loop. Scheduled monitoring is handled separately:

1.  Amazon EventBridge invokes the `FogModeMonitor` Lambda function
    according to the configured schedule.
2.  Lambda reads monitored journey records from DynamoDB.
3.  The monitoring logic checks estimate freshness and evaluates
    connection risk.
4.  Updated journey information and event history are written to
    DynamoDB.
5.  Newly generated risk notifications are submitted to Amazon SNS.

The configured EventBridge schedule is `rate(1 minute)`. The local
application can also be run with its own background-monitoring lifecycle
where that mode is enabled by the local code/configuration. The deployed
Render API reports monitoring as managed by EventBridge/Lambda.

### Event history

FogMode stores event information so a journey can be understood beyond
its latest status. Events can record: - When a risk transition
occurred. - The previous and new risk statuses. - The trigger associated
with the change. - The evaluated best-case and worst-case buffers.

## 6. Alternative connecting train ranking

When the original connection becomes risky, FogMode can evaluate and
rank alternative connecting trains using the information supplied to the
application.

A later departure may provide a larger transfer buffer and reduce the
risk of missing the connection. The ranking is a recommendation based on
available information. It does not book a replacement ticket, guarantee
seat availability, or guarantee that a passenger can board an
alternative train.

## 7. Notifications

FogMode associates notifications with monitoring and risk events. In the
AWS monitoring workflow, Amazon SNS is used as the notification
publishing service.

A successful SNS publish operation means SNS accepted the message for
publishing. It does not, by itself, prove that an email reached a
recipient's inbox. Email delivery requires a confirmed email
subscription and successful downstream delivery.

## 8. Deployed system architecture

FogMode uses three deployment platforms for distinct responsibilities.

``` text
                   User's browser
                         |
                         v
              Netlify — Frontend
             HTML / CSS / JavaScript
                         |
                         | HTTPS API requests
                         v
               Render — FastAPI API
                         |
                         | boto3 / DynamoDB
                         v
               Amazon DynamoDB
                 FogModeJourneys
                         ^
                         |
             AWS Lambda — FogModeMonitor
                         ^
                         |
              Amazon EventBridge
                rate(1 minute)

       Lambda also publishes risk alerts to SNS
       and writes execution logs to CloudWatch.
```

### Deployment responsibilities

  -----------------------------------------------------------------------
  Component               Platform / service      Responsibility
  ----------------------- ----------------------- -----------------------
  Frontend                Netlify                 Serves the public web
                                                  interface

  Backend API             Render                  Runs the FastAPI
                                                  application

  Journey storage         Amazon DynamoDB         Shared persistent
                                                  journey records

  Monitoring schedule     Amazon EventBridge      Invokes the worker
                                                  periodically

  Monitoring worker       AWS Lambda              Evaluates monitored
                                                  journeys

  Risk notifications      Amazon SNS              Accepts published risk
                                                  notifications

  Execution logs          Amazon CloudWatch Logs  Stores Lambda logs

  Permissions             AWS IAM                 Controls service access
  -----------------------------------------------------------------------

### Important distinction

The FastAPI API is hosted on Render, not AWS. AWS is used for the
scheduled monitoring worker, DynamoDB storage, SNS publishing, and
CloudWatch logging. The Netlify frontend calls the Render API; it does
not call the Lambda function directly.

## 9. AWS implementation and testing

The deployed Lambda function is named `FogModeMonitor`, with handler
`backend.lambda_monitor.lambda_handler`, in AWS region `ap-south-1`. The
EventBridge schedule is named `FogModeMonitorSchedule` and is configured
with a one-minute rate. The DynamoDB table is `FogModeJourneys`; the SNS
topic is `FogModeRiskAlerts`.

The Lambda function was manually invoked successfully. The observed
response included:

``` json
{
  "statusCode": 200,
  "body": {
    "checked": 1,
    "transitions": 0,
    "stale_skipped": 1,
    "notifications_sent": 0,
    "errors": []
  }
}
```

That invocation demonstrated successful execution and access to the
stored journey data. The test journey was stale, so it was skipped for a
new risk transition and no notification was sent in that invocation.

The EventBridge rule and Lambda target were inspected and found
configured and enabled. Configuration of the schedule/target is distinct
from independently proving a particular scheduled invocation occurred.
Similarly, SNS publishing acceptance is distinct from confirmation of
email delivery.

The separate train-update scenario in Section 3 demonstrated the risk
engine's `safe` → `at_risk` → `likely_missed` → `safe` transition
sequence.

## 10. Data persistence

### Local development

The local JSON persistence file is:

``` text
data/
└── journeys.json
```

This is used when the application is configured for JSON storage.

### Deployed services

The deployed Render API and Lambda monitoring worker use the shared
DynamoDB table:

``` text
FogModeJourneys
```

The relevant storage configuration is:

``` text
FOGMODE_STORAGE=dynamodb
DYNAMODB_TABLE_NAME=FogModeJourneys
```

The Lambda execution environment receives AWS permissions through its
execution role. The Render service accesses DynamoDB using its
configured AWS credentials and region. Never commit access keys or
secret keys to the repository.

## 11. Technology stack

  Technology               Purpose
  ------------------------ -----------------------------------
  Python                   Backend and risk-evaluation logic
  FastAPI                  HTTP API framework
  HTML, CSS, JavaScript    Frontend
  JSON                     Local persistence mode
  Amazon DynamoDB          Deployed journey storage
  AWS Lambda               Scheduled monitoring worker
  Amazon EventBridge       Monitoring schedule
  Amazon SNS               Notification publishing
  Amazon CloudWatch Logs   Lambda logs
  AWS IAM                  Permissions and access control
  Netlify                  Frontend hosting
  Render                   FastAPI hosting
  `unittest`               Automated tests

## 12. Project structure

``` text
FogMode/
├── backend/
│   ├── main.py
│   ├── lambda_monitor.py
│   ├── monitor.py
│   ├── risk_engine.py
│   ├── train_data.py
│   ├── alternatives.py
│   └── storage.py
├── data/
│   └── journeys.json
├── frontend/
│   └── index.html
├── tests/
├── .gitignore
├── README.md
├── aws-integration-readme.md
└── requirements.txt
```

The backend contains the API, risk evaluation, monitoring,
train-estimate handling, alternative ranking, and storage logic. The
frontend contains the user interface. The data directory supports local
JSON persistence. The tests directory contains automated tests.

## 13. Run FogMode locally

### Prerequisites

-   Python 3 installed.
-   pip.
-   Git, if cloning the repository.

### Clone the repository

``` bash
git clone https://github.com/tanmay150105/FogMode.git
cd FogMode
```

### Install dependencies

``` bash
pip install -r requirements.txt
```

### Start the API

``` bash
uvicorn backend.main:app --reload
```

The local API is available at:

``` text
http://127.0.0.1:8000
```

Interactive API documentation:

``` text
http://127.0.0.1:8000/docs
```

For local JSON storage, leave `FOGMODE_STORAGE` unset or set it to
`json`. To run against DynamoDB, configure the appropriate AWS
credentials, region, table name, and `FOGMODE_STORAGE=dynamodb`. Do not
put credentials in source code or commit them.

The local monitoring interval, where the local monitor is enabled, can
be configured with:

``` bash
export MONITOR_INTERVAL_SECONDS=15
```

## 14. Run tests

Run the automated test suite from the project root:

``` bash
python3 -m unittest discover -s tests -v
```

The project test suite was run successfully with 13 tests. The local
test suite validates the tested application logic; it does not itself
invoke or validate the deployed AWS infrastructure.

## 15. Current limitations

FogMode is a connection-risk monitoring prototype, not a complete
railway information or ticketing platform.

-   **No live railway API integration:** Train estimates are
    user-provided or simulated. The application does not independently
    retrieve verified real-time train-running information from an
    official railway provider.
-   **No guaranteed predictions:** The risk engine evaluates the
    available estimates and uncertainty; it does not guarantee whether a
    passenger will make a connection.
-   **No machine-learning delay prediction:** The current system does
    not claim to predict delays using a trained machine-learning model.
-   **No ticket booking or rebooking:** FogMode does not book tickets or
    move passengers between trains.
-   **No seat availability verification:** Alternative recommendations
    do not guarantee seats are available.
-   **Public API:** The deployed API currently has no authentication. It
    is intentionally public for this non-sensitive demonstration. Do not
    submit confidential or sensitive information.
-   **SNS delivery:** SNS publish acceptance is not proof of email inbox
    delivery.
-   **Monitoring dependency:** The deployed scheduled worker evaluates
    journey estimates already stored in DynamoDB; it does not fetch live
    railway data itself.

## 16. Future improvements

-   Integrate a reliable railway data provider.
-   Improve uncertainty modelling and risk explanations.
-   Expand alternative ranking with more journey constraints.
-   Add and verify additional notification delivery channels.
-   Improve retry handling, observability, and scheduled-execution
    monitoring.
-   Reassess public API access and data controls if the project begins
    handling sensitive or user-account information.

## 17. Project goals

FogMode brings together time-based evaluation, uncertainty-aware risk
assessment, background processing, event history, alternative
recommendations, notification workflows, and cloud-based scheduled
execution.

Its goal is to move beyond displaying train delays and evaluate how
those delays affect a passenger's complete journey.

## 18. License

See the repository for licensing information.

For AWS IAM details, see
[aws-integration-readme.md](aws-integration-readme.md).
