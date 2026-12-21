# FogMode – AWS IAM Architecture & Permissions

This document describes the AWS Identity and Access Management (IAM) architecture implemented for FogMode.

It explains the IAM users, roles, policies, permissions, trust relationships, and how they connect to the AWS services used by FogMode.

**Audit date:** December 21, 2026  
**AWS Region:** `ap-south-1`

---

## 1. Architecture Overview

FogMode uses two separate IAM roles for different responsibilities:

1. **Deployment Role:** Used to manage and configure AWS infrastructure.
2. **Lambda Execution Role:** Used by the Lambda function to access application resources during execution.

This separation follows the principle of least privilege: deployment permissions and application runtime permissions are kept separate.

### Permission Flow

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
       | Restricted to lambda.amazonaws.com
       v
FogModeLambdaExecutionRole
       |
       | FogModeLambdaAccessPolicy
       |
       +----------------------+
       |                      |
       v                      v
 FogModeJourneys        FogModeRiskAlerts
   (DynamoDB)                (SNS)

       CloudWatch Logs
              ^
              |
 AWSLambdaBasicExecutionRole
```

The Lambda service assumes `FogModeLambdaExecutionRole` when executing the function. The deployment role does not become the Lambda runtime identity.

---

## 2. IAM User

### FogModeDeployUser

| Property | Value |
|---|---|
| Resource type | IAM User |
| Name | `FogModeDeployUser` |
| Attached policies | `FogModeAssumeRolePolicy`, `IAMUserChangePassword` |
| Inline policies | None |
| Created | December 20, 2026 |

**Purpose:**

A dedicated IAM identity intended for deployment operations.

It does not directly receive the infrastructure-management permissions. Instead, it can assume `FogModeDeploymentRole`.

### Attached policies

- `FogModeAssumeRolePolicy`: Allows the user to assume the deployment role.
- `IAMUserChangePassword`: AWS-managed policy that allows the IAM user to change its password.

---

## 3. Deployment Role

### FogModeDeploymentRole

| Property | Value |
|---|---|
| Resource type | IAM Role |
| Name | `FogModeDeploymentRole` |
| Attached policy | `FogModeDeploymentPolicy` |
| Inline policies | None |
| Created | December 20, 2026 |

**Purpose:**

Provides permissions to deploy and manage FogMode infrastructure.

### Trust Relationship

The role currently trusts the AWS account root principal:

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Principal": {
        "AWS": "arn:aws:iam::ACCOUNT_ID:root"
      },
      "Action": "sts:AssumeRole",
      "Condition": {}
    }
  ]
}
```

This is account-level trust. The deployment user's attached policy separately grants permission to assume this particular role.

---

## 4. FogModeDeploymentPolicy

**Type:** Customer-managed IAM policy  
**Attached to:** `FogModeDeploymentRole`  
**Default version at audit:** `v2`

This policy grants infrastructure-management permissions for specific FogMode resources.

### A. DynamoDBManagement

Resource:

```text
arn:aws:dynamodb:ap-south-1:ACCOUNT_ID:table/FogModeJourneys
```

Permissions:

- `dynamodb:CreateTable`
- `dynamodb:DescribeTable`
- `dynamodb:UpdateTable`
- `dynamodb:DeleteTable`
- `dynamodb:PutItem`
- `dynamodb:GetItem`
- `dynamodb:UpdateItem`
- `dynamodb:DeleteItem`
- `dynamodb:Query`
- `dynamodb:Scan`
- `dynamodb:TagResource`
- `dynamodb:UntagResource`

**Purpose:** Manage the FogMode journey storage table and its records.

### B. LambdaManagement

Resource:

```text
arn:aws:lambda:ap-south-1:ACCOUNT_ID:function:FogModeMonitor
```

Permissions:

- `lambda:CreateFunction`
- `lambda:UpdateFunctionCode`
- `lambda:UpdateFunctionConfiguration`
- `lambda:GetFunction`
- `lambda:GetFunctionConfiguration`
- `lambda:DeleteFunction`
- `lambda:AddPermission`
- `lambda:RemovePermission`
- `lambda:TagResource`
- `lambda:UntagResource`

**Purpose:** Deploy, configure, update and manage the FogMode monitoring Lambda function.

### C. EventBridgeManagement

Resource:

```text
arn:aws:events:ap-south-1:ACCOUNT_ID:rule/FogModeMonitorSchedule
```

Permissions:

- `events:PutRule`
- `events:DescribeRule`
- `events:DeleteRule`
- `events:PutTargets`
- `events:RemoveTargets`
- `events:ListTargetsByRule`
- `events:EnableRule`
- `events:DisableRule`
- `events:TagResource`
- `events:UntagResource`

