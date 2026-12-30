# Two-Tier AWS Network & Permission Design

A college Cloud Computing assignment designing the **network architecture**, **least-privilege IAM policies**, and **runtime secrets flow** for a two-tier **Student Records** web application on AWS.

> **Design deliverable only.** No real AWS resources are created or billed.

## Repository Structure

| Path | What it contains |
| --- | --- |
| `docs/design.md` | Full design document: architecture diagram, CIDR plan, route tables, security groups, IAM model, secrets flow, trade-offs, and limitations |
| `policies/ec2-trust-policy.json` | Trust policy allowing EC2 to assume the app role |
| `policies/app-role-policy.json` | Least-privilege permissions for the EC2 application role |
| `policies/deployer-policy.json` | Separate policy for deployers/operators (SSM Session Manager and instance lifecycle) |
| `policies/vpce-secretsmanager-policy.json` | VPC endpoint policy restricting Secrets Manager access to the app role and exact secret |
| `app/config-example.py` | Short Python sample fetching the DB password from Secrets Manager at runtime |
| `scripts/validate.py` | Validation script that checks every policy JSON file parses cleanly |
| `.gitignore` | Excludes `.env`, private keys, and credential files |

## How to Review It

1. Read [docs/design.md](docs/design.md) from top to bottom for the network layout, rules, and design decisions.
2. Open each JSON file in `policies/` and check that placeholders (`<ACCOUNT_ID>`, `<REGION>`, `<RANDOM_SUFFIX>`) are used instead of real account details or secrets.
3. Review [app/config-example.py](app/config-example.py) to confirm no database password or key is hardcoded.

## How to Validate the JSON Policies

Requires Python 3 (standard library only, no extra installs):

```bash
python scripts/validate.py
```

Expected output prints `OK:` for each file in `policies/` and exits with code `0`.
