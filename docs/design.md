# Two-Tier AWS Design: Student Records Web App

## 1. Overview

This document describes the **network** and **permission** design for a small two-tier **Student Records** web application running on AWS.

- **Tier 1 (Application tier):** EC2 servers running the web app on port `8080`.
- **Tier 2 (Database tier):** Amazon RDS for PostgreSQL listening on port `5432`.
- **Entry point:** An internet-facing Application Load Balancer (ALB) receiving HTTPS traffic on port `443`.
- **Scope:** Design deliverable only. No real AWS resources are created.

### Placeholders Used in Policies

| Placeholder | Meaning |
| --- | --- |
| `<ACCOUNT_ID>` | 12-digit AWS account ID |
| `<REGION>` | AWS region (e.g., `us-east-1`) |
| `<RANDOM_SUFFIX>` | 6-character suffix AWS automatically appends to a Secrets Manager secret ARN |

---

## 2. Architecture Diagram

```mermaid
flowchart TB
    Internet(["Internet Users"])
    Operator(["Admin / Operator"])

    subgraph AWS["AWS Region &lt;REGION&gt;"]
        subgraph VPC["VPC: 10.0.0.0/16"]
            IGW["Internet Gateway"]

            subgraph AZ1["Availability Zone A"]
                PubA["Public Subnet A<br/>10.0.1.0/24<br/>(ALB)"]
                AppA["Private App Subnet A<br/>10.0.11.0/24<br/>(EC2, no public IP)"]
                DBA["Private DB Subnet A<br/>10.0.21.0/24<br/>(RDS Primary)"]
            end

            subgraph AZ2["Availability Zone B"]
                PubB["Public Subnet B<br/>10.0.2.0/24<br/>(ALB)"]
                AppB["Private App Subnet B<br/>10.0.12.0/24<br/>(EC2, no public IP)"]
                DBB["Private DB Subnet B<br/>10.0.22.0/24<br/>(RDS Standby)"]
            end

            VPCE["Interface VPC Endpoints<br/>(Secrets Manager, SSM,<br/>ssmmessages, ec2messages)"]
        end

        SM["AWS Secrets Manager<br/>(student-records/db-app-user)"]
        SSM["AWS Systems Manager<br/>(Session Manager)"]
    end

    Internet -->|"HTTPS 443"| IGW
    IGW --> PubA
    IGW --> PubB
    PubA -->|"HTTP 8080"| AppA
    PubB -->|"HTTP 8080"| AppB
    AppA -->|"TCP 5432"| DBA
    AppB -->|"TCP 5432"| DBA
    DBA -.->|"Multi-AZ sync"| DBB
    AppA -->|"HTTPS 443"| VPCE
    AppB -->|"HTTPS 443"| VPCE
    VPCE -->|"PrivateLink"| SM
    VPCE -->|"PrivateLink"| SSM
    Operator -->|"IAM auth (no SSH)"| SSM
```

---

## 3. VPC and CIDR Allocation Table

One VPC (`10.0.0.0/16` — 65,536 IP addresses) spans **2 Availability Zones** for high availability. Each subnet is a `/24` (256 total IPs; 251 usable after AWS reserves 5 IPs per subnet).

| Subnet Name | Type | Availability Zone | CIDR Block | Resources Placed Here |
| --- | --- | --- | --- | --- |
| `public-a` | Public | `<REGION>a` | `10.0.1.0/24` | Application Load Balancer (only) |
| `public-b` | Public | `<REGION>b` | `10.0.2.0/24` | Application Load Balancer (only) |
| `private-app-a` | Private | `<REGION>a` | `10.0.11.0/24` | EC2 app server (no public IP), VPC endpoint ENIs |
| `private-app-b` | Private | `<REGION>b` | `10.0.12.0/24` | EC2 app server (no public IP), VPC endpoint ENIs |
| `private-db-a` | Private | `<REGION>a` | `10.0.21.0/24` | RDS PostgreSQL primary (no internet route) |
| `private-db-b` | Private | `<REGION>b` | `10.0.22.0/24` | RDS PostgreSQL standby (no internet route) |

> **Why leave gaps between ranges?**
> Grouping public (`10.0.1–2`), app (`10.0.11–12`), and database (`10.0.21–22`) subnets makes the IP range easy to read and leaves room to add a third AZ later without renumbering.

---

## 4. Route Tables

Each subnet type has its own route table so public and private networks stay strictly separated.

### Public Route Table (attached to `public-a`, `public-b`)

| Destination | Target | Purpose |
| --- | --- | --- |
| `10.0.0.0/16` | `local` | Traffic inside the VPC |
| `0.0.0.0/0` | Internet Gateway (`igw-student-records`) | Lets the ALB receive traffic from internet users |

### Private App Route Table (attached to `private-app-a`, `private-app-b`)

| Destination | Target | Purpose |
| --- | --- | --- |
| `10.0.0.0/16` | `local` | Traffic to ALB, RDS, and VPC endpoint ENIs |

No `0.0.0.0/0` route exists. There is **no NAT gateway**. The EC2 instances reach AWS services privately through **Interface VPC Endpoints** (PrivateLink).

### Private Database Route Table (attached to `private-db-a`, `private-db-b`)

| Destination | Target | Purpose |
| --- | --- | --- |
| `10.0.0.0/16` | `local` | Traffic inside the VPC (only EC2 app servers can pass the SG) |

No internet route exists at all.

---

## 5. VPC Endpoints (Instead of a NAT Gateway)

All four endpoints are **Interface VPC Endpoints** placed in `private-app-a` and `private-app-b`, protected by `vpce-sg`, with Private DNS enabled:

| Service Name | Endpoint | Why the app needs it |
| --- | --- | --- |
| `com.amazonaws.<REGION>.secretsmanager` | Secrets Manager | Fetch the database password at runtime |
| `com.amazonaws.<REGION>.ssm` | Systems Manager | Register the EC2 instance with SSM Session Manager |
| `com.amazonaws.<REGION>.ssmmessages` | SSM Messages | Open control and data channels for interactive sessions |
| `com.amazonaws.<REGION>.ec2messages` | EC2 Messages | Agent message channel used by SSM Agent |

The Secrets Manager endpoint also has a **VPC endpoint policy** ([policies/vpce-secretsmanager-policy.json](../policies/vpce-secretsmanager-policy.json)) so only the app role can read the exact student records secret through it.

---

## 6. Security Groups (Inbound and Outbound Rules)

Security groups in AWS are **stateful**: return traffic for an allowed connection is automatically permitted. No SSH port (`22`) is open anywhere.

| Security Group | Attached To | Direction | Protocol / Port | Source or Destination | Purpose |
| --- | --- | --- | --- | --- | --- |
| `alb-sg` | ALB | Inbound | TCP `443` | `0.0.0.0/0` | Accept HTTPS from internet users |
| `alb-sg` | ALB | Outbound | TCP `8080` | `app-sg` | Forward requests to app servers |
| `app-sg` | EC2 app servers | Inbound | TCP `8080` | `alb-sg` | Accept traffic only from the ALB |
| `app-sg` | EC2 app servers | Outbound | TCP `5432` | `db-sg` | Connect to RDS PostgreSQL |
| `app-sg` | EC2 app servers | Outbound | TCP `443` | `vpce-sg` | Reach Secrets Manager and SSM VPC endpoints |
| `db-sg` | RDS PostgreSQL | Inbound | TCP `5432` | `app-sg` | Accept DB connections only from app servers |
| `db-sg` | RDS PostgreSQL | Outbound | *(none)* | *(none)* | RDS never initiates outbound connections |
| `vpce-sg` | VPC endpoint ENIs | Inbound | TCP `443` | `app-sg` | Accept PrivateLink HTTPS only from app servers |
| `vpce-sg` | VPC endpoint ENIs | Outbound | *(none)* | *(none)* | Endpoints only reply to inbound requests |

**Nothing else is allowed.** In particular:
- No port `22` (SSH) rule exists anywhere.
- The ALB cannot talk directly to the database.
- The database cannot initiate outbound traffic.
- Traffic from `app-sg` to the internet is blocked at both the route table and security group layers.

---

## 7. IAM & Least-Privilege Permission Model

### Attached Policy Documents

1. **EC2 Trust Policy** — [policies/ec2-trust-policy.json](../policies/ec2-trust-policy.json)
   - Allows only the EC2 service (`ec2.amazonaws.com`) in `<ACCOUNT_ID>` to assume the `student-records-app-role`.
   - Uses `aws:SourceAccount` to guard against the confused-deputy problem.

2. **App Role Permissions Policy** — [policies/app-role-policy.json](../policies/app-role-policy.json)
   - `secretsmanager:GetSecretValue` — scoped to the **single exact secret ARN** and only the `AWSCURRENT` version stage.
   - SSM Session Manager core actions (`ssm:UpdateInstanceInformation`, `ssmmessages:*`, `ec2messages:*` — explicitly listed, no wildcard actions).

3. **Deployer / Operator Policy** — [policies/deployer-policy.json](../policies/deployer-policy.json)
   - Kept **separate** from the runtime app role so humans/CI cannot read the app's DB password through the app role.
   - Allows starting SSM Session Manager sessions only on instances tagged `App=student-records` using `SSM-SessionManagerRunShell`.
   - Allows managing/terminating only the user's own SSM sessions.
   - Allows `ec2:StartInstances`, `ec2:StopInstances`, and `ec2:RebootInstances` only on instances tagged `App=student-records`.
   - Allows `iam:PassRole` only for `student-records-app-role` and only to `ec2.amazonaws.com`.

4. **Secrets Manager VPC Endpoint Policy** — [policies/vpce-secretsmanager-policy.json](../policies/vpce-secretsmanager-policy.json)
   - Second layer of defense at the network boundary: allows **only** `student-records-app-role` to call `secretsmanager:GetSecretValue` on the **single** secret ARN through this endpoint.

### Why Some Statements Use `"Resource": "*"`

None of the policies use `"*"` for `Action`. A few statements use `"Resource": "*"` because **AWS does not support resource-level permissions** for those specific API actions:

| Policy File | Actions | Why AWS requires `Resource: "*"` |
| --- | --- | --- |
| `app-role-policy.json` | `ssm:UpdateInstanceInformation` | Agent heartbeat API; AWS requires `*` |
| `app-role-policy.json` | `ssmmessages:CreateControlChannel`, `CreateDataChannel`, `OpenControlChannel`, `OpenDataChannel` | Session Manager messaging channels do not support resource ARNs |
| `app-role-policy.json` | `ec2messages:AcknowledgeMessage`, `DeleteMessage`, `FailMessage`, `GetEndpoint`, `GetMessages`, `SendReply` | Legacy SSM agent message channel actions do not support resource ARNs |
| `deployer-policy.json` | `ssm:DescribeSessions`, `GetConnectionStatus`, `DescribeInstanceProperties`, `ec2:DescribeInstances` | Read-only list/describe calls required by the SSM console/CLI; AWS requires `*` |

---

## 8. Runtime Secrets Flow

1. The database password for the **limited** app database user (`student_app` — not the RDS master user) is stored in **AWS Secrets Manager** at `student-records/db-app-user`.
2. The RDS **master user** credentials are kept separate and are never given to the web application.
3. No password, key, or `.env` file is stored in the Git repository or on the EC2 disk.
4. When the app starts on EC2 (see [app/config-example.py](../app/config-example.py)):
   - `boto3` automatically gets short-lived temporary credentials from the EC2 **IAM role** (`student-records-app-role`).
   - It calls `secretsmanager:GetSecretValue` over HTTPS (`443`) to the Secrets Manager **VPC endpoint** (`vpce-sg`).
   - AWS checks **both** the IAM role policy **and** the VPC endpoint policy.
   - If allowed, Secrets Manager returns the current (`AWSCURRENT`) secret value containing the host, port, database name, limited username (`student_app`), and password.
   - The app opens its PostgreSQL connection to RDS on port `5432` inside the private network.

---

## 9. Key Design Decisions and Trade-offs

| Decision | Why We Chose It | Trade-off |
| --- | --- | --- |
| **VPC Endpoints instead of NAT Gateway** | Keeps all AWS API traffic private inside the AWS network; avoids giving private instances any path to the public internet. | No outbound internet access for OS patches or external package installs (must be handled via private mirrors or AMIs). Four interface endpoints also have an hourly cost in real AWS. |
| **SSM Session Manager instead of SSH** | No port `22` open, no bastion host, no SSH keys to lose or leak, and sessions are authenticated with IAM. | Requires the SSM Agent to be installed and 3 SSM VPC endpoints to be present. |
| **Separate App Role and Deployer Policy** | Follows least privilege: a compromised app server cannot start/stop EC2 instances, and an operator cannot accidentally use the app role's secret policy. | Slightly more IAM policies to review and maintain. |
| **Limited DB User (`student_app`)** | Even if the app had a bug like SQL injection, it cannot drop databases or manage RDS admin accounts. | Requires an initial setup step to create the limited user with only `SELECT`/`INSERT`/`UPDATE`/`DELETE` on the app tables. |
| **2 Availability Zones** | Matches the assignment scope and ensures high availability for both the ALB and RDS. | Higher cost than a single-AZ lab setup in real AWS. |

---

## 10. Limitations

- **No OS patching / internet egress path:** Because there is no NAT gateway, EC2 servers cannot run `apt`/`yum` directly from the internet. In production, use pre-baked hardened AMIs or an S3 gateway endpoint / private repo.
- **No automatic TLS certificate or WAF config:** The ALB listens on port `443`, assuming an ACM certificate is attached during deployment. WAF rules and HTTP-to-HTTPS redirects are outside this design's scope.
- **No secret rotation Lambda:** This design stores the DB secret securely and reads `AWSCURRENT`, but does not include the optional Lambda function for automatic password rotation.
- **No CloudTrail / VPC Flow Logs:** Audit logging is omitted to keep this assignment design small and easy to explain, though it is recommended for production.
- **Not deployed or tested in a live AWS account:** Because no real AWS resources may be created, policies are validated for JSON syntax and checked against official AWS documentation rather than run live with `iam:SimulatePrincipalPolicy`.
