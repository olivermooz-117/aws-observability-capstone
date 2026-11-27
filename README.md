## 1. Architecture & Design Decisions

This project implements a production-style observability layer for a three-tier application (Web, App, Data) on AWS.

**Region Choice:** We deployed in `us-east-2`, the course region. *In a production environment for the Kenyan company, we would select `af-south-1` (Cape Town) to minimize latency.*

**Architecture Diagram:**
![Architecture Diagram](docs/architecture-diagram.png)

**Data Flow:**
* **Web Tier (EC2):** The CloudWatch Agent collects system metrics (CPU, memory, disk) and ships Apache access/error logs to CloudWatch (`/web/ec2/httpd/*`).
* **App Tier (ECS Fargate):** Container logs route to CloudWatch (`/ecs/obs-app-tier`) via the `awslogs` driver. An X-Ray sidecar container is deployed for request tracing.
* **Data Tier (RDS MySQL):** Configured with error and slow-query log exports, Enhanced Monitoring, and Performance Insights.
* **Centralized Logging:** Subscription filters on all key log groups stream data via Kinesis Data Firehose into an S3 bucket (`obs-longterm-logs-*`) for durable, long-term storage.
* **Alerting & Automation:** CloudWatch Alarms trigger EventBridge, which invokes the `obs-remediation-fn` Lambda to automate remediation and publish SNS notifications.

## 2. Auditing & Analysis

We saved the `DetectErrorSpikes` query in CloudWatch Logs Insights:
```sql
fields @timestamp, @message
| filter @message like /ERROR/
| stats count(*) as error_count by bin(5m) as time_bucket
| sort time_bucket desc
What it finds: This query groups application errors into 5-minute buckets, allowing engineers to pinpoint the exact window of an error spike. We correlate these spikes with ALB 5xx alarms and RDS slow-query logs. X-Ray traces provide latency breakdowns across the app tier.

3. Alarms and Automated Actions Tested
We created three CloudWatch Alarms, all wired to EventBridge and the Lambda function.

Alarm Name	Threshold	Dimensions	Automated Action
ECS-HighCPU	CPU > 80% for 10 min	Cluster/Service	Lambda forces a new ECS deployment. SNS email sent.
ALB-High5xxRate	5xx Count >= 5 in 5 min	LoadBalancer	Lambda tags running EC2 instances as investigate=true. SNS sent.
App-ErrorCount	Errors > 10 in 5 min	Custom Log Metric	Lambda logs the incident and sends SNS email to on-call.
Mock Failure Test Results:

Test 1: App-ErrorCount Alarm
We executed a mock failure test by injecting 15 manual ERROR log events directly into the /ecs/obs-app-tier log group (as seen in docs/logstreams.png). Within 2 minutes:

The metric filter registered the errors.

App-ErrorCount transitioned to ALARM (see docs/alarm.png).

EventBridge triggered the Lambda (see docs/lambda.png).

SNS delivered the alert email (see docs/email.png).

The CloudWatch Dashboard clearly shows the incident window (see docs/dashboard.png).

4. Lessons Learned & Improvements
Enhanced Monitoring & PI: Enabled on the RDS instance to satisfy the rubric, though we used db.t3.small due to class restrictions.

Firehose Coverage: Subscription filters were added for the ECS, EC2 web, and RDS log groups to ensure all key logs are centralized.

Improvements Next Time: Add CloudWatch Composite Alarms to reduce noise. Add an Athena table over the S3 logs to allow auditors to run SQL against long-term logs. Use infrastructure-as-code (Terraform) to deploy the full stack.