

# AWS CDK Web Application Infrastructure

This project is built with **AWS CDK (Python)** and provisions a complete web application infrastructure on AWS. The goal was to design something realistic, secure, and scalable while still being simple enough to understand.

The stack brings together networking, compute, load balancing, storage, logging, and (optionally) a managed database.

---

## How the Stack Was Built

The stack follows a layered approach:

* **Networking first**: a VPC with public and private subnets across two availability zones. A NAT Gateway is included so that private resources can still reach the internet securely.
* **Security next**: security groups are defined explicitly. The ALB only accepts HTTP/HTTPS, and ECS hosts only accept dynamic ports from the ALB’s SG.
* **Compute layer**: an ECS cluster using the EC2 launch type. Instead of older Launch Configurations, the cluster uses a Launch Template + Auto Scaling Group for better flexibility.
* **Application layer**: a simple NGINX container running as ECS tasks. Tasks publish logs to CloudWatch.
* **Edge layer**: an Application Load Balancer routes external traffic into the ECS service. It supports both HTTP and HTTPS (if an ACM certificate ARN is provided).
* **Storage**: a private, versioned, SSL-enforced S3 bucket for static assets.
* **Database (optional)**: an RDS PostgreSQL instance that runs in the private subnets, fully encrypted and locked down to only accept traffic from ECS hosts.

---

## Code Structure and How CDK Works

* **`app.py`** is the entry point. It instantiates the `WebAppStack` defined in the `infra/` folder.
* **`infra/webapp_stack.py`** is where all resources are defined. It’s written in sections so it’s easy to follow: VPC → Security → S3 → ECS → ASG →  → ALB → RDS → Outputs.

CDK takes this Python code and synthesizes it into a CloudFormation template. When you run `cdk deploy`, that template is submitted to CloudFormation, which then provisions the resources in your AWS account.

This means the Python code is not just describing the infrastructure, it *is* the infrastructure.

---

## Flow of Resource Provisioning

When deployed, the flow looks like this:

1. **VPC** is created with 2 AZs and subnet tiers.
2. **Security groups** are set up.
3. **S3 bucket** is provisioned (private, SSL enforced).
4. **ECS cluster** is created with a Launch Template and Auto Scaling Group (2–4 EC2 instances).
5. **ECS task definition** defines an NGINX container, with logs flowing into CloudWatch.
6. **ECS service** launches tasks on the cluster.
7. **ALB** is created, listeners are added, and a target group is linked to ECS tasks.
9. **Outputs** are printed: ALB DNS name, bucket name.

---

## Deployment Instructions

### 1. Prerequisites

* AWS account with proper IAM permissions
* AWS CLI installed (`aws configure`)
* Node.js + npm
* AWS CDK v2 (`npm install -g aws-cdk@2`)
* Python 3.9+

### 2. Install dependencies

```powershell
pip install -r requirements.txt
```

### 3. Bootstrap your environment (only once per region/account)

```powershell
cdk bootstrap -a "python app.py" 
```

### 4. Deploy the stack

```powershell
cdk deploy -a "python app.py"
```


### 5. Check outputs

When it finishes you’ll see:

* **AlbDnsName**  open it in a browser to test NGINX
* **AssetsBucketName**  S3 bucket for static files

Like this 
![alt text](images/image-15.png)



### 6. Clean up

```powershell
cdk destroy -a "python app.py"
```
![alt text](images/image-16.png)

## Evaluation Criteria

**Code Quality**

* The code is split into logical sections and written in Python with type hints and descriptive IDs.

**Infrastructure Design**

* Multi-AZ VPC with public/private separation.
* ALB only allows 80/443.
* ECS host security group only accepts traffic from the ALB.
* S3 bucket is private, encrypted, SSL enforced.
* IAM follows least privilege.
* Optional RDS is private, encrypted, and backed up.

**Use of CDK**

* Constructs like `Vpc`, `LaunchTemplate`, `AutoScalingGroup`, `Cluster`, `Service`, `ALB`, `Bucket`, `DatabaseInstance` are used effectively.
* Permissions are granted using CDK idioms like `bucket.grant_read(task_role)`.
* Features can be toggled at deploy time with context variables (`certificateArn`, `enableRds`).



# VPC
![alt text](images/image.png)

# Subnets 2-public and 2 private 
![alt text](images/image-1.png)

# Availability Zones are east-1a, and east-1b
Requirement and a good practice for availability.
![alt text](images/image-11.png)

# Ec2 instances 
![alt text](images/image-2.png)

# AutoScaling Groups
Min and Max limit are set with max to 4 and a pillar for better availability. 
![alt text](images/image-3.png)

# LoadBalancer 
![alt text](images/image-4.png)

# SecurityGroup: inbound has 443 and port 80 opened. 
Only http and https ports are opened for traffic. 
![alt text](images/image-5.png)

 OutBound has All traffic allowed
![alt text](images/image-6.png)

# Managed Tags
The tags has been added to the instanes and the cluster to estimate the budget and isolation between resources as a best practice.
![alt text](images/image-7.png)
![alt text](images/image-8.png)

# CloudWatch Monitoring 
![alt text](images/image-9.png)

# Ecs Cluster 
![alt text](images/image-12.png)

# Ecs Cluster Tasks
![alt text](images/image-13.png)

# Ecs Cluster Monitoring
The default moniroting of the ecs cluster is displayed below which shows the cpu utilization etc
![alt text](images/image-14.png)

# WebPage View 
The simple nginx application with the default view 
![alt text](images/image-10.png)