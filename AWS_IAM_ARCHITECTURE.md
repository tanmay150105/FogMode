# FogMode --- AWS Architecture, IAM Permissions & Deployment

This document records the AWS resources and IAM permissions used by
FogMode's deployed monitoring architecture. It covers the Lambda
execution role, the Render service's IAM user, the permissions
connecting the services, and the deployment resources that were retired.

**Documentation date:** December 24, 2026\
**AWS Region:** `ap-south-1`

For the full application overview and local setup, see
[README.md](README.md).

## 1. Deployment architecture

FogMode is deployed across Netlify, Render, and AWS. The public frontend
and API are not hosted by AWS.

``` text
Public user
    |
    v
Netlify frontend
    |
    | HTTPS
    v
Render FastAPI service
    |
    | AWS credentials for Render IAM user
    v
Amazon DynamoDB — FogModeJourneys
    ^
    |
AWS Lambda — FogModeMonitor
    ^
    |
Amazon EventBridge — FogModeMonitorSchedule

Lambda also publishes to Amazon SNS — FogModeRiskAlerts
and writes logs to Amazon CloudWatch Logs.
```

### Service responsibilities

  Service           Responsibility
  ----------------- ----------------------------------------------
  Netlify           Hosts the public frontend
  Render            Hosts the FastAPI backend
  DynamoDB          Stores shared journey records
  EventBridge       Schedules the monitoring Lambda
  Lambda            Executes monitoring logic
  SNS               Accepts risk-alert messages for publishing
  CloudWatch Logs   Stores Lambda execution logs
  IAM               Grants services the permissions they require

The deployed FastAPI service uses DynamoDB. The deployed Lambda worker
also uses DynamoDB, allowing both execution paths to work with the same
stored journey records.

## 2. Public API and security scope

The deployed FastAPI API is publicly reachable at:

`https://fogmode-api-ldtw.onrender.com/`

Interactive API documentation:

`https://fogmode-api-ldtw.onrender.com/docs`

The API currently has **no application-level authentication**. This is
an intentional project decision for the current demonstration because
FogMode is designed to use non-sensitive train-journey demonstration
information. The API is not private merely because the frontend has a
public URL; clients can call the API directly.

CORS configuration controls which browser origins can make cross-origin
requests. It is not an authentication or authorization mechanism and
does not prevent direct requests from scripts or other HTTP clients.

The project should not be described as containing only publicly sourced
data: train estimates can be user-provided or simulated. Users should
not submit passwords, payment details, identity documents, confidential
personal information, or other sensitive data. If the application later
handles sensitive information, authentication, authorization, rate
limiting, and a review of data retention and access controls should be
implemented before that use.

The IAM credentials used by Render are server-side environment
variables. They must never be exposed in frontend JavaScript, committed
to Git, or included in public documentation.

## 3. Active IAM identities

FogMode currently uses two distinct IAM identities for runtime access:

1.  **`FogModeLambdaExecutionRole`** --- assumed by the AWS Lambda
    service when it runs `FogModeMonitor`.
2.  **`FogModeRenderUser`** --- IAM user whose access key and secret key
    are configured as environment variables in the Render service so the
    FastAPI backend can access DynamoDB.

These identities serve different execution environments. The Render IAM
user is not the Lambda execution role, and the Lambda execution role is
not used by Render.

The earlier deployment-specific IAM user, role, and policies were
removed after infrastructure setup. They are not needed for normal
runtime operations.

## 4. Lambda execution role

### `FogModeLambdaExecutionRole`

  Property             Value
  -------------------- -------------------------------
  Resource type        IAM role
  Name                 `FogModeLambdaExecutionRole`
  Trusted service      `lambda.amazonaws.com`
  Inline policy        `FogModeLambdaAccessPolicy`
  AWS-managed policy   `AWSLambdaBasicExecutionRole`
  Status               Active

The role provides the runtime permissions required by the
`FogModeMonitor` Lambda function.

### Trust relationship

The role trusts the AWS Lambda service:

``` json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": {
        "Service": "lambda.amazonaws.com"
      },
      "Action": "sts:AssumeRole"
    }
  ]
}
```

This trust relationship allows Lambda to assume the role when executing
the function. It is not a deployment role for a human user.

## 5. Lambda inline policy --- `FogModeLambdaAccessPolicy`

**Type:** Inline IAM policy\
**Attached to:** `FogModeLambdaExecutionRole`

This policy grants the Lambda worker access to the FogMode DynamoDB
table and SNS topic.

### DynamoDB permissions

Resource:

``` text
arn:aws:dynamodb:ap-south-1:ACCOUNT_ID:table/FogModeJourneys
```

  Permission              Purpose
  ----------------------- ----------------------------
  `dynamodb:Scan`         Read monitored journeys
  `dynamodb:GetItem`      Read an individual journey
  `dynamodb:PutItem`      Write journey records
  `dynamodb:UpdateItem`   Update journey records

### SNS permission

Resource:

``` text
arn:aws:sns:ap-south-1:ACCOUNT_ID:FogModeRiskAlerts
```

Permission:

-   `sns:Publish` --- allows Lambda to publish risk notifications to the
    topic.

The inline policy is scoped to the FogMode table and SNS topic. It does
not grant general infrastructure-management permissions such as creating
or deleting Lambda functions, tables, or topics.

Replace `ACCOUNT_ID` in the illustrative ARNs with the AWS account ID
when inspecting the actual policy. Do not publish credentials or secret
values.

## 6. Lambda logging policy

### `AWSLambdaBasicExecutionRole`

  Property      Value
  ------------- ------------------------------
  Policy type   AWS-managed
  Attached to   `FogModeLambdaExecutionRole`
  Status        Active

This policy allows Lambda to create log groups and streams and write
execution logs to CloudWatch Logs.

FogMode's Lambda log group:

``` text
/aws/lambda/FogModeMonitor
```

This is an AWS-managed policy, not a customer-created FogMode policy.

## 7. Render IAM user and DynamoDB policy

### `FogModeRenderUser`

The Render-hosted FastAPI application accesses DynamoDB using a
dedicated IAM user's access key credentials configured in the Render
service's environment variables.

  Property                  Value
  ------------------------- ---------------------------------------------------------
  IAM user                  `FogModeRenderUser`
  Customer-managed policy   `FogModeRenderDynamoDBPolicy`
  Purpose                   Allow the Render API to access FogMode's DynamoDB table
  Runtime location          Render environment variables
  Status                    Created and configured for the deployed API

The associated policy is named `FogModeRenderDynamoDBPolicy`. It grants
the API the DynamoDB operations required by its application endpoints,
scoped to the `FogModeJourneys` table. The configured policy includes
table operations needed by the API, including deletion operations.

The Render service environment was configured with these variable names:

``` text
FOGMODE_STORAGE=dynamodb
DYNAMODB_TABLE_NAME=FogModeJourneys
AWS_DEFAULT_REGION=ap-south-1
AWS_ACCESS_KEY_ID=<configured in Render>
AWS_SECRET_ACCESS_KEY=<configured in Render>
```

The placeholders above are explanatory only. Never put actual access-key
values in this README, GitHub, frontend code, screenshots, or logs.

The Render IAM user is separate from the Lambda role because Render is
an external hosting platform and does not automatically assume the
Lambda execution role. Keep its permissions limited to the table and
actions the API actually needs. Rotate or deactivate its access keys if
they are exposed or no longer required.

## 8. EventBridge and Lambda configuration

  Property               Value
  ---------------------- -----------------------------------------
  EventBridge schedule   `FogModeMonitorSchedule`
  Schedule expression    `rate(1 minute)`
  State                  Enabled when last inspected
  Target                 `FogModeMonitor`
  Lambda handler         `backend.lambda_monitor.lambda_handler`
  Runtime                Python 3.12
  Region                 `ap-south-1`
  Timeout                60 seconds
  Memory                 256 MB
  Architecture           x86_64

EventBridge invokes the Lambda function through the configured target
and Lambda resource-based invocation permission. EventBridge does not
assume the retired deployment role.

