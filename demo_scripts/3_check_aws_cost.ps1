# ============================================================================
#  3_check_aws_cost.ps1  -  live AWS cost check (stay under $40)
# ============================================================================
#  Shows current AWS spend in real time so the team can confirm it stays
#  safely under the hackathon's $40 limit. Uses AWS Cost Explorer (the CLI
#  caches data, so numbers may lag by a few hours).
#
#  Reads nothing sensitive; runs any time AWS credentials are active.
# ============================================================================

[CmdletBinding()]
param(
    [string]$Start = (Get-Date).ToString("yyyy-MM-01")
)

$ErrorActionPreference = "Stop"

Write-Host "Current AWS spend (month-to-date since $Start)" -ForegroundColor Cyan

$result = aws ce get-cost-and-usage `
    --time-period Start=$Start,End=$(Get-Date -Format "yyyy-MM-dd") `
    --granularity MONTHLY `
    --metrics UnblendedCost `
    --query "ResultsByTime[0].Total.UnblendedCost.Amount" `
    --output text 2>$null

if (-not $result) {
    Write-Host "Could not query Cost Explorer (may not be enabled, or credentials missing)." -ForegroundColor Yellow
    Write-Host "Alternative: open https://console.aws.amazon.com/costmanagement/home" -ForegroundColor Yellow
    exit 0
}

$spend = [double]$result
Write-Host ("Total this month:  ${0:N2} USD" -f $spend) -ForegroundColor White

if ($spend -lt 10)     { Write-Host "Status: SAFE - well under the $40 limit. OK" -ForegroundColor Green }
elseif ($spend -lt 20) { Write-Host "Status: WATCH - approaching the $20 budget alert." -ForegroundColor Yellow }
elseif ($spend -lt 30) { Write-Host "Status: CAUTION - past $20, below $30." -ForegroundColor Yellow }
elseif ($spend -lt 40) { Write-Host "Status: HIGH - past $30. Consider running teardown.ps1 after the demo." -ForegroundColor Red }
else                   { Write-Host "Status: OVER $40 - run infra/teardown.ps1 immediately!" -ForegroundColor Red }
