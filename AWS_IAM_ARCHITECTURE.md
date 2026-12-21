# FogMode – AWS IAM Architecture & Permissions

This document describes the current AWS Identity and Access Management (IAM) architecture implemented for FogMode.

It explains the active IAM role, its permissions, trust relationship, and how it connects to the AWS services used by FogMode. It also records the deployment IAM resources that were retired after infrastructure setup.

**Audit date:** December 21, 2026  
**AWS Region:** `ap-south-1`

---

## 1. Architecture Overview

FogMode currently uses one active IAM role for its AWS runtime operations:

1. **Lambda Execution Role:** Provides the permissions required by the monitoring Lambda function to access DynamoDB, publish SNS notifications, and write CloudWatch logs.

The deployment IAM identity and deployment role originally created for infrastructure management have been removed. They are not required for the currently deployed Lambda runtime.

### Current Permission Flow

```text
                 EventBridge
                      |
                      | Scheduled invocation
                      v
              FogModeMonitor
                 (Lambda)
                      |
                      | Assumes
                      v
          FogModeLambdaExecutionRole
                      |
          +-----------+-----------+
          |           |           |
          v           v           v
       DynamoDB      SNS       CloudWatch
    FogModeJourneys RiskAlerts    Logs
          |           |           |
          |           |           |
          +-----------+-----------+
              Permissions
          FogModeLambdaAccessPolicy
          AWSLambdaBasicExecutionRole
```

The Lambda service assumes `FogModeLambdaExecutionRole` when executing the function.

EventBridge invokes the Lambda function through its configured target and Lambda resource-based invocation permission. It does not use the retired deployment role.

---

## 2. Retired Deployment IAM Resources

The following IAM resources were originally created to provide a separate deployment identity and infrastructure-management permissions.

They were subsequently removed because deployment operations were performed through the AWS root account's CloudShell session, and the dedicated deployment identity was not needed for the deployed application's runtime.

| Resource type | Name | Status |
|---|---|---|
| IAM User | `FogModeDeployUser` | Deleted |
| IAM Role | `FogModeDeploymentRole` | Deleted |
| Customer-managed Policy | `FogModeDeploymentPolicy` | Deleted |
| Customer-managed Policy | `FogModeAssumeRolePolicy` | Deleted |
| AWS-managed Policy | `IAMUserChangePassword` | Detached from deleted user |

### Original Deployment Architecture

The original permission flow was:

```text
FogModeDeployUser
       |
       | FogModeAssumeRolePolicy
       | sts:AssumeRole
       v
FogModeDeploymentRole
       |
       | FogModeDeploymentPolicy
       |
       | Infrastructure management
       |
       | iam:PassRole
       v
FogModeLambdaExecutionRole
```

This deployment architecture is no longer active.

**Important:** Removing these deployment resources does not remove the deployed Lambda function or its execution permissions. The Lambda execution role is retained independently.

---

## 3. Lambda Execution Role

### FogModeLambdaExecutionRole

| Property | Value |
|---|---|
| Resource type | IAM Role |
| Name | `FogModeLambdaExecutionRole` |
| Trusted service | `lambda.amazonaws.com` |
| Inline policy | `FogModeLambdaAccessPolicy` |
| AWS-managed policy | `AWSLambdaBasicExecutionRole` |
| Created | December 21, 2026 |
| Status | Active |

**Purpose:**

Provides runtime permissions to the `FogModeMonitor` Lambda function.

The role separates application runtime permissions from infrastructure-management permissions.

### Trust Relationship

The role trusts the AWS Lambda service:

```json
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

This allows AWS Lambda to assume the role when executing the function.

The role is not intended to be assumed by an IAM deployment user.

---

## 4. FogModeLambdaAccessPolicy

**Type:** Inline IAM policy  
**Attached to:** `FogModeLambdaExecutionRole`

This policy grants the Lambda function access to journey storage and risk notifications.

### A. FogModeJourneyStorage

Resource:

```text
arn:aws:dynamodb:ap-south-1:ACCOUNT_ID:table/FogModeJourneys
```

Permissions:

| Permission | Purpose |
|---|---|
| `dynamodb:Scan` | Read monitored journeys |
| `dynamodb:GetItem` | Read individual journey records |
| `dynamodb:PutItem` | Write journey records |
| `dynamodb:UpdateItem` | Update journey records |

### B. FogModeRiskNotifications

Resource:

```text
arn:aws:sns:ap-south-1:ACCOUNT_ID:FogModeRiskAlerts
```

Permission:

- `sns:Publish`

**Purpose:** Allows Lambda to publish risk notifications to the SNS topic.

The inline policy is scoped to the FogMode DynamoDB table and SNS topic.

It does not grant infrastructure-management permissions such as creating or deleting tables, Lambda functions, or SNS topics.

---

## 5. AWS-Managed Policy

### AWSLambdaBasicExecutionRole

| Property | Value |
|---|---|
| Policy type | AWS-managed |
| Attached to | `FogModeLambdaExecutionRole` |
| Status | Active |

**Purpose:**

Allows the Lambda function to:

- Create CloudWatch log groups when necessary.
- Create log streams.
- Write execution logs and error messages.

The policy enables the Lambda function to write logs to its CloudWatch Logs group:

```text
/aws/lambda/FogModeMonitor
```

This is an AWS-managed policy, not a customer-created FogMode policy.

---

## 6. Connection to AWS Services

The active IAM permissions connect the Lambda function to the following FogMode infrastructure.

| AWS Service | Resource | Permission source |
|---|---|---|
| DynamoDB | `FogModeJourneys` | `FogModeLambdaAccessPolicy` |
| SNS | `FogModeRiskAlerts` | `FogModeLambdaAccessPolicy` |
| CloudWatch Logs | `/aws/lambda/FogModeMonitor` | `AWSLambdaBasicExecutionRole` |
| Lambda | `FogModeMonitor` | Execution role configured on the function |
| EventBridge | `FogModeMonitorSchedule` | Scheduled target and Lambda invocation permission |

### Runtime Execution Flow

1. EventBridge triggers `FogModeMonitor` according to its configured schedule.
2. AWS Lambda assumes `FogModeLambdaExecutionRole`.
3. Lambda reads monitored journeys from DynamoDB.
4. The monitoring logic evaluates connection risks.
5. Updated journey information is written to DynamoDB.
6. Newly generated risk notifications are published through SNS.
7. Lambda execution output and errors are written to CloudWatch Logs.

**Important:** The current Lambda implementation evaluates stored journey estimates. It does not connect to a live railway data provider.

---

## 7. Current IAM Resource Inventory

The following table describes the IAM resources retained for FogMode.

| Resource type | Name | Status |
|---|---|---|
| IAM Role | `FogModeLambdaExecutionRole` | Active |
| Inline Policy | `FogModeLambdaAccessPolicy` | Active |
| AWS-managed Policy | `AWSLambdaBasicExecutionRole` | Active |

No dedicated FogMode deployment IAM user, deployment role, or customer-managed deployment policy remains from the original setup.

---

## 8. AWS CLI Inspection Commands

Run these commands in AWS CloudShell to inspect the active IAM configuration.

### List FogMode IAM roles

```bash
aws iam list-roles \
  --query "Roles[?contains(RoleName, 'FogMode')].[RoleName,Arn,CreateDate]" \
  --output table
