"""Example runtime configuration for the Student Records web app.

This is a design sample only. It shows how the EC2 application fetches
database credentials from AWS Secrets Manager at startup using the
instance's IAM role — with no passwords, API keys, or tokens stored in code.
"""

import json
import os
import boto3
from botocore.exceptions import ClientError


SECRET_ID = os.environ["DB_SECRET_ID"]  # e.g. "student-records/db-app-user"
AWS_REGION = os.environ["AWS_REGION"]   # e.g. "us-east-1"


def load_database_config() -> dict:
    """Fetch the limited database user's credentials from Secrets Manager."""
    client = boto3.client("secretsmanager", region_name=AWS_REGION)

    try:
        response = client.get_secret_value(
            SecretId=SECRET_ID,
            VersionStage="AWSCURRENT",
        )
    except ClientError as exc:
        raise RuntimeError(f"Failed to load database secret: {exc}") from exc

    secret = json.loads(response["SecretString"])

    # Expects a limited DB user (e.g. "student_app"), never the RDS master user.
    return {
        "host": secret["host"],
        "port": int(secret["port"]),
        "dbname": secret["dbname"],
        "username": secret["username"],
        "password": secret["password"],
    }


if __name__ == "__main__":
    # Design example: do not print the password in real application logs.
    config = load_database_config()
    print(f"Loaded DB config for user '{config['username']}' at {config['host']}:{config['port']}/{config['dbname']}")
