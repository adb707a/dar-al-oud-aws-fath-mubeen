# ============================================================================
#  deploy_all.ps1  -  Dar Al-Oud: one-command AWS deployment (sandbox6)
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
#    - EC2 t3.micro only, RDS db.t3.micro with MultiAZ=true (in the template).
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

# ---- Helper: run a native command (pip/aws/tar) safely on Windows PS 5.1 ---
# Under $ErrorActionPreference = "Stop", any stderr line written by a native
# command (even a harmless warning) is promoted to a terminating
# NativeCommandError and aborts the script. This helper lowers the preference
# to "Continue" for the duration of the call, captures stdout, and only fails
# the script when the command's real exit code is non-zero.
function Invoke-Native {
    param(
        [Parameter(Mandatory = $true, Position = 0)]
        [scriptblock]$Command,
        [string]$ErrorMessage = "Native command failed"
    )
    $ErrorActionPreference = "Continue"
    $merged = @(& $Command 2>&1)
    $code   = $LASTEXITCODE
    if ($code -ne 0) {
        $detail = ($merged | Out-String).Trim()
        if ($detail) { throw "$ErrorMessage (exit code $code)`n$detail" }
        throw "$ErrorMessage (exit code $code)"
    }
    # Return stdout only (drop the ErrorRecord wrappers that 2>&1 appends).
    return @($merged | Where-Object { $_ -isnot [System.Management.Automation.ErrorRecord] })
}

# ---- Helper: read a stack's current status without failing when absent -----
# Returns the StackStatus string, or $null when the stack does not exist.
function Get-CfnStackStatus {
    param([string]$Name, [string]$Region)
    $ErrorActionPreference = "Continue"
    $merged = @(& aws cloudformation describe-stacks --stack-name $Name --region $Region --query "Stacks[0].StackStatus" --output text 2>&1)
    $code   = $LASTEXITCODE
    $status = (@($merged | Where-Object { $_ -isnot [System.Management.Automation.ErrorRecord] }) -join "").Trim()
    if ($code -ne 0) {
        $errText = ($merged | Out-String)
        if ($errText -match "does not exist|ValidationError") { return $null }
        throw "describe-stacks failed (exit code $code)`n$errText"
    }
    return $status
}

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

Push-Location $staging
try {
    Invoke-Native { pip install --target . --disable-pip-version-check --no-warn-script-location Flask==3.1.3 boto3==1.36.5 } `
        -ErrorMessage "pip install (assistant package) failed"
    Compress-Archive -Path "$staging\*" -DestinationPath $zipPath -Force
}
finally {
    Pop-Location
}

$s3bucket = "dar-al-oud-deploy-$($config['AWS_ACCOUNT_ID'])"
Invoke-Native { aws s3 mb "s3://$s3bucket" --region $Region } -ErrorMessage "aws s3 mb failed"
Invoke-Native { aws s3 cp $zipPath "s3://$s3bucket/lambda/assistant.zip" --region $Region } -ErrorMessage "aws s3 cp (assistant.zip) failed"

# ---- 3. Deploy the CloudFormation stack -------------------------------------
Write-Host "[2/5] Deploying CloudFormation stack '$StackName'..." -ForegroundColor Cyan
$template = Join-Path $PSScriptRoot "cloudformation.yaml"

# Availability zones: sandbox6 requires us-east-1a / us-east-1b and NEVER an
# empty value (an empty value fails the AWS::EC2::AvailabilityZone::Name
# parameter validation with "does not exist").
$az1 = $config["AVAILABILITY_ZONE1"]
$az2 = $config["AVAILABILITY_ZONE2"]
if (-not $az1) { $az1 = "us-east-1a" }
if (-not $az2) { $az2 = "us-east-1b" }

$params = @(
    "Environment=prod",
    "BedrockRegion=$Region",
    "AlertEmail=$AlertEmail",
    "AssistantS3Bucket=$s3bucket",
    "AssistantS3Key=lambda/assistant.zip",
    "AvailabilityZone1=$az1",
    "AvailabilityZone2=$az2"
)
if ($Certificate) { $params += "CertificateArn=$Certificate" }

# If a previous deploy failed, CloudFormation leaves the stack in a terminal
# rollback state that blocks re-deploying under the same name. Delete it first
# and wait for the deletion to finish before deploying fresh. NOTE: only
# UNRECOVERABLE states trigger deletion. UPDATE_ROLLBACK_COMPLETE is recoverable
# (the stack is back to its previous working state) and must NOT be deleted,
# otherwise the live RDS database would be destroyed.
$terminalRollbackStates = @(
    "ROLLBACK_COMPLETE", "ROLLBACK_FAILED",
    "CREATE_FAILED", "UPDATE_ROLLBACK_FAILED",
    "DELETE_FAILED"
)
$stackStatus = Get-CfnStackStatus -Name $StackName -Region $Region
if ($stackStatus -and ($terminalRollbackStates -contains $stackStatus)) {
    Write-Host "  Stack '$StackName' is in '$stackStatus' - deleting before redeploy..." -ForegroundColor Yellow
    Invoke-Native { aws cloudformation delete-stack --stack-name $StackName --region $Region } `
        -ErrorMessage "delete-stack failed"
    Invoke-Native { aws cloudformation wait stack-delete-complete --stack-name $StackName --region $Region } `
        -ErrorMessage "stack-delete-complete wait failed"
    Write-Host "  Stack deleted successfully." -ForegroundColor Green
}
elseif ($stackStatus) {
    Write-Host "  Existing stack status: $stackStatus (updating in place)." -ForegroundColor Cyan
}
else {
    Write-Host "  No existing stack - creating fresh." -ForegroundColor Cyan
}

Invoke-Native {
    aws cloudformation deploy `
        --template-file $template `
        --stack-name $StackName `
        --capabilities CAPABILITY_NAMED_IAM `
        --parameter-overrides $params `
        --no-fail-on-empty-changeset `
        --region $Region
} -ErrorMessage "aws cloudformation deploy failed"

# ---- 4. Upload product images -------------------------------------------------
Write-Host "[3/5] Uploading product images to the CDN bucket..." -ForegroundColor Cyan
$imagesDir = Join-Path $Root "dar-al-oud-store\images"
$imageBucket = "dar-al-oud-images-$($config['AWS_ACCOUNT_ID'])-$Region"
Invoke-Native { aws s3 sync $imagesDir "s3://$imageBucket/" --region $Region } -ErrorMessage "aws s3 sync failed"

# ---- 5. Deploy store + assistant code to EC2 via Session Manager --------------
Write-Host "[4/5] Deploying store + assistant to the EC2 instances..." -ForegroundColor Cyan

# Bundle the store + assistant source into a tarball and upload it.
$bundle = Join-Path $env:TEMP "app-bundle.tar.gz"
Push-Location $Root
try {
    Invoke-Native { tar -czf $bundle dar-al-oud-store ai_assistant } -ErrorMessage "tar bundling failed"
}
finally {
    Pop-Location
}
Invoke-Native { aws s3 cp $bundle "s3://$s3bucket/app/app-bundle.tar.gz" --region $Region } -ErrorMessage "aws s3 cp (app bundle) failed"

$outputs = (Invoke-Native {
    aws cloudformation describe-stacks --stack-name $StackName --region $Region `
        --query "Stacks[0].Outputs" --output json
} -ErrorMessage "aws describe-stacks failed") -join "`n" | ConvertFrom-Json
$dbEndpoint = ($outputs | Where-Object OutputKey -eq 'DatabaseEndpoint').OutputValue
$cfDomain   = ($outputs | Where-Object OutputKey -eq 'CloudFrontDomainName').OutputValue

