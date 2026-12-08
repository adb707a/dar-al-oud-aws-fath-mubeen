# ============================================================================
#  teardown.ps1  -  Dar Al-Oud: cleanly destroy all AWS resources
# ============================================================================
#  Deletes the entire CloudFormation stack and any leftover S3 buckets with a
#  single command. Run this after the demo or when the hackathon ends to
#  protect the budget. It is idempotent and safe to run multiple times.
#
#  >>> DO NOT RUN THIS NOW. It is prepared for the end of the event.
#
#  Usage (from the project root):
#     ./infra/teardown.ps1
# ============================================================================

[CmdletBinding()]
param(
    [string]$StackName = "dar-al-oud-aws-fath-mubeen",
    [string]$Region    = "us-east-1"
)

$ErrorActionPreference = "Stop"

Write-Host "WARNING: this permanently deletes all Dar Al-Oud AWS resources." -ForegroundColor Yellow
$confirm = Read-Host "Type the stack name '$StackName' to confirm deletion"
if ($confirm -ne $StackName) {
    Write-Host "Aborted." -ForegroundColor Red
    exit 1
}

Write-Host "[1/2] Deleting CloudFormation stack '$StackName'..." -ForegroundColor Cyan
aws cloudformation delete-stack --stack-name $StackName --region $Region

Write-Host "Waiting for the stack to be deleted (this can take several minutes)..." -ForegroundColor Cyan
aws cloudformation wait stack-delete-complete --stack-name $StackName --region $Region

Write-Host "[2/2] Removing leftover S3 buckets..." -ForegroundColor Cyan
$account = aws sts get-caller-identity --query Account --output text --region $Region
$buckets = @(
    "dar-al-oud-images-$account-$Region",
    "dar-al-oud-deploy-$account"
)
foreach ($b in $buckets) {
    Write-Host "  Emptying and deleting s3://$b ..." -ForegroundColor Yellow
    aws s3 rm "s3://$b" --recursive --region $Region 2>$null
    aws s3 rb "s3://$b" --force --region $Region 2>$null
}

Write-Host "Teardown complete. Budget protected. OK" -ForegroundColor Green
