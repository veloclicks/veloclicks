# Veloclicks Platform Specification

## 1. Development Platform

The development platform runs locally on Docker Desktop using Docker Compose.

| Capability | Technology |
|---|---|
| Frontend runtime | Node.js 22 |
| Backend runtime | Python 3.11 |
| Database | PostgreSQL 15 |
| Background processing | Dedicated activities-worker container |
| Object storage | Persistent Docker volumes |
| Configuration and secrets | Local `.env` file |
| Logging | Docker container logs |
| MCP | Optional local test container |

## 2. Production Platform

The production platform uses Vercel, AWS and Neon managed services.

| Capability | Technology |
|---|---|
| Frontend hosting | Vercel |
| Backend runtime | AWS Lambda, Python 3.11 |
| Database | Neon PostgreSQL, pooled connections |
| Object storage | AWS S3 |
| API management | AWS API Gateway |
| Background processing | AWS EventBridge and Lambda |
| Configuration and secrets | AWS SSM Parameter Store and Vercel environment variables |
| Access management | AWS IAM |
| Logging | AWS CloudWatch |
| AWS region | eu-west-2 (London) |

## 3. AWS Runtime Resources

### Lambda Functions

All functions use Python 3.11 and x86-64 architecture.

| Function | Memory | Timeout |
|---|---:|---:|
| veloclicks-dev | 512 MB | 70s |
| veloclicks-auth | 256 MB | 10s |
| veloclicks-coach | 512 MB | 55s |
| veloclicks-activities-prod | 256 MB | 10s |
| veloclicks-mcp-prod | 512 MB | 10s |

The core Flask Lambda (`veloclicks-dev`) uses the following layers:

- numpy-psycopg2:1
- pandas:2
- pydantic-v2:2

### API Gateways

| API | Type | ID |
|---|---|---|
| Core Flask | REST | ztbap26rs2 |
| Authentication | REST | hbd117p6u7 |
| OAuth | REST | bpf6x36wj0 |
| Activities | REST | 1m4c74owqj |
| MCP delegation | REST | citc62as1a |
| MCP | HTTP | 04wy5kgbo2 |

### SSM Parameters

All parameters are stored as SecureString. Both namespaces support the live application.

| Namespace | Parameters |
|---|---|
| `/veloclicks/dev/` | anthropic-api-key, database-url, secret-key, strava-client-id, strava-client-secret |
| `/veloclicks/prod/` | database-url, secret-key, mcp-config, oauth-config |

### S3

| Bucket | Purpose |
|---|---|
| veloclicks-activities-prod-activitysnapshots-s7fapaipkocy | Activity snapshot storage |

### EventBridge

| Rule | Schedule |
|---|---|
| veloclicks-dev-app.strava.worker.tick | Every minute |

### IAM

Each Lambda function has a dedicated execution role. A separate role supports API Gateway access logging.

### CloudWatch

| Log category | Retention |
|---|---|
| Lambda execution logs | Indefinite |
| REST API access logs | 7 days |
| MCP access logs | 14 days |

---

*Based on repository configuration and AWS resource inventory captured on 2 January 2027.*