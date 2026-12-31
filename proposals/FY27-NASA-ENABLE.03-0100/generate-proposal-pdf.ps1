param(
    [string]$ProposalDir = $PSScriptRoot
)

$ErrorActionPreference = "Stop"

$edge = @(
    "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    "C:\Program Files\Microsoft\Edge\Application\msedge.exe"
) | Where-Object { Test-Path $_ } | Select-Object -First 1

if (-not $edge) {
    throw "Microsoft Edge (msedge.exe) not found."
}

$htmlPath = Join-Path $ProposalDir "technical-proposal.html"
$pdfPath  = Join-Path $ProposalDir "ENABLE.03-0100-Technical-Proposal.pdf"

if (-not (Test-Path $htmlPath)) {
    throw "Missing HTML source: $htmlPath"
}

$htmlUri = "file:///" + ($htmlPath -replace "\\", "/")

& $edge `
    --headless=new `
    --disable-gpu `
    --no-pdf-header-footer `
    --print-to-pdf="$pdfPath" `
    "$htmlUri"

Start-Sleep -Seconds 2

if (-not (Test-Path $pdfPath)) {
    throw "PDF generation failed: $pdfPath not created."
}

$item = Get-Item $pdfPath
Write-Host ("Generated: {0} ({1:N0} bytes)" -f $item.FullName, $item.Length)
