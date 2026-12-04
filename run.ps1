$ErrorActionPreference = "Stop"
$Image = "yubi-market-maker:local"
$Sample = Join-Path $PSScriptRoot "examples/sample_events.jsonl"

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw "Docker CLI was not found. Install Docker Desktop and ensure the Docker daemon is running."
}
if (-not (Test-Path $Sample)) {
    throw "Sample event file not found: $Sample"
}

Push-Location $PSScriptRoot
try {
    Write-Host "[1/2] Building locked runtime image..."
    docker build -t $Image .
    if ($LASTEXITCODE -ne 0) {
        throw "Docker image build failed with exit code $LASTEXITCODE."
    }

    Write-Host "[2/2] Running the agent on sample JSONL market events..."
    Get-Content $Sample | docker run --rm -i $Image
    if ($LASTEXITCODE -ne 0) {
        throw "Agent container failed with exit code $LASTEXITCODE."
    }
}
finally {
    Pop-Location
}
