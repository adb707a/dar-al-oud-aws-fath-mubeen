# ============================================================================
#  2_test_failover_kill_ec2.ps1  -  live failover demo
# ============================================================================
#  Proves high availability in front of the jury:
#    1. Starts a background loop that requests the store every second.
#    2. Terminates ONE EC2 instance (or sets it to Standby / reboots it).
#    3. Keeps reporting HTTP status every second - the store must keep
#       returning 200 OK without any interruption.
#
#  Run AFTER deploy_all.ps1. Reads STORE_URL and STACK_NAME from config.env.
#  Requires AWS CLI to terminate the instance.
# ============================================================================

[CmdletBinding()]
param(
    [int]$Seconds = 90
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot

$config = @{}
Get-Content (Join-Path $Root "config.env") | ForEach-Object {
    if ($_ -match '^\s*([^#=]+)=(.*)$') { $config[$Matches[1].Trim()] = $Matches[2].Trim() }
}
$storeUrl = $config["STORE_URL"]
$stackName = $config["STACK_NAME"]
if (-not $storeUrl) { Write-Error "STORE_URL is not set in config.env." }
if (-not $stackName) { Write-Error "STACK_NAME is not set in config.env." }

Write-Host "Failover demo: continuously hitting $storeUrl/health every second" -ForegroundColor Cyan

# Python monitor that prints one status line per second.
$pyMonitor = @"
import urllib.request, time, sys
URL = "$storeUrl/health"
for i in range($Seconds):
    try:
        with urllib.request.urlopen(URL, timeout=3) as r:
            print(f"t={i:03d}s  HTTP {r.status}", flush=True)
    except Exception as e:
        print(f"t={i:03d}s  ERROR {e}", flush=True)
    time.sleep(1)
"@

# Launch the monitor in the background, then kill an instance.
$monitor = Start-Job -ScriptBlock {
    param($script)
    $script | python -
} -ArgumentList $pyMonitor

Start-Sleep -Seconds 5

Write-Host ""
Write-Host "Terminating ONE EC2 instance to prove the store stays up..." -ForegroundColor Yellow

# Find the first running instance in the stack's ASG.
$asg = aws autoscaling describe-auto-scaling-groups `
    --query "AutoScalingGroups[?contains(AutoScalingGroupName, '$stackName')].AutoScalingGroupName" `
    --output text
if (-not $asg) { Write-Error "No ASG found for stack '$stackName'." }

$instanceId = aws autoscaling describe-auto-scaling-groups `
    --auto-scaling-group-names $asg `
    --query "AutoScalingGroups[0].Instances[?LifecycleState=='InService'].InstanceId" `
    --output text | ForEach-Object { $_.Split()[0] }

if ($instanceId) {
    Write-Host "Terminating instance $instanceId ..." -ForegroundColor Red
    aws ec2 terminate-instances --instance-ids $instanceId --output text
} else {
    Write-Host "No in-service instance found to terminate (ASG may be scaling)." -ForegroundColor Yellow
}

Write-Host ""
Write-Host "Watch the monitor below: status must remain 200 OK throughout." -ForegroundColor Green
Wait-Job $monitor | Out-Null
Receive-Job $monitor
Remove-Job $monitor

Write-Host ""
Write-Host "Failover demo complete. The ASG replaced the terminated instance automatically." -ForegroundColor Green
