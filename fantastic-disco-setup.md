# Fantastic Disco - Database Auto-Shutdown Lambda

A Lambda function that automatically shuts down a database instance whenever it is detected as starting or running.

## Overview

This solution uses AWS Lambda and CloudWatch Events to monitor database instances and automatically shut them down when they start. This is useful for:

- Cost control in development/test environments
- Preventing unauthorized database usage
- Enforcing scheduled downtime policies

## Supported Databases

- **Amazon RDS** (MySQL, PostgreSQL, MariaDB, Oracle, SQL Server)
- **Amazon Aurora** (MySQL, PostgreSQL)

## Architecture

```
┌─────────────────┐     ┌──────────────────┐     ┌─────────────────┐
│   RDS Instance  │────▶│  CloudWatch      │────▶│  Lambda         │
│   (starts up)   │     │  Event Rule      │     │  Function       │
└─────────────────┘     └──────────────────┘     └────────┬────────┘
                                                          │
                                                          ▼
                                                 ┌─────────────────┐
                                                 │  Stop Database  │
                                                 │  Instance       │
                                                 └─────────────────┘
```

## Setup Instructions

### 1. Create the Lambda Function

Create a new Lambda function with Python 3.9+ runtime and the following code:

```python
import boto3
import os

def lambda_handler(event, context):
    """
    Automatically stops an RDS instance when it starts.
    Triggered by CloudWatch Events for RDS state changes.
    """
    rds_client = boto3.client('rds')

    # Get the DB instance identifier from the event
    db_instance_id = event.get('detail', {}).get('SourceIdentifier')

    if not db_instance_id:
        print("No DB instance identifier found in event")
        return {
            'statusCode': 400,
            'body': 'No DB instance identifier found'
        }

    # Check if this instance should be auto-stopped
    # You can add logic here to exclude certain instances
    excluded_instances = os.environ.get('EXCLUDED_INSTANCES', '').split(',')

    if db_instance_id in excluded_instances:
        print(f"Instance {db_instance_id} is excluded from auto-shutdown")
        return {
            'statusCode': 200,
            'body': f'Instance {db_instance_id} is excluded'
        }

    try:
        # Stop the RDS instance
        response = rds_client.stop_db_instance(
            DBInstanceIdentifier=db_instance_id
        )
        print(f"Successfully initiated stop for instance: {db_instance_id}")
        return {
            'statusCode': 200,
            'body': f'Stop initiated for {db_instance_id}'
        }
    except rds_client.exceptions.InvalidDBInstanceStateFault:
        print(f"Instance {db_instance_id} is not in a state that can be stopped")
        return {
            'statusCode': 200,
            'body': f'Instance {db_instance_id} cannot be stopped in current state'
        }
    except Exception as e:
        print(f"Error stopping instance {db_instance_id}: {str(e)}")
        return {
            'statusCode': 500,
            'body': f'Error: {str(e)}'
        }
```

### 2. IAM Role Permissions

Attach the following policy to your Lambda execution role:

```json
{
    "Version": "2012-10-17",
    "Statement": [
        {
            "Effect": "Allow",
            "Action": [
                "rds:StopDBInstance",
                "rds:DescribeDBInstances"
            ],
            "Resource": "*"
        },
        {
            "Effect": "Allow",
            "Action": [
                "logs:CreateLogGroup",
                "logs:CreateLogStream",
                "logs:PutLogEvents"
            ],
            "Resource": "arn:aws:logs:*:*:*"
        }
    ]
}
```

### 3. CloudWatch Event Rule

Create a CloudWatch Event Rule to trigger the Lambda when an RDS instance starts:

**Event Pattern:**

```json
{
    "source": ["aws.rds"],
    "detail-type": ["RDS DB Instance Event"],
    "detail": {
        "EventCategories": ["notification"],
        "Message": ["DB instance started"]
    }
}
```

**Alternative - Trigger on state change to "available":**

```json
{
    "source": ["aws.rds"],
    "detail-type": ["RDS DB Instance Event"],
    "detail": {
        "EventCategories": ["availability"],
        "Message": ["DB instance is available"]
    }
}
```

### 4. Environment Variables

| Variable | Description | Example |
|----------|-------------|---------|
| `EXCLUDED_INSTANCES` | Comma-separated list of DB instances to exclude | `prod-db,critical-db` |

## Deployment Options

### Option A: AWS Console
1. Create Lambda function manually
2. Create CloudWatch Event Rule
3. Add Lambda as target for the rule

### Option B: AWS CLI

```bash
# Create the Lambda function
aws lambda create-function \
    --function-name database-auto-shutdown \
    --runtime python3.9 \
    --handler lambda_function.lambda_handler \
    --role arn:aws:iam::ACCOUNT_ID:role/lambda-rds-shutdown-role \
    --zip-file fileb://function.zip

# Create the CloudWatch Event Rule
aws events put-rule \
    --name rds-instance-started \
    --event-pattern '{"source":["aws.rds"],"detail-type":["RDS DB Instance Event"],"detail":{"Message":["DB instance started"]}}'

# Add Lambda as target
aws events put-targets \
    --rule rds-instance-started \
    --targets "Id"="1","Arn"="arn:aws:lambda:REGION:ACCOUNT_ID:function:database-auto-shutdown"

# Grant CloudWatch Events permission to invoke Lambda
aws lambda add-permission \
    --function-name database-auto-shutdown \
    --statement-id rds-event-invoke \
    --action lambda:InvokeFunction \
    --principal events.amazonaws.com \
    --source-arn arn:aws:events:REGION:ACCOUNT_ID:rule/rds-instance-started
```

### Option C: Terraform

```hcl
resource "aws_lambda_function" "db_shutdown" {
  filename         = "lambda_function.zip"
  function_name    = "database-auto-shutdown"
  role             = aws_iam_role.lambda_role.arn
  handler          = "lambda_function.lambda_handler"
  runtime          = "python3.9"

  environment {
    variables = {
      EXCLUDED_INSTANCES = "prod-db"
    }
  }
}

resource "aws_cloudwatch_event_rule" "rds_started" {
  name        = "rds-instance-started"
  description = "Triggered when RDS instance starts"

  event_pattern = jsonencode({
    source      = ["aws.rds"]
    detail-type = ["RDS DB Instance Event"]
    detail = {
      Message = ["DB instance started"]
    }
  })
}

resource "aws_cloudwatch_event_target" "lambda_target" {
  rule      = aws_cloudwatch_event_rule.rds_started.name
  target_id = "db-shutdown-lambda"
  arn       = aws_lambda_function.db_shutdown.arn
}

resource "aws_lambda_permission" "allow_cloudwatch" {
  statement_id  = "AllowExecutionFromCloudWatch"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.db_shutdown.function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.rds_started.arn
}
```

## Testing

To test the function manually:

```bash
aws lambda invoke \
    --function-name database-auto-shutdown \
    --payload '{"detail":{"SourceIdentifier":"test-db-instance"}}' \
    response.json
```

## Monitoring

Check CloudWatch Logs for the Lambda function to see shutdown activity:

```bash
aws logs tail /aws/lambda/database-auto-shutdown --follow
```

## Caution

This function will stop databases immediately upon startup. Ensure you:

1. Add production databases to the `EXCLUDED_INSTANCES` list
2. Test thoroughly in a non-production environment first
3. Consider adding SNS notifications for shutdown events
4. Review CloudWatch logs regularly

## License

MIT License
