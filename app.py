#!/usr/bin/env python3
import os
from aws_cdk import App, Environment
from infra.webapp_stack import WebAppStack

app = App()

env = Environment(
    account=os.getenv("CDK_DEFAULT_ACCOUNT"),
    region=os.getenv("CDK_DEFAULT_REGION")
)

WebAppStack(
    app,
    "WebAppStack",
    env=env,
    enable_rds=str(app.node.try_get_context("enableRds")).lower() == "true",
    certificate_arn=app.node.try_get_context("certificateArn") or None,
)

app.synth()