```

### Inspect Lambda execution role

```bash
aws iam get-role \
  --role-name FogModeLambdaExecutionRole
```

### Inspect attached managed policies

```bash
aws iam list-attached-role-policies \
  --role-name FogModeLambdaExecutionRole
```

### Inspect inline policies

```bash
aws iam list-role-policies \
  --role-name FogModeLambdaExecutionRole
```

### Inspect Lambda inline permissions

```bash
aws iam get-role-policy \
  --role-name FogModeLambdaExecutionRole \
  --policy-name FogModeLambdaAccessPolicy
```

### Verify retired IAM resources

Check that the old deployment user no longer exists:

```bash
aws iam get-user \
  --user-name FogModeDeployUser
```

Check that the old deployment role no longer exists:

```bash
aws iam get-role \
  --role-name FogModeDeploymentRole
```

Check that the old deployment policies no longer exist:

```bash
aws iam get-policy \
  --policy-arn arn:aws:iam::ACCOUNT_ID:policy/FogModeDeploymentPolicy

aws iam get-policy \
  --policy-arn arn:aws:iam::ACCOUNT_ID:policy/FogModeAssumeRolePolicy
```

For deleted resources, AWS should return `NoSuchEntity`.

Replace `ACCOUNT_ID` with your AWS account ID.

---

## 9. Security Considerations and Future Improvements

The current IAM configuration separates application runtime permissions from infrastructure administration.

Consider the following security practices:

1. **Least privilege:** Keep the Lambda execution role limited to the DynamoDB, SNS, and CloudWatch permissions actually required by the function.
2. **Execution-role trust:** Preserve the trust relationship with `lambda.amazonaws.com`.
3. **Permission review:** Periodically check whether `GetItem` and `UpdateItem` are still required by the current Lambda implementation.
4. **Credential security:** Never commit AWS access keys, secret keys, session tokens, or passwords to GitHub.
5. **Administrative access:** Use an appropriately secured administrative identity for future infrastructure changes. Avoid routine root-account usage.
6. **CloudWatch monitoring:** Monitor Lambda execution errors and unexpected invocation patterns.
7. **Scheduled execution:** Disable the EventBridge schedule when continuous testing is unnecessary to avoid unnecessary invocations and associated costs.
8. **Resource cleanup:** Before removing any IAM role or policy, inspect its attachments and dependencies.

The retired deployment IAM resources are not required for normal FogMode runtime operations.

---

## 10. Maintenance Checklist

When returning to FogMode AWS infrastructure, verify:

- [ ] `FogModeLambdaExecutionRole` exists.
- [ ] The role trusts `lambda.amazonaws.com`.
- [ ] `FogModeLambdaAccessPolicy` is attached as an inline policy.
- [ ] `AWSLambdaBasicExecutionRole` is attached.
- [ ] DynamoDB permissions reference the correct `FogModeJourneys` table.
- [ ] SNS permissions reference the correct `FogModeRiskAlerts` topic.
- [ ] EventBridge target points to `FogModeMonitor`.
- [ ] The Lambda function is configured to use `FogModeLambdaExecutionRole`.
- [ ] Lambda execution logs are available in CloudWatch.
- [ ] AWS billing and resource usage are reviewed.

The retired deployment user, deployment role, and deployment policies are not part of the current runtime architecture.

---

## 11. Important Scope and Limitations

This document records the FogMode IAM configuration audited on December 21, 2026, including the subsequent cleanup of the unused deployment IAM resources.

It describes the intended active IAM configuration and the relationships between the permissions and AWS services. It does not establish that every AWS resource is permanently deployed or that permissions have not changed since the audit.

The current AWS integration provides scheduled serverless monitoring using stored journey estimates. It does not provide live railway API integration, seat availability, ticket booking, or automatic rebooking.

For the complete application architecture and setup instructions, see the main project [README.md](README.md).