### Runtime execution flow

1.  EventBridge invokes `FogModeMonitor` according to its schedule.
2.  Lambda assumes `FogModeLambdaExecutionRole`.
3.  Lambda reads monitored journey records from DynamoDB.
4.  The monitoring logic checks data freshness and evaluates connection
    risk.
5.  Updated journey and event information is written to DynamoDB.
6.  Newly generated notifications are submitted to SNS.
7.  Lambda execution logs and errors are written to CloudWatch Logs.

The Lambda worker evaluates stored train estimates. It does not
independently retrieve live train-running information from a railway
provider.

## 9. AWS resources

  -------------------------------------------------------------------------------
  Resource type           Name                            Purpose
  ----------------------- ------------------------------- -----------------------
  Lambda function         `FogModeMonitor`                Scheduled journey
                                                          monitor

  EventBridge schedule    `FogModeMonitorSchedule`        Invokes the monitor
                                                          every minute

  DynamoDB table          `FogModeJourneys`               Shared journey storage

  SNS topic               `FogModeRiskAlerts`             Risk-alert publishing

  IAM role                `FogModeLambdaExecutionRole`    Lambda runtime identity

  Inline policy           `FogModeLambdaAccessPolicy`     Lambda DynamoDB/SNS
                                                          permissions

  AWS-managed policy      `AWSLambdaBasicExecutionRole`   Lambda logging

  IAM user                `FogModeRenderUser`             Render API identity

  Customer-managed policy `FogModeRenderDynamoDBPolicy`   Render DynamoDB
                                                          permissions

  CloudWatch log group    `/aws/lambda/FogModeMonitor`    Lambda execution logs
  -------------------------------------------------------------------------------

## 10. Retired deployment IAM resources

The following resources were created during an earlier deployment setup
and subsequently removed:

  ---------------------------------------------------------------------------
  Resource type           Name                        Status
  ----------------------- --------------------------- -----------------------
  IAM user                `FogModeDeployUser`         Deleted

  IAM role                `FogModeDeploymentRole`     Deleted

  Customer-managed policy `FogModeDeploymentPolicy`   Deleted

  Customer-managed policy `FogModeAssumeRolePolicy`   Deleted

  AWS-managed policy      `IAMUserChangePassword`     Detached from deleted
                                                      user
  ---------------------------------------------------------------------------

The earlier deployment flow was:

``` text
FogModeDeployUser
       |
       | FogModeAssumeRolePolicy
       | sts:AssumeRole
       v
FogModeDeploymentRole
       |
       | FogModeDeploymentPolicy
       | Infrastructure management
       | iam:PassRole
       v
FogModeLambdaExecutionRole
```

This deployment-specific flow is no longer active. Removing those
resources did not remove the Lambda function or its separate execution
role.

## 11. AWS CLI inspection commands

Run these commands in an appropriately authorized AWS CloudShell
session.

### List FogMode IAM roles

``` bash
aws iam list-roles \
  --query "Roles[?contains(RoleName, 'FogMode')].[RoleName,Arn,CreateDate]" \
  --output table
```

### Inspect the Lambda role

``` bash
aws iam get-role \
  --role-name FogModeLambdaExecutionRole
```

### Inspect attached managed policies

``` bash
aws iam list-attached-role-policies \
  --role-name FogModeLambdaExecutionRole
```

### Inspect Lambda inline policies

``` bash
aws iam list-role-policies \
  --role-name FogModeLambdaExecutionRole
```

### Inspect Lambda inline permissions

``` bash
aws iam get-role-policy \
  --role-name FogModeLambdaExecutionRole \
  --policy-name FogModeLambdaAccessPolicy
```

### Inspect the Render IAM user

``` bash
aws iam get-user \
  --user-name FogModeRenderUser
```

### List policies attached to the Render user

``` bash
aws iam list-attached-user-policies \
  --user-name FogModeRenderUser
```

If `FogModeRenderDynamoDBPolicy` is a customer-managed policy, inspect
its policy ARN and default version using `aws iam list-policies` and
`aws iam get-policy`. Then inspect that version with
`aws iam get-policy-version`.

### Verify retired resources

``` bash
aws iam get-user --user-name FogModeDeployUser
aws iam get-role --role-name FogModeDeploymentRole
```

For deleted resources, AWS should return `NoSuchEntity`. The old
customer-managed policy ARNs can also be checked with
`aws iam get-policy`. Use the actual account ID in those ARNs.

## 12. Security considerations and maintenance

1.  **Least privilege:** Keep the Lambda role and Render IAM user
    limited to the actions and resources each runtime actually requires.
2.  **Credential handling:** Never commit AWS access keys, secret keys,
    session tokens, or passwords to GitHub.
3.  **Render environment:** Keep Render credentials in service
    environment variables, not in frontend JavaScript or repository
    files.
4.  **Public API:** The current API has no authentication by design for
    this non-sensitive demonstration. Do not submit sensitive
    information. Reassess this decision before adding accounts, private
    passenger data, or other confidential information.
5.  **CORS:** Treat CORS as a browser policy, not a security boundary or
    substitute for authentication.
6.  **CloudWatch:** Review Lambda errors and unexpected invocation
    patterns.
7.  **EventBridge:** Confirm the schedule remains enabled and targets
    the intended Lambda function.
8.  **SNS:** Distinguish a successful publish request from confirmed
    delivery to a subscriber.
9.  **Credentials:** Rotate the Render IAM user's access keys if
    exposed; remove obsolete keys and permissions.
10. **Cost and cleanup:** Review AWS billing and disable schedules or
    remove resources when they are no longer needed.
11. **Administrative access:** Use an appropriately secured
    administrative identity for infrastructure changes. Avoid routine
    use of the AWS root account.

## 13. Verification notes and limitations

The following deployment facts were checked during setup:

-   The Lambda function was in an active state and its last update was
    successful.
-   A manual Lambda invocation completed successfully and returned a
    response without reported errors.
-   The Lambda worker was able to access the DynamoDB-backed journey
    data.
-   The EventBridge schedule was inspected as enabled with the Lambda
    function configured as its target.
-   The Render API successfully read journey records from DynamoDB.
-   The frontend was updated to call the Render API and the deployed
    application was tested through the frontend.
-   A separate train-update test demonstrated the risk transition
    sequence `safe` → `at_risk` → `likely_missed` → `safe`.

A successful manual Lambda invocation is not the same as proof of a
scheduled EventBridge invocation. An enabled EventBridge rule and
configured target demonstrate configuration, not by themselves a
particular scheduled execution. Likewise, an SNS publish acceptance is
not proof that an email was delivered to an inbox.

The current system uses user-provided or simulated train estimates. It
does not provide live railway API integration, guaranteed delay
predictions, seat availability, ticket booking, or automatic rebooking.

## 14. Maintenance checklist

-   [ ] `FogModeLambdaExecutionRole` exists and trusts
    `lambda.amazonaws.com`.
-   [ ] `FogModeLambdaAccessPolicy` grants only the required DynamoDB
    and SNS permissions.
-   [ ] `AWSLambdaBasicExecutionRole` is attached to the Lambda role.
-   [ ] `FogModeRenderUser` exists only while required by the Render
    API.
-   [ ] `FogModeRenderDynamoDBPolicy` is scoped to the intended DynamoDB
    table and required actions.
-   [ ] Render credentials are stored only in Render environment
    variables and have not been committed.
-   [ ] Both Render and Lambda use `FOGMODE_STORAGE=dynamodb` and the
    intended table name.
-   [ ] EventBridge schedule targets `FogModeMonitor`.
-   [ ] Lambda is configured with the intended handler and execution
    role.
-   [ ] CloudWatch logs are available and reviewed.
-   [ ] SNS topic and any subscriptions are configured as intended.
-   [ ] AWS billing and resource usage are reviewed.
-   [ ] Public API data remains non-sensitive; access controls are
    reconsidered if the scope changes.

------------------------------------------------------------------------

For the application overview, deployment URLs, local setup, and project
limitations, see the main [README.md](README.md).
