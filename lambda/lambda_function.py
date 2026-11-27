import boto3
import json
import os

ecs = boto3.client('ecs')
ec2 = boto3.client('ec2')
sns = boto3.client('sns')

CLUSTER = os.environ.get('CLUSTER', 'obs-app-cluster')
SERVICE = os.environ.get('SERVICE', 'obs-app-service')
SNS_TOPIC = os.environ.get('SNS_TOPIC')

def lambda_handler(event, context):
    # GUARD: Only run if state is ALARM
    state = event['detail']['state']['value']
    if state != 'ALARM':
        print(f"State is {state}, skipping remediation.")
        return {'status': 'skipped'}

    alarm = event['detail']['alarmName']
    reason = event['detail']['state']['reason']
    actions = []

    if alarm == 'ECS-HighCPU':
        ecs.update_service(cluster=CLUSTER, service=SERVICE, forceNewDeployment=True)
        actions.append('ECS forceNewDeployment triggered')
    elif alarm == 'ALB-High5xxRate':
        resp = ec2.describe_instances(Filters=[{'Name': 'tag:Name', 'Values': ['obs-web-server']}, {'Name': 'instance-state-name', 'Values': ['running']}])
        ids = [i['InstanceId'] for r in resp['Reservations'] for i in r['Instances']]
        if ids:
            ec2.create_tags(Resources=ids, Tags=[{'Key':'investigate','Value':'true'}])
            actions.append(f'Tagged {len(ids)} EC2 instances as investigate')
    elif alarm == 'App-ErrorCount':
        actions.append('ErrorCount threshold exceeded — notifying on-call')

    if SNS_TOPIC:
        sns.publish(
            TopicArn=SNS_TOPIC,
            Subject=f'[ALARM] {alarm}',
            Message=json.dumps({'alarm': alarm, 'reason': reason, 'actions': actions}, indent=2, ensure_ascii=False)
        )
    return {'alarm': alarm, 'actions': actions}
