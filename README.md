# Observability-as-a-Service: Centralized Monitoring, Logging, and Automated Response

## 1. Architecture & Design Decisions

### AWS Architecture Diagram

![AWS Observability Architecture](architecture/architecture-diagram.png)

This project implements a production-style observability layer for a three-tier application (Web, App, Data) on AWS. The ALB routes to two target groups: `obs-web-targets` (EC2 web tier) and `obs-ecs-targets` (ECS Fargate app tier). The ALB routes to two target groups: `obs-web-targets` (EC2 web tier) and `obs-ecs-targets` (ECS Fargate app tier).

**Region choice:** Deployed in `us-east-2` for the course. For production workloads serving a Kenyan company, `af-south-1` (Cape Town) would be a candidate region to reduce latency for users in the region, subject to service availability, cost, and compliance requirements.

**Data flow:**

- **Web tier (EC2):** The CloudWatch Agent collects system metrics (CPU, memory, and disk) and ships Apache access and error logs to CloudWatch (`/web/ec2/httpd/*`).
- **App tier (ECS Fargate):** Container logs are sent to CloudWatch (`/ecs/obs-app-tier`) through the `awslogs` driver. An X-Ray sidecar container is deployed for request tracing.
- **Data tier (RDS MySQL):** Exports error and slow-query logs to CloudWatch and uses Enhanced Monitoring with a 60-second interval. Performance Insights is disabled in the current configuration (see `scripts/rds-config.json`).
- **Centralized logging:** A subscription filter on the ECS app-tier log group (`/ecs/obs-app-tier`) streams data through Kinesis Data Firehose into an S3 bucket (`obs-longterm-logs-*`) for long-term storage.
- **Alerting and automation:** CloudWatch Alarms trigger an EventBridge rule (`scripts/eventbridge-rule.json`), which invokes the `obs-remediation-fn` Lambda function to perform automated actions and publish SNS notifications.

**Repository layout:** `lambda/` (remediation function), `scripts/` (infrastructure JSON and agent configuration), `docs/` (screenshots), and `architecture/` (architecture diagram).

![ECS app tier](docs/ecs.png)

## 2. Auditing & Analysis

The `DetectErrorSpikes` query is saved in CloudWatch Logs Insights:

```sql
fields @timestamp, @message
| filter @message like /ERROR/
| stats count(*) as error_count by bin(5m) as time_bucket
| sort time_bucket desc
```

**What it finds:** It groups application errors into five-minute buckets, allowing engineers to identify error spikes and compare them with ALB 5xx alarms and RDS slow-query logs.

![Saved Logs Insights query](docs/insights.png)

## 3. Alarms and Automated Actions

| Alarm | Threshold | Dimensions | Automated action |
|---|---|---|---|
| ECS-HighCPU | CPU > 80% for 10 min | Cluster / Service | Lambda forces a new ECS service deployment; SNS notification |
| ALB-High5xxRate | 5xx count >= 5 in 5 min | LoadBalancer | Lambda tags running EC2 instances `investigate=true`; SNS notification |
| App-ErrorCount | Errors > 10 in 5 min | Custom log metric | Lambda logs the incident and publishes an SNS notification |

All three alarms are matched by an EventBridge rule that filters for the `ALARM` state and invokes the Lambda function. The Lambda skips events that are not in the `ALARM` state.

### Mock failure tests

**Test 1: App-ErrorCount.** We injected 15 manual `ERROR` log events into the `/ecs/obs-app-tier` log group. Within approximately two minutes, the metric filter registered the errors, `App-ErrorCount` moved to `ALARM`, EventBridge invoked the Lambda function, and SNS delivered the notification.

![Injected log events](docs/logstreams.png)

![Alarm state](docs/alarm.png)

![Lambda invocation](docs/lambda.png)

![SNS alert email](docs/email.png)

**Tests 2 and 3: ECS-HighCPU and ALB-High5xxRate.** Both alarms were driven into the `ALARM` state as mock tests. The alarm history shows the `OK` to `ALARM` to `OK` transitions and the corresponding SNS actions.

![Alarms in ALARM state](docs/alarms-1.png)

![ECS-HighCPU alarm history](docs/alarms-history.png)

### Dashboard

The CloudWatch dashboard shows ALB requests and 5xx errors, ECS CPU and memory utilization, RDS connections and latency, and an alarm overview. The incident window is visible, with `App-ErrorCount` in the `ALARM` state.

![CloudWatch dashboard](docs/dashboard.png)

## 4. Lessons Learned & Improvements

- **RDS monitoring:** Enhanced Monitoring is enabled with a 60-second interval. Performance Insights is disabled in the current configuration. Enabling additional database performance analysis would be a useful future improvement, subject to instance-class and service availability.
- **Firehose coverage:** The subscription filter `all-to-firehose` was deployed and verified on `/ecs/obs-app-tier`, and the delivered objects are visible in the S3 long-term bucket. The web-tier and RDS log groups were not subscribed in this run, so extending the same filter to `/web/ec2/httpd/*` and `/aws/rds/instance/obs-mysql-db/error` is a next step. The Firehose stream was removed after testing to avoid cost.
- **ECS remediation:** The Lambda function uses `forceNewDeployment=True` to trigger a new ECS service deployment. This does not directly restart a specific task.
- **Duplicate notifications:** CloudWatch alarms have direct SNS notification actions, while EventBridge also invokes Lambda, which can publish to SNS. This can produce duplicate emails for the same incident. A production implementation should use one notification path.
- **ALB alarm interpretation:** The ALB alarm uses a 5xx error count threshold, not a percentage-based error rate. A future improvement would be to use an error-rate metric or a ratio of 5xx responses to total requests.
- **Next improvements:** Add CloudWatch composite alarms to reduce alert noise, create an Athena table over the S3 logs so auditors can query long-term logs with SQL, and deploy the infrastructure using Infrastructure as Code (Terraform or CloudFormation).

## 5. Additional Evidence

### Collection layer

**CloudWatch Agent custom metrics (CPU and memory, namespace `CWAgent/WebTier`)**

![CW agent metrics](docs/cw-agent-metrics.png)

**Apache access logs from the web tier**

![Web logs](docs/web-logs.png)

**X-Ray daemon sidecar in the ECS task definition**

![ECS task definition](docs/ecs-task-def.png)

**RDS error log group**

![RDS logs](docs/rds-logs.png)

### Long-term storage

**Subscription filter streaming `/ecs/obs-app-tier` to Firehose**

![Subscription filter](docs/subscription-filter.png)

**Firehose delivering to the S3 long-term bucket**

![S3 logs](docs/s3-logs.png)

### Automated remediation

**Lambda invocations triggered by alarms**

![Lambda invocations](docs/lambda-invocations.png)

**ECS-HighCPU: forced new service deployment**

![ECS deployment](docs/ecs-deployment.png)

**ALB-High5xxRate: EC2 instance tagged `investigate=true`**

![EC2 tag](docs/ec2-tag.png)