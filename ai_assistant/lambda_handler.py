"""AWS Lambda handler for the Dar Al-Oud Smart Gift Assistant.

Deploy app.py as an AWS Lambda function behind the API Gateway / ALB. Lambda
reads AI_MODE, BedrockRegion and the guardrail identifiers from the Lambda
environment variables set in cloudformation.yaml — never from code.

No AWS credentials are hard-coded: the Lambda execution role grants Bedrock
permissions, so boto3 picks them up automatically.
"""
import json

# Reuse the Flask application unchanged. Lambda (with a suitable runtime layer
# for Flask) can wrap it; this keeps one code base for local and cloud.
from app import app as flask_app


def handler(event, context):
    """Adapts API Gateway / ALB proxy events to the Flask app (WSGI)."""
    from werkzeug.test import EnvironBuilder
    from werkzeug.wrappers import Response

    method = event.get("httpMethod", "GET")
    path = event.get("path", "/")
    query = event.get("queryStringParameters") or {}
    headers = {k.lower(): v for k, v in (event.get("headers") or {}).items()}
    body = event.get("body") or ""

    builder = EnvironBuilder(
        method=method,
        path=path,
        query_string=query,
        headers=headers,
        data=body,
    )
    env = builder.get_environ()

    response = Response.from_app(flask_app, env)

    return {
        "statusCode": response.status_code,
        "headers": dict(response.headers),
        "body": response.get_data(as_text=True),
    }


def lambda_handler(event, context):
    return handler(event, context)
