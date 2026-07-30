$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$ManifestPath = Join-Path $RepoRoot "deploy\model-release.env"
if (-not (Test-Path $ManifestPath)) {
    throw "Model release manifest is missing: $ManifestPath"
}

$Manifest = @{}
Get-Content $ManifestPath | ForEach-Object {
    $Line = $_.Trim()
    if ($Line -and -not $Line.StartsWith("#")) {
        $Parts = $Line.Split("=", 2)
        if ($Parts.Count -eq 2) {
            $Manifest[$Parts[0]] = $Parts[1]
        }
    }
}

$RunId = $Manifest["MODEL_RUN_ID"]
$ArchiveName = $Manifest["MODEL_ARCHIVE_NAME"]
$ReleaseUrl = $Manifest["MODEL_RELEASE_URL"]
$ExpectedSha256 = $Manifest["MODEL_RELEASE_SHA256"]
$ModelDir = Join-Path $RepoRoot "backend\models\segformer\finetuned\$RunId"
$ModelFile = Join-Path $ModelDir "best_model\model.safetensors"

if (Test-Path $ModelFile) {
    Write-Host "Model weights already exist. Skipping download."
    exit 0
}

$TempDir = Join-Path ([System.IO.Path]::GetTempPath()) ("landscope-model-" + [guid]::NewGuid())
$ArchivePath = Join-Path $TempDir $ArchiveName
$ExtractDir = Join-Path $TempDir "extracted"
New-Item -ItemType Directory -Path $TempDir, $ExtractDir -Force | Out-Null

try {
    Write-Host "Model weights are missing. Downloading from GitHub Release..."
    Write-Host $ReleaseUrl
    try {
        Invoke-WebRequest -UseBasicParsing -Uri $ReleaseUrl -OutFile $ArchivePath
    }
    catch {
        throw "Model download failed. Confirm that the latest public GitHub Release contains $ArchiveName, or extract it manually to $ModelDir. Original error: $($_.Exception.Message)"
    }

    $ActualSha256 = (Get-FileHash -Algorithm SHA256 $ArchivePath).Hash.ToLowerInvariant()
    if ($ActualSha256 -ne $ExpectedSha256.ToLowerInvariant()) {
        throw "Model SHA256 verification failed. Expected: $ExpectedSha256; actual: $ActualSha256"
    }

    Expand-Archive -Path $ArchivePath -DestinationPath $ExtractDir -Force
    $ExtractedRun = Join-Path $ExtractDir $RunId
    $ExtractedModel = Join-Path $ExtractedRun "best_model\model.safetensors"
    if (-not (Test-Path $ExtractedModel)) {
        throw "Invalid model archive: best_model\model.safetensors was not found."
    }

    New-Item -ItemType Directory -Path $ModelDir -Force | Out-Null
    Copy-Item -Path (Join-Path $ExtractedRun "*") -Destination $ModelDir -Recurse -Force
    Write-Host "Model download, verification, and extraction completed."
}
finally {
    Remove-Item -Path $TempDir -Recurse -Force -ErrorAction SilentlyContinue
}
