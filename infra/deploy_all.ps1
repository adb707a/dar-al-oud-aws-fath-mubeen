# ============================================================================
#  deploy_all.ps1  —  Dar Al-Oud: one-command AWS deployment (sandbox6)
# ============================================================================
#  Deploys the ENTIRE architecture with a single command once the AWS account
#  is available:
#    1. Packages & uploads the AI assistant Lambda code to S3.
#    2. Creates/updates the CloudFormation stack.
#    3. Uploads the 30 product images to the S3/CloudFront bucket.
#    4. Deploys the store + assistant code to the EC2 instances via SSM and
#       starts both (store on :8000, assistant on :8001 behind Nginx).
#    5. Loads store.sql into RDS.
#
#  sandbox6 rules enforced here:
#    - Region is FORCED to us-east-1 (no other region is allowed).
#    - EC2 t3.micro only, RDS db.t3.micro with MultiAZ=false (in the template).
#
#  >>> DO NOT RUN THIS NOW. It is prepared for the day the AWS account is
#      active. It reads every secret from config.env (never committed).
#
#  Usage (from the project root, after `aws configure`):
#     ./infra/deploy_all.ps1
# ============================================================================

[CmdletBinding()]
param(
    [string]$StackName = "dar-al-oud-aws-fath-mubeen"
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot   # project root (DarAlOud_Hackathon)

# ---- 0. Region is MANDATORY us-east-1 (sandbox6) ---------------------------
$Region = "us-east-1"
Write-Host "Region forced to us-east-1 (sandbox6 requirement)." -ForegroundColor Cyan

# ---- 1. Load secrets from config.env (never committed) ---------------------
$configPath = Join-Path $Root "config.env"
if (-not (Test-Path $configPath)) {
    Write-Error "config.env not found. Copy config.env.example to config.env and fill it in first."
}
$config = @{}
Get-Content $configPath | ForEach-Object {
    if ($_ -match '^\s*([^#=]+)=(.*)$') {
        $config[$Matches[1].Trim()] = $Matches[2].Trim()
    }
}

$AlertEmail = $config["ALERT_EMAIL"]
$Certificate = $config["CERTIFICATE_ARN"]
if (-not $AlertEmail) { Write-Error "ALERT_EMAIL is required in config.env." }

# ---- 2. Package the AI assistant Lambda (Bedrock path) ----------------------
Write-Host "[1/5] Packaging the AI assistant Lambda..." -ForegroundColor Cyan
$assistantDir = Join-Path $Root "ai_assistant"
$zipPath      = Join-Path $env:TEMP "assistant.zip"
$staging      = Join-Path $env:TEMP "assistant_pkg"
if (Test-Path $zipPath) { Remove-Item $zipPath }
if (Test-Path $staging) { Remove-Item $staging -Recurse -Force }
New-Item -ItemType Directory -Path $staging | Out-Null
Copy-Item (Join-Path $assistantDir "app.py")           $staging
Copy-Item (Join-Path $assistantDir "lambda_handler.py") $staging
Copy-Item (Join-Path $assistantDir "catalog_30.json")  $staging
New-Item -ItemType Directory -Path (Join-Path $staging "static") | Out-Null
Copy-Item (Join-Path $assistantDir "static\widget.js")  (Join-Path $staging "static")
Copy-Item (Join-Path $assistantDir "static\widget.css") (Join-Path $staging "static")

Push-Location $staging
pip install --target . --quiet Flask==3.1.3 boto3==1.36.5 2>$null
Compress-Archive -Path "$staging\*" -DestinationPath $zipPath -Force
Pop-Location

$s3bucket = "dar-al-oud-deploy-$($config['AWS_ACCOUNT_ID'])"
aws s3 mb "s3://$s3bucket" --region $Region 2>$null
aws s3 cp $zipPath "s3://$s3bucket/lambda/assistant.zip" --region $Region

# ---- 3. Deploy the CloudFormation stack -------------------------------------
Write-Host "[2/5] Deploying CloudFormation stack '$StackName'..." -ForegroundColor Cyan
$template = Join-Path $PSScriptRoot "cloudformation.yaml"
$params = @(
    "Environment=prod",
    "BedrockRegion=$Region",
    "AlertEmail=$AlertEmail",
    "AssistantS3Bucket=$s3bucket",
    "AssistantS3Key=lambda/assistant.zip"
)
if ($Certificate) { $params += "CertificateArn=$Certificate" }

$paramsArg = $params | ForEach-Object {
    "ParameterKey=$($_.Split('=')[0]),ParameterValue=$($_.Split('=')[1])"
}

aws cloudformation deploy `
    --template-file $template `
    --stack-name $StackName `
    --capabilities CAPABILITY_NAMED_IAM `
    --parameter-overrides $params `
    --region $Region

# ---- 4. Upload product images -------------------------------------------------
Write-Host "[3/5] Uploading product images to the CDN bucket..." -ForegroundColor Cyan
$imagesDir = Join-Path $Root "dar-al-oud-store\images"
$imageBucket = "dar-al-oud-images-$($config['AWS_ACCOUNT_ID'])-$Region"
aws s3 sync $imagesDir "s3://$imageBucket/" --region $Region

# ---- 5. Deploy store + assistant code to EC2 via Session Manager --------------
Write-Host "[4/5] Deploying store + assistant to the EC2 instances..." -ForegroundColor Cyan

# Bundle the store + assistant source into a tarball and upload it.
$bundle = Join-Path $env:TEMP "app-bundle.tar.gz"
Push-Location $Root
tar -czf $bundle dar-al-oud-store ai_assistant 2>$null
Pop-Location
aws s3 cp $bundle "s3://$s3bucket/app/app-bundle.tar.gz" --region $Region

$outputs = aws cloudformation describe-stacks --stack-name $StackName --region $Region `
    --query "Stacks[0].Outputs" --output json | ConvertFrom-Json
$dbEndpoint = ($outputs | Where-Object OutputKey -eq 'DatabaseEndpoint').OutputValue
$cfDomain   = ($outputs | Where-Object OutputKey -eq 'CloudFrontDomainName').OutputValue

# Resolve the DB password from Secrets Manager (never printed).
$secretArn = aws secretsmanager list-secrets --region $Region `
    --query "SecretList[?starts_with(Name, '$StackName-db-secret')].ARN" --output text

$bootstrap = @"
#!/bin/bash
set -e
mkdir -p /opt/dar-al-oud
aws s3 cp s3://$s3bucket/app/app-bundle.tar.gz /tmp/app-bundle.tar.gz --region $Region
tar -xzf /tmp/app-bundle.tar.gz -C /opt/dar-al-oud
pip3 install -q Flask PyMySQL cryptography gunicorn python-dotenv

# Store .env (values from SSM/Secrets — no secrets in the repo)
DB_PASSWORD=\$(aws secretsmanager get-secret-value --secret-id $secretArn --query SecretString --output text --region $Region | python3 -c 'import sys,json; print(json.load(sys.stdin)["password"])')
cat > /opt/dar-al-oud/dar-al-oud-store/.env <<ENV
DB_HOST=$dbEndpoint
DB_PORT=3306
DB_USER=store
DB_PASSWORD=\$DB_PASSWORD
DB_NAME=store
IMAGE_BASE_URL=https://$cfDomain
SECRET_KEY=\$(aws ssm get-parameter --name /$StackName/app/SECRET_KEY --with-decryption --query Parameter.Value --output text --region $Region)
ENV

# Assistant .env (Bedrock mode)
cat > /opt/dar-al-oud/ai_assistant/.env <<ENV
AI_MODE=bedrock
BedrockRegion=$Region
GUARDRAIL_IDENTIFIER=\$(aws ssm get-parameter --name /$StackName/app/guardrail_id --query Parameter.Value --output text --region $Region 2>/dev/null || echo '')
GUARDRAIL_VERSION=\$(aws ssm get-parameter --name /$StackName/app/guardrail_version --query Parameter.Value --output text --region $Region 2>/dev/null || echo '')
ENV

# systemd units
cat > /etc/systemd/system/dar-al-oud-store.service <<UNIT
[Unit]
Description=Dar Al-Oud store
After=network.target
[Service]
WorkingDirectory=/opt/dar-al-oud/dar-al-oud-store
ExecStart=/usr/bin/gunicorn -w 2 -b 0.0.0.0:8000 app:app
Restart=always
[Install]
WantedBy=multi-user.target
UNIT

cat > /etc/systemd/system/dar-al-oud-assistant.service <<UNIT
[Unit]
Description=Dar Al-Oud gift assistant
After=network.target
[Service]
WorkingDirectory=/opt/dar-al-oud/ai_assistant
ExecStart=/usr/bin/python3 app.py
Restart=always
[Install]
WantedBy=multi-user.target
UNIT

systemctl daemon-reload
systemctl enable --now dar-al-oud-store dar-al-oud-assistant
systemctl restart nginx
"@

$asgName = aws autoscaling describe-auto-scaling-groups `
    --query "AutoScalingGroups[?contains(AutoScalingGroupName, '$StackName')].AutoScalingGroupName" `
    --output text --region $Region
$instanceIds = aws autoscaling describe-auto-scaling-groups `
    --auto-scaling-group-names $asgName `
    --query "AutoScalingGroups[0].Instances[].InstanceId" --output text --region $Region

foreach ($id in $instanceIds) {
    Write-Host "  Bootstrapping instance $id ..." -ForegroundColor Yellow
    aws ssm send-command --instance-ids $id --document-name "AWS-RunShellScript" `
        --parameters commands="$bootstrap" --region $Region | Out-Null
}

# ---- 6. Load store.sql into RDS (once) --------------------------------------
Write-Host "[5/5] Loading store.sql into RDS..." -ForegroundColor Cyan
Write-Host "  Once an instance is ready, run inside it:" -ForegroundColor Yellow
Write-Host "    cd /opt/dar-al-oud/dar-al-oud-store" -ForegroundColor Yellow
Write-Host "    python3 load_data.py --yes" -ForegroundColor Yellow

Write-Host ""
Write-Host "======================== Deployment complete ========================" -ForegroundColor Green
$outputs | ForEach-Object { Write-Host ("  {0,-28} {1}" -f $_.OutputKey, $_.OutputValue) }
Write-Host "Store (ALB):           $($outputs | Where-Object OutputKey -eq 'LoadBalancerDnsName' | Select-Object -Expand OutputValue)"
Write-Host "Images (CloudFront):   $cfDomain"
Write-Host "Gift assistant (URL):  $($outputs | Where-Object OutputKey -eq 'AssistantFunctionUrl' | Select-Object -Expand OutputValue)"
Write-Host "=====================================================================" -ForegroundColor Green
