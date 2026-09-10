param(
    [string]$Python = "python",
    [string]$Version = ""
)

$ErrorActionPreference = "Stop"
$repositoryRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$extensionManifestPath = Join-Path $repositoryRoot "vscode-extension\package.json"
$extensionManifest = Get-Content -LiteralPath $extensionManifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
if ([string]::IsNullOrWhiteSpace($Version)) {
    $Version = $extensionManifest.version
}
elseif ($Version -ne $extensionManifest.version) {
    throw "Build version $Version does not match extension version $($extensionManifest.version)"
}
$buildRoot = Join-Path $repositoryRoot "build\camera-mcp"
$distributionRoot = Join-Path $repositoryRoot "dist\camera-mcp"
$runtimeRoot = Join-Path $repositoryRoot "vscode-extension\runtime\windows-x64"
$releaseRoot = Join-Path $repositoryRoot "release"

foreach ($target in @($buildRoot, $distributionRoot, $runtimeRoot)) {
    if (-not $target.StartsWith($repositoryRoot, [System.StringComparison]::OrdinalIgnoreCase)) {
        throw "Refusing to clean a path outside the repository: $target"
    }
    if (Test-Path -LiteralPath $target) {
        Remove-Item -LiteralPath $target -Recurse -Force
    }
    New-Item -ItemType Directory -Path $target -Force | Out-Null
}

& $Python -m PyInstaller `
    --noconfirm `
    --clean `
    --onefile `
    --console `
    --name camera-mcp `
    --paths (Join-Path $repositoryRoot "src") `
    --paths (Join-Path $repositoryRoot "src\camera_mcp\vendor\MvImport") `
    --copy-metadata mcp `
    --hidden-import CameraParams_const `
    --hidden-import CameraParams_header `
    --hidden-import PixelType_header `
    --hidden-import MvErrorDefine_const `
    --hidden-import MvISPErrorDefine_const `
    --distpath $distributionRoot `
    --workpath $buildRoot `
    --specpath $buildRoot `
    (Join-Path $repositoryRoot "packaging\camera_mcp_entry.py")

$executable = Join-Path $distributionRoot "camera-mcp.exe"
if (-not (Test-Path -LiteralPath $executable)) {
    throw "camera-mcp.exe was not generated"
}
& node (Join-Path $repositoryRoot "packaging\smoke_test_runtime.js") $executable
Copy-Item -LiteralPath $executable -Destination (Join-Path $runtimeRoot "camera-mcp.exe") -Force

New-Item -ItemType Directory -Path $releaseRoot -Force | Out-Null
$vsixPath = Join-Path $releaseRoot "hikrobot-genicam-mcp-$Version.vsix"
Push-Location (Join-Path $repositoryRoot "vscode-extension")
try {
    npx --yes @vscode/vsce package --no-dependencies --out $vsixPath
}
finally {
    Pop-Location
}

Write-Host "Generated: $vsixPath"
