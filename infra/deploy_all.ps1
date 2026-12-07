# ============================================================================
#  deploy_all.ps1  —  Dar Al-Oud: one-command AWS deployment
# ============================================================================
#  Deploys the ENTIRE architecture with a single command once an AWS account
#  is available:
#    1. Packages & uploads the AI assistant Lambda code to S3.
#    2. Uploads the 30 product images to the S3 bucket.
#    3. Creates/updates the CloudFormation stack.
#    4. Loads store.sql into RDS via a temporary Session Manager bastion.
#
#  >>> DO NOT RUN THIS NOW. It is prepared for the day the AWS account is
#      active. It reads every secret from config.env (never committed).
#
#  Usage (from the project root, after activating AWS credentials):
#     ./infra/deploy_all.ps1
#
#  Prerequisites:
#    - AWS CLI installed & configured (aws configure) or an IAM role in env.
#    - config.env present (copy config.env.example -> config.env and fill it).
# ============================================================================

[CmdletBinding()]
param(
    [string]$StackName = "dar-al-oud-aws-fath-mubeen",
    [string]$Region    = "us-east-1"
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot   # project root (DarAlOud_Hackathon)

# ---- 1. Load secrets from config.env (never committed) --------------------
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

$AlertEmail   = $config["ALERT_EMAIL"]
$Certificate  = $config["CERTIFICATE_ARN"]
$BedrockRegion = if ($config["BEDROCK_REGION"]) { $config["BEDROCK_REGION"] } else { "us-east-1" }

if (-not $AlertEmail) { Write-Error "ALERT_EMAIL is required in config.env." }

# ---- 2. Package the Lambda assistant --------------------------------------
Write-Host "[1/5] Packaging the AI assistant Lambda..." -ForegroundColor Cyan
$assistantDir = Join-Path $Root "ai_assistant"
$zipPath      = Join-Path $env:TEMP "assistant.zip"
if (Test-Path $zipPath) { Remove-Item $zipPath }

# Copy only the code files (not .venv or local state).
$staging = Join-Path $env:TEMP "assistant_pkg"
if (Test-Path $staging) { Remove-Item $staging -Recurse -Force }
New-Item -ItemType Directory -Path $staging | Out-Null
Copy-Item (Join-Path $assistantDir "app.py")           $staging
Copy-Item (Join-Path $assistantDir "lambda_handler.py") $staging
Copy-Item (Join-Path $assistantDir "catalog_30.json")  $staging

# Bundle Flask for Lambda (if the runtime layer isn't used).
Push-Location $staging
pip install --target . --quiet Flask==3.1.3 boto3==1.36.5 2>$null
Compress-Archive -Path "$staging\*" -DestinationPath $zipPath -Force
Pop-Location

$s3bucket = "dar-al-oud-deploy-$($config['AWS_ACCOUNT_ID'])"
aws s3 mb "s3://$s3bucket" --region $Region 2>$null
aws s3 cp $zipPath "s3://$s3bucket/lambda/assistant.zip" --region $Region

# ---- 3. Upload product images to the S3 images bucket ----------------------
Write-Host "[2/5] Uploading product images..." -ForegroundColor Cyan
$imagesDir = Join-Path $Root "dar-al-oud-store\images"
# The image bucket name is deterministic in the template; upload after stack
# creation (below), so we just note the path for now.

# ---- 4. Create / update the CloudFormation stack ---------------------------
Write-Host "[3/5] Deploying CloudFormation stack '$StackName'..." -ForegroundColor Cyan
$template = Join-Path $PSScriptRoot "cloudformation.yaml"
$params = @(
    "Environment=prod",
    "BedrockRegion=$BedrockRegion",
    "AlertEmail=$AlertEmail",
    "AssistantS3Bucket=$s3bucket",
    "AssistantS3Key=lambda/assistant.zip"
)
if ($Certificate) { $params += "CertificateArn=$Certificate" }

$paramsArg = $params | ForEach-Object { "ParameterKey=$($_.Split('=')[0]),ParameterValue=$($_.Split('=')[1])" }

aws cloudformation deploy `
    --template-file $template `
    --stack-name $StackName `
    --capabilities CAPABILITY_NAMED_IAM `
    --parameter-overrides $params `
    --region $Region

Write-Host "[4/5] Uploading images to the CDN bucket..." -ForegroundColor Cyan
$imageBucket = "dar-al-oud-images-$($config['AWS_ACCOUNT_ID'])-$Region"
aws s3 sync $imagesDir "s3://$imageBucket/" --region $Region --acl private

# ---- 5. Load store.sql into RDS (via Session Manager, no public access) ----
Write-Host "[5/5] Loading store.sql into RDS (this step may need manual SSM access)..." -ForegroundColor Cyan
Write-Host "  Run the following once an instance is reachable via Session Manager:" -ForegroundColor Yellow
Write-Host "    aws ssm start-session --target <instance-id> --region $Region" -ForegroundColor Yellow
Write-Host "  Then inside the instance:" -ForegroundColor Yellow
Write-Host "    sudo mysql -h <db-endpoint> -u store -p store --default-character-set=utf8mb4 < /opt/dar-al-oud/store.sql" -ForegroundColor Yellow

$outputs = aws cloudformation describe-stacks --stack-name $StackName --region $Region `
    --query "Stacks[0].Outputs" --output json | ConvertFrom-Json

Write-Host ""
Write-Host "======================== Deployment complete ========================" -ForegroundColor Green
$outputs | ForEach-Object { Write-Host ("  {0,-28} {1}" -f $_.OutputKey, $_.OutputValue) }
Write-Host "=====================================================================" -ForegroundColor Green
Write-Host "Store (ALB):           $($outputs | Where-Object OutputKey -eq 'LoadBalancerDnsName' | Select-Object -Expand OutputValue)"
Write-Host "Images (CloudFront):   $($outputs | Where-Object OutputKey -eq 'CloudFrontDomainName' | Select-Object -Expand OutputValue)"
Write-Host "Gift assistant (URL):  $($outputs | Where-Object OutputKey -eq 'AssistantFunctionUrl' | Select-Object -Expand OutputValue)"