**Purpose:** Manage the scheduled invocation of the monitoring Lambda.

### D. SNSManagement

Resource:

```text
arn:aws:sns:ap-south-1:ACCOUNT_ID:FogModeRiskAlerts
```

Permissions:

- `sns:CreateTopic`
- `sns:GetTopicAttributes`
- `sns:SetTopicAttributes`
- `sns:DeleteTopic`
- `sns:Subscribe`
- `sns:Unsubscribe`
- `sns:ListSubscriptionsByTopic`
- `sns:Publish`
- `sns:TagResource`
- `sns:UntagResource`

**Purpose:** Manage the risk-alert topic and its subscriptions.

### E. LambdaExecutionRoleManagement

Resource:

```text
arn:aws:iam::ACCOUNT_ID:role/FogModeLambdaExecutionRole
```

Permissions:

- `iam:CreateRole`
- `iam:GetRole`
- `iam:PutRolePolicy`
- `iam:GetRolePolicy`
- `iam:DeleteRolePolicy`
- `iam:AttachRolePolicy`
- `iam:DetachRolePolicy`
- `iam:ListAttachedRolePolicies`
- `iam:UpdateAssumeRolePolicy`
- `iam:TagRole`

**Purpose:** Configure the execution role used by the Lambda function.

### F. PassRoleOnlyToLambda

Permission:

```json
{
  "Effect": "Allow",
  "Action": "iam:PassRole",
  "Resource": "arn:aws:iam::ACCOUNT_ID:role/FogModeLambdaExecutionRole",
  "Condition": {
    "StringEquals": {
      "iam:PassedToService": "lambda.amazonaws.com"
    }
  }
}
```

**Purpose:** Allows the deployment role to assign the designated execution role to Lambda.

The resource is restricted to `FogModeLambdaExecutionRole`, and the condition restricts the receiving service to Lambda.

---

## 5. Lambda Execution Role

### FogModeLambdaExecutionRole

| Property | Value |
|---|---|
| Resource type | IAM Role |
| Name | `FogModeLambdaExecutionRole` |
| Trusted service | `lambda.amazonaws.com` |
| Inline policy | `FogModeLambdaAccessPolicy` |
| AWS-managed policy | `AWSLambdaBasicExecutionRole` |
| Created | December 21, 2026 |

**Purpose:**

Provides runtime permissions to the `FogModeMonitor` Lambda function.

### Trust Relationship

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

This allows the AWS Lambda service to assume the role when executing the function.

---

## 6. FogModeLambdaAccessPolicy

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

The execution role does not receive infrastructure-management permissions through this policy.

---

## 7. AWS-Managed Policies

Two AWS-managed policies are also attached.

| Policy | Attached to | Purpose |
|---|---|---|
| `AWSLambdaBasicExecutionRole` | `FogModeLambdaExecutionRole` | Allows Lambda to write execution logs to CloudWatch Logs |
| `IAMUserChangePassword` | `FogModeDeployUser` | Allows the IAM user to change its password |

These policies are maintained by AWS, not created by the FogMode project.

---

## 8. Connection to AWS Services

The IAM resources control access to the following FogMode infrastructure:

| AWS Service | Resource | Permission source |
|---|---|---|
| DynamoDB | `FogModeJourneys` | Deployment policy and Lambda access policy |
| Lambda | `FogModeMonitor` | Deployment policy |
| EventBridge | `FogModeMonitorSchedule` | Deployment policy |
| SNS | `FogModeRiskAlerts` | Deployment policy and Lambda access policy |
| CloudWatch Logs | `/aws/lambda/FogModeMonitor` | AWSLambdaBasicExecutionRole |

### Runtime Execution Flow

1. EventBridge triggers `FogModeMonitor` on its configured schedule.
2. AWS Lambda assumes `FogModeLambdaExecutionRole`.
3. Lambda reads monitored journeys from DynamoDB.
4. The monitoring logic evaluates connection risks.
5. Updated journey information is written to DynamoDB.
6. Newly generated risk notifications are published through SNS.
7. Lambda execution output and errors are written to CloudWatch Logs.

**Important:** The current Lambda implementation evaluates stored journey estimates. It does not connect to a live railway data provider.

---

## 9. IAM Resource Inventory

| Resource type | Name | Created |
|---|---|---|
| IAM User | `FogModeDeployUser` | Dec 20, 2026 |
| IAM Role | `FogModeDeploymentRole` | Dec 20, 2026 |
| IAM Role | `FogModeLambdaExecutionRole` | Dec 21, 2026 |
| Managed Policy | `FogModeDeploymentPolicy` | Dec 20, 2026 |
| Managed Policy | `FogModeAssumeRolePolicy` | Dec 20, 2026 |
| Inline Policy | `FogModeLambdaAccessPolicy` | Attached to execution role |
| AWS Managed Policy | `AWSLambdaBasicExecutionRole` | AWS-managed |
| AWS Managed Policy | `IAMUserChangePassword` | AWS-managed |

---

## 10. AWS CLI Inspection Commands

Run these commands in AWS CloudShell to inspect the configuration.

### List FogMode roles

```bash
aws iam list-roles \
  --query "Roles[?contains(RoleName, 'FogMode')].[RoleName,Arn,CreateDate]" \
  --output table
```

### List FogMode users

```bash
aws iam list-users \
  --query "Users[?contains(UserName, 'FogMode')].[UserName,Arn,CreateDate]" \
  --output table
```

### List FogMode managed policies

```bash
aws iam list-policies --scope Local \
  --query "Policies[?contains(PolicyName, 'FogMode')].[PolicyName,Arn,DefaultVersionId,AttachmentCount]" \
  --output table
```

### Inspect deployment role policies

```bash
aws iam list-attached-role-policies \
  --role-name FogModeDeploymentRole

aws iam list-role-policies \
  --role-name FogModeDeploymentRole

aws iam get-role \
  --role-name FogModeDeploymentRole
```

### Inspect Lambda execution role policies

```bash
aws iam list-attached-role-policies \
  --role-name FogModeLambdaExecutionRole

aws iam list-role-policies \
  --role-name FogModeLambdaExecutionRole

aws iam get-role \
  --role-name FogModeLambdaExecutionRole
```

### Inspect Lambda inline policy

```bash
aws iam get-role-policy \
  --role-name FogModeLambdaExecutionRole \
  --policy-name FogModeLambdaAccessPolicy
```

### Inspect deployment user's attached policies

```bash
aws iam list-attached-user-policies \
  --user-name FogModeDeployUser
```

### Inspect deployment policy version

First retrieve the default version:

```bash
aws iam get-policy \
  --policy-arn arn:aws:iam::ACCOUNT_ID:policy/FogModeDeploymentPolicy \
  --query 'Policy.DefaultVersionId' \
  --output text
```

Then inspect that version:

```bash
aws iam get-policy-version \
  --policy-arn arn:aws:iam::ACCOUNT_ID:policy/FogModeDeploymentPolicy \
  --version-id v2
```

Replace `ACCOUNT_ID` with your AWS account ID. Always use the currently returned default version rather than assuming it remains `v2`.

---

## 11. Security Considerations and Future Improvements

The current IAM architecture is functional and resource-scoped, but there are improvements to consider before production use.

1. **Deployment role trust:** The deployment role currently trusts the account root principal. Consider restricting trust to the intended deployment identity.
2. **Deletion permissions:** The deployment policy allows deletion of the named FogMode resources. Keep these permissions only if deployment and cleanup workflows need them.
3. **Execution-role management:** The deployment role can modify the Lambda execution role's permissions and trust policy. Protect access to the deployment role.
4. **Unused permissions:** Review whether `GetItem` and `UpdateItem` are required by the current Lambda implementation.
5. **CloudWatch:** Monitor Lambda execution errors and unexpected invocation patterns.
6. **Scheduled execution:** Disable the EventBridge schedule when continuous testing is unnecessary to avoid unnecessary invocations and associated costs.
7. **Credential security:** Never commit AWS access keys, secret keys, session tokens or passwords to GitHub.

Do not remove IAM resources without first checking their attachments and dependencies.

---

## 12. Maintenance Checklist

When returning to FogMode AWS infrastructure, verify:

- [ ] Deployment user exists.
- [ ] Deployment user has `FogModeAssumeRolePolicy`.
- [ ] Deployment role has `FogModeDeploymentPolicy`.
- [ ] Deployment role trust relationship is as intended.
- [ ] Lambda execution role trusts `lambda.amazonaws.com`.
- [ ] Lambda execution role has `FogModeLambdaAccessPolicy`.
- [ ] Lambda execution role has `AWSLambdaBasicExecutionRole`.
- [ ] DynamoDB table ARN matches the policies.
- [ ] SNS topic ARN matches the policies.
- [ ] EventBridge target points to the correct Lambda function.
- [ ] Lambda execution logs are available in CloudWatch.
- [ ] AWS billing and resource usage are reviewed.

---

## 13. Important Scope and Limitations

This document records the IAM configuration audited on December 21, 2026.

It describes the permission architecture and the resources connected to it. It does not establish that every AWS resource is permanently deployed or that permissions have not changed since the audit.

The current AWS integration provides scheduled serverless monitoring using stored journey estimates. It does not provide live railway API integration, seat availability, ticket booking or automatic rebooking.

For the complete application architecture and setup instructions, see the main project [README.md](README.md).