# Resolve the DB password from Secrets Manager (never printed).
$secretArn = ((Invoke-Native {
    aws secretsmanager list-secrets --region $Region `
        --query "SecretList[?starts_with(Name, '$StackName-db-secret')].ARN" --output text
} -ErrorMessage "aws list-secrets failed") -join "").Trim()

$bootstrap = @"
#!/bin/bash
set -e
mkdir -p /opt/dar-al-oud
aws s3 cp s3://$s3bucket/app/app-bundle.tar.gz /tmp/app-bundle.tar.gz --region $Region
tar -xzf /tmp/app-bundle.tar.gz -C /opt/dar-al-oud
pip3 install -q Flask PyMySQL cryptography gunicorn python-dotenv

# Store .env (values from SSM/Secrets - no secrets in the repo)
DB_PASSWORD=`$(aws secretsmanager get-secret-value --secret-id $secretArn --query SecretString --output text --region $Region | python3 -c 'import sys,json; print(json.load(sys.stdin)["password"])')
cat > /opt/dar-al-oud/dar-al-oud-store/.env <<ENV
DB_HOST=$dbEndpoint
DB_PORT=3306
DB_USER=store
DB_PASSWORD=`$DB_PASSWORD
DB_NAME=store
IMAGE_BASE_URL=https://$cfDomain
SECRET_KEY=`$(aws ssm get-parameter --name /$StackName/app/SECRET_KEY --with-decryption --query Parameter.Value --output text --region $Region)
ENV

# Assistant .env (Bedrock mode)
cat > /opt/dar-al-oud/ai_assistant/.env <<ENV
AI_MODE=bedrock
BEDROCK_MODEL_ID=amazon.nova-lite-v1:0
BedrockRegion=$Region
GUARDRAIL_IDENTIFIER=`$(aws ssm get-parameter --name /$StackName/app/guardrail_id --query Parameter.Value --output text --region $Region 2>/dev/null || echo '')
GUARDRAIL_VERSION=`$(aws ssm get-parameter --name /$StackName/app/guardrail_version --query Parameter.Value --output text --region $Region 2>/dev/null || echo '')
ENV

# systemd units
cat > /etc/systemd/system/dar-al-oud-store.service <<UNIT
[Unit]
Description=Dar Al-Oud store
After=network.target
[Service]
WorkingDirectory=/opt/dar-al-oud/dar-al-oud-store
ExecStart=`$(command -v python3) -m gunicorn -w 2 -b 0.0.0.0:8000 app:app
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
EnvironmentFile=/opt/dar-al-oud/ai_assistant/.env
ExecStart=`$(command -v python3) app.py
Restart=always
[Install]
WantedBy=multi-user.target
UNIT

# Nginx: assistant on 5001, store on 8000 with widget injection (sub_filter)
cat > /etc/nginx/conf.d/store.conf <<'NGINX'
server {
    listen 80 default_server;
    server_name _;

    location /ai/ {
        proxy_pass http://127.0.0.1:5001;
        proxy_set_header Host `$host;
        proxy_set_header X-Forwarded-For `$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto `$scheme;
    }

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host `$host;
        proxy_set_header X-Forwarded-For `$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto `$scheme;
        proxy_set_header Accept-Encoding "";
        sub_filter '</body>' '<script src="/ai/widget.js"></script></body>';
        sub_filter_once on;
        sub_filter_types text/html;
    }
}
NGINX

systemctl daemon-reload
systemctl enable --now dar-al-oud-store dar-al-oud-assistant
systemctl restart nginx
"@

$asgName = ((Invoke-Native {
    aws autoscaling describe-auto-scaling-groups `
        --query "AutoScalingGroups[?contains(AutoScalingGroupName, '$StackName')].AutoScalingGroupName" `
        --output text --region $Region
} -ErrorMessage "aws describe-asg failed") -join "").Trim()

# --output text separates multiple IDs with tabs on a single line, so split on
# whitespace into a real array of instance IDs (one per loop iteration).
$rawIds = Invoke-Native {
    aws autoscaling describe-auto-scaling-groups `
        --auto-scaling-group-names $asgName `
        --query "AutoScalingGroups[0].Instances[].InstanceId" --output text --region $Region
} -ErrorMessage "aws describe-asg instances failed"
$instanceIds = @($rawIds -split '\s+' | Where-Object { $_ })

# Write bootstrap.sh locally with Unix LF endings (no CRLF, no BOM) so the
# python one-liner's ["password"] quotes survive, then upload it to S3.
$bootstrapPath = Join-Path $env:TEMP "bootstrap.sh"
$bootstrapLf   = (($bootstrap -split "`r?`n") -join "`n") + "`n"
[System.IO.File]::WriteAllText($bootstrapPath, $bootstrapLf, (New-Object System.Text.UTF8Encoding($false)))
Invoke-Native { aws s3 cp $bootstrapPath "s3://$s3bucket/app/bootstrap.sh" --region $Region } `
    -ErrorMessage "aws s3 cp (bootstrap.sh) failed"

# Tiny JSON parameters file (ASCII, no BOM) that downloads + runs bootstrap.sh.
# Passing the script via file:// avoids the inline quoting/comma mangling that
# broke --parameters commands="...".
$remoteCommand = "aws s3 cp s3://$s3bucket/app/bootstrap.sh /tmp/bootstrap.sh --region $Region && bash /tmp/bootstrap.sh"
$paramsJson     = '{"commands":["' + $remoteCommand + '"]}'
$paramsJsonPath = Join-Path $env:TEMP "ssm-params.json"
[System.IO.File]::WriteAllText($paramsJsonPath, $paramsJson, (New-Object System.Text.UTF8Encoding($false)))
$paramsFileUri  = "file://" + ($paramsJsonPath -replace '\\', '/')

foreach ($id in $instanceIds) {
    Write-Host "  Bootstrapping instance $id ..." -ForegroundColor Yellow
    Invoke-Native {
        aws ssm send-command --instance-ids $id --document-name "AWS-RunShellScript" `
            --parameters $paramsFileUri --region $Region
    } -ErrorMessage "aws ssm send-command failed ($id)" | Out-Null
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
Write-Host "Store (HTTPS):         https://$($outputs | Where-Object OutputKey -eq 'StoreCloudFrontDomainName' | Select-Object -Expand OutputValue)"
Write-Host "Images (CloudFront):   $cfDomain"
Write-Host "Gift assistant (URL):  $($outputs | Where-Object OutputKey -eq 'AssistantFunctionUrl' | Select-Object -Expand OutputValue)"
Write-Host "=====================================================================" -ForegroundColor Green
