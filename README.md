# Observability-as-a-Service: Centralized Monitoring, Logging, and Automated Response

## 1. Architecture & Design Decisions

This project implements a production-style observability layer for a three-tier application (Web, App, Data) on AWS.

**Region choice:** deployed in `us-east-2`, the course region. In production for the Kenyan company we would select `af-south-1` (Cape Town) to minimize latency.

**Data flow:**

- **Web tier (EC2):** the CloudWatch Agent collects system metrics (CPU, memory, disk) and ships Apache access and error logs to CloudWatch (`/web/ec2/httpd/*`).
- **App tier (ECS Fargate):** container logs route to CloudWatch (`/ecs/obs-app-tier`) via the `awslogs` driver. An X-Ray sidecar container is deployed for request tracing.
- **Data tier (RDS MySQL):** error and slow-query log exports, Enhanced Monitoring and Performance Insights (see `scripts/rds-config.json`).
- **Centralized logging:** subscription filters on the key log groups stream data through Kinesis Data Firehose into an S3 bucket (`obs-longterm-logs-*`) for long-term storage.
- **Alerting and automation:** CloudWatch Alarms trigger EventBridge (`scripts/eventbridge-rule.json`), which invokes the `obs-remediation-fn` Lambda to remediate and publish SNS notifications.

**Repository layout:** `lambda/` (remediation function), `scripts/` (infrastructure JSON and agent config), `docs/` (screenshots).

![ECS app tier](docs/ecs.png)

## 2. Auditing & Analysis

The `DetectErrorSpikes` query is saved in CloudWatch Logs Insights:

```sql
fields @timestamp, @message
| filter @message like /ERROR/
| stats count(*) as error_count by bin(5m) as time_bucket
| sort time_bucket desc
```

**What it finds:** it groups application errors into 5-minute buckets, so engineers can pinpoint the exact window of an error spike and compare it with ALB 5xx alarms and RDS slow-query logs.

![Saved Logs Insights query](docs/insights.png)

## 3. Alarms and Automated Actions

| Alarm | Threshold | Dimensions | Automated action |
|---|---|---|---|
| ECS-HighCPU | CPU > 80% for 10 min | Cluster / Service | Lambda forces a new ECS deployment; SNS email |
| ALB-High5xxRate | 5xx count >= 5 in 5 min | LoadBalancer | Lambda tags running EC2 instances `investigate=true`; SNS email |
| App-ErrorCount | Errors > 10 in 5 min | Custom log metric | Lambda logs the incident; SNS email to on-call |

All three alarms are matched by an EventBridge rule (state = ALARM) that invokes the Lambda. The Lambda skips non-ALARM states.

### Mock failure tests

**Test 1: App-ErrorCount.** We injected 15 manual ERROR log events into the `/ecs/obs-app-tier` log group. Within about 2 minutes the metric filter registered the errors, App-ErrorCount moved to ALARM, EventBridge invoked the Lambda, and SNS delivered the email.

![Injected log events](docs/logstreams.png)
![Alarm state](docs/alarm.png)
![Lambda invocation](docs/lambda.png)
![SNS alert email](docs/email.png)

**Tests 2 and 3: ECS-HighCPU and ALB-High5xxRate.** Both alarms were driven into ALARM as mock tests. The alarm history shows each OK to ALARM to OK transition and the SNS action executing.

![Alarms in ALARM state](docs/alarms-1.png)
![ECS-HighCPU alarm history](docs/alarms-history.png)

### Dashboard

The CloudWatch dashboard shows ALB requests and 5xx, ECS CPU and memory, RDS connections and latency, and an alarm overview. The incident window is visible, with App-ErrorCount in ALARM.

![CloudWatch dashboard](docs/dashboard.png)

## 4. Lessons Learned & Improvements

- **Enhanced Monitoring and Performance Insights** are enabled on the RDS instance (`db.t3.small`, due to class restrictions).
- **Firehose coverage:** subscription filters were defined for the ECS, EC2 web and RDS log groups so all key logs are centralized.
- **Duplicate notifications:** the alarms notify SNS directly and through EventBridge and the Lambda, which can send two emails per event. Next time use a single path.
- **Next improvements:** add CloudWatch composite alarms to reduce noise, add an Athena table over the S3 logs so auditors can query long-term logs with SQL, and deploy the full stack with infrastructure as code (Terraform or CloudFormation).

## 5. Additional Evidence

### Collection layer
**CloudWatch Agent custom metrics (CPU and memory, namespace `CWAgent/WebTier`)**
![CW agent metrics](docs/cw-agent-metrics.png)

**Apache access logs from the web tier**
![Web logs](docs/web-logs.png)

**X-Ray daemon sidecar in the ECS task definition**
![ECS task definition](docs/ecs-task-def.png)

**RDS configuration and monitoring**
![RDS config](docs/rds-config.png)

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

**ECS-HighCPU: forced new deployment**
![ECS deployment](docs/ecs-deployment.png)

**ALB-High5xxRate: EC2 tagged `investigate=true`**
![EC2 tag](docs/ec2-tag.png)
