# ============================================================================
#  1_test_ramadan_load_10x.ps1  -  Ramadan peak 10x load simulation
# ============================================================================
#  Simulates a 10x Ramadan traffic spike against the deployed store using a
#  small, dependency-free Python load generator. This shows request volume
#  climbing and triggers the Auto Scaling Group (Min=2, Desired=2, Max=6).
#
#  Run AFTER deploy_all.ps1. Reads STORE_URL from config.env.
# ============================================================================

[CmdletBinding()]
param(
    [int]$Concurrency = 20,
    [int]$DurationSeconds = 60
)

$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot

# Load config.env
$config = @{}
Get-Content (Join-Path $Root "config.env") | ForEach-Object {
    if ($_ -match '^\s*([^#=]+)=(.*)$') { $config[$Matches[1].Trim()] = $Matches[2].Trim() }
}
$storeUrl = $config["STORE_URL"]
if (-not $storeUrl) { Write-Error "STORE_URL is not set in config.env." }

Write-Host "Starting Ramadan 10x load test against $storeUrl" -ForegroundColor Cyan
Write-Host "Concurrency: $Concurrency - Duration: $DurationSeconds s" -ForegroundColor Cyan

# Inline Python load generator (uses only the standard library).
$py = @"
import concurrent.futures, time, urllib.request, sys, threading

URL = "$storeUrl"
CONCURRENCY = $Concurrency
DURATION = $DurationSeconds

hits = [0]
lock = threading.Lock()
stop = time.time() + DURATION

def hit(_):
    while time.time() < stop:
        try:
            with urllib.request.urlopen(URL + "/health", timeout=5) as r:
                if r.status == 200:
                    with lock:
                        hits[0] += 1
        except Exception:
            pass

with concurrent.futures.ThreadPoolExecutor(max_workers=CONCURRENCY) as ex:
    list(ex.map(hit, range(CONCURRENCY)))

print(f"Done. ~{hits[0]} successful 200 OK responses in {DURATION}s")
print(f"Roughly {hits[0] // max(DURATION,1)} requests/sec")
"@

$py | python -

Write-Host ""
Write-Host "Check the Auto Scaling Group in the AWS console:" -ForegroundColor Green
Write-Host "  EC2 > Auto Scaling Groups > $($config['STACK_NAME'])" -ForegroundColor Green
Write-Host "You should see Desired capacity rise from 2 toward 6." -ForegroundColor Green
