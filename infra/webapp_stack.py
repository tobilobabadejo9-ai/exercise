from aws_cdk import (
    Stack,
    Duration,
    CfnOutput,
    aws_ec2 as ec2,
    aws_autoscaling as autoscaling,
    aws_ecs as ecs,
    aws_elasticloadbalancingv2 as elbv2,
    aws_iam as iam,
    aws_logs as logs,
    aws_s3 as s3,
    aws_rds as rds,
    aws_certificatemanager as acm,
)
from constructs import Construct


class WebAppStack(Stack):
    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        enable_rds: bool = False,
        certificate_arn: str | None = None,
        **kwargs,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)

        # -----------------
        # VPC (2 AZs)
        # -----------------
        vpc = ec2.Vpc(
            self,
            "Vpc",
            max_azs=2,
            nat_gateways=1,
            subnet_configuration=[
                ec2.SubnetConfiguration(
                    name="Public",
                    subnet_type=ec2.SubnetType.PUBLIC,
                    cidr_mask=24,
                ),
                ec2.SubnetConfiguration(
                    name="Private",
                    subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS,
                    cidr_mask=24,
                ),
            ],
        )

        # -----------------
        # Security Groups
        # -----------------
        alb_sg = ec2.SecurityGroup(
            self,
            "AlbSG",
            vpc=vpc,
            description="ALB security group (allow 80/443 from the world)",
            allow_all_outbound=True,
        )
        alb_sg.add_ingress_rule(ec2.Peer.any_ipv4(), ec2.Port.tcp(80), "HTTP from anywhere")
        alb_sg.add_ingress_rule(ec2.Peer.any_ipv4(), ec2.Port.tcp(443), "HTTPS from anywhere")

        instances_sg = ec2.SecurityGroup(
            self,
            "InstancesSG",
            vpc=vpc,
            description="ECS hosts security group",
            allow_all_outbound=True,
        )
        # Dynamic host ports used by ECS tasks on EC2 (bridge mode)
        instances_sg.add_ingress_rule(
            alb_sg, ec2.Port.tcp_range(32768, 65535), "Allow ALB to reach dynamic host ports"
        )

        # -----------------
        # S3 Bucket (private)
        # -----------------
        bucket = s3.Bucket(
            self,
            "AssetsBucket",
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            encryption=s3.BucketEncryption.S3_MANAGED,
            enforce_ssl=True,
            versioned=True,
        )

        # -----------------
        # ECS Cluster (EC2)
        # -----------------
        cluster = ecs.Cluster(self, "Cluster", vpc=vpc)

        # IAM role for EC2 instances (ECS hosts)
        instance_role = iam.Role(
            self,
            "EcsInstanceRole",
            assumed_by=iam.ServicePrincipal("ec2.amazonaws.com"),
            description="Role for ECS EC2 hosts to talk to ECS/SSM and read S3/CloudWatch",
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name("AmazonSSMManagedInstanceCore"),
                iam.ManagedPolicy.from_aws_managed_policy_name("CloudWatchAgentServerPolicy"),
                iam.ManagedPolicy.from_aws_managed_policy_name("AmazonS3ReadOnlyAccess"),
                iam.ManagedPolicy.from_aws_managed_policy_name(
                    "service-role/AmazonEC2ContainerServiceforEC2Role"
                ),
            ],
        )

        user_data = ec2.UserData.for_linux()
        user_data.add_commands(
            f'echo "ECS_CLUSTER={cluster.cluster_name}" >> /etc/ecs/ecs.config',
            'echo "ECS_ENABLE_CONTAINER_METADATA=true" >> /etc/ecs/ecs.config',
        )

        # -----------------
        # Auto Scaling Group via Launch Template (use ec2.LaunchTemplate)
        # -----------------
        lt = ec2.LaunchTemplate(
            self,
            "EcsLt",
            machine_image=ecs.EcsOptimizedImage.amazon_linux2(),
            instance_type=ec2.InstanceType("t3.small"),
            role=instance_role,                # attaches instance profile
            security_group=instances_sg,
            user_data=user_data,
            detailed_monitoring=True,
        )

        asg = autoscaling.AutoScalingGroup(
            self,
            "EcsAsg",
            vpc=vpc,
            vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS),
            min_capacity=2,
            max_capacity=4,
            desired_capacity=2,
            launch_template=lt,  # use Launch Template (no LaunchConfiguration)
        )

        capacity_provider = ecs.AsgCapacityProvider(
            self,
            "AsgCapacityProvider",
            auto_scaling_group=asg,
            enable_managed_termination_protection=False,
        )
        cluster.add_asg_capacity_provider(capacity_provider)

        # -----------------
        # Task Definition & Service
        # -----------------
        log_group = logs.LogGroup(self, "AppLogs", retention=logs.RetentionDays.ONE_WEEK)

        execution_role = iam.Role(
            self,
            "EcsExecutionRole",
            assumed_by=iam.ServicePrincipal("ecs-tasks.amazonaws.com"),
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name(
                    "service-role/AmazonECSTaskExecutionRolePolicy"
                )
            ],
        )

        task_role = iam.Role(
            self,
            "AppTaskRole",
            assumed_by=iam.ServicePrincipal("ecs-tasks.amazonaws.com"),
        )
        # Least-privilege read access for the app to its bucket (adjust if write is needed)
        bucket.grant_read(task_role)

        task_def = ecs.Ec2TaskDefinition(
            self,
            "TaskDef",
            network_mode=ecs.NetworkMode.BRIDGE,
            execution_role=execution_role,
            task_role=task_role,
        )

        container = task_def.add_container(
            "Web",
            image=ecs.ContainerImage.from_registry("nginx:latest"),
            logging=ecs.LogDrivers.aws_logs(stream_prefix="web", log_group=log_group),
            memory_reservation_mib=128,
        )
        container.add_port_mappings(
            ecs.PortMapping(container_port=80)  # hostPort=0 (dynamic)
        )

        service = ecs.Ec2Service(
            self,
            "Service",
            cluster=cluster,
            task_definition=task_def,
            desired_count=2,
            # place evenly across AZs and balance by memory
            placement_strategies=[
                ecs.PlacementStrategy.spread_across_instances(),
                ecs.PlacementStrategy.packed_by_memory(),
            ],
        )

        # -----------------
        # Application Load Balancer
        # -----------------
        alb = elbv2.ApplicationLoadBalancer(
            self,
            "Alb",
            vpc=vpc,
            internet_facing=True,
            security_group=alb_sg,
            vpc_subnets=ec2.SubnetSelection(subnet_type=ec2.SubnetType.PUBLIC),
        )

        # Target group that the ECS service will register to
        tg = elbv2.ApplicationTargetGroup(
            self,
            "EcsTg",
            vpc=vpc,
            protocol=elbv2.ApplicationProtocol.HTTP,
            port=80,
            target_type=elbv2.TargetType.INSTANCE,  # ECS on EC2 (bridge mode) => instance targets
            health_check=elbv2.HealthCheck(
                path="/",
                healthy_http_codes="200,301,302",
                interval=Duration.seconds(30),
                timeout=Duration.seconds(5),
            ),
            deregistration_delay=Duration.seconds(30),
        )

        # Let the ECS service attach itself (register dynamic ports for each task)
        service.attach_to_application_target_group(tg)

        # Listeners
        cert = (
            acm.Certificate.from_certificate_arn(self, "AlbCert", certificate_arn)
            if certificate_arn
            else None
        )

        if cert:
            # HTTPS listener forwards to ECS
            alb.add_listener(
                "HttpsListener",
                port=443,
                certificates=[cert],
                open=True,
                default_action=elbv2.ListenerAction.forward([tg]),
            )
            # HTTP listener redirects to HTTPS
            http_listener = alb.add_listener("HttpListener", port=80, open=True)
            http_listener.add_action(
                "RedirectToHttps",
                action=elbv2.ListenerAction.redirect(protocol="HTTPS", port="443"),
            )
        else:
            # HTTP only
            alb.add_listener(
                "HttpListener",
                port=80,
                open=True,
                default_action=elbv2.ListenerAction.forward([tg]),
            )

        # -----------------
        # Optional RDS (PostgreSQL)
        # -----------------
        db_endpoint = None
        if enable_rds:
            db_sg = ec2.SecurityGroup(self, "DbSG", vpc=vpc, description="RDS SG")
            # Allow connections from ECS hosts (bridge mode => source is instance ENI)
            db_sg.add_ingress_rule(
                instances_sg, ec2.Port.tcp(5432), "PostgreSQL from ECS hosts"
            )

            db = rds.DatabaseInstance(
                self,
                "Postgres",
                engine=rds.DatabaseInstanceEngine.postgres(
                    version=rds.PostgresEngineVersion.VER_15
                ),
                vpc=vpc,
                vpc_subnets=ec2.SubnetSelection(
                    subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS
                ),
                instance_type=ec2.InstanceType.of(
                    ec2.InstanceClass.BURSTABLE3, ec2.InstanceSize.MICRO
                ),
                multi_az=False,
                allocated_storage=20,
                storage_encrypted=True,
                security_groups=[db_sg],
                publicly_accessible=False,
                deletion_protection=False,
                backup_retention=Duration.days(7),
                credentials=rds.Credentials.from_generated_secret("postgres"),  # Secrets Manager
            )
            db_endpoint = db.instance_endpoint.hostname

        # -----------------
        # Outputs
        # -----------------
        CfnOutput(self, "AlbDnsName", value=alb.load_balancer_dns_name)
        CfnOutput(self, "AssetsBucketName", value=bucket.bucket_name)
        if db_endpoint:
            CfnOutput(self, "RdsEndpoint", value=db_endpoint)