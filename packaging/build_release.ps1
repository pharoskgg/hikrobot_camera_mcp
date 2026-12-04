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
if ($LASTEXITCODE -ne 0) { throw "运行程序验证失败" }
$signature = Get-AuthenticodeSignature -LiteralPath $executable
if ($signature.Status -ne "Valid") {
    $signScript = Join-Path $repositoryRoot "SignExe\SignExe.bat"
    if (-not (Test-Path -LiteralPath $signScript)) { throw "缺少签名脚本，停止生成未签名发布包" }
    & $signScript --no-pause $executable
    if ($LASTEXITCODE -ne 0) { throw "运行程序签名失败" }
}
if ((Get-AuthenticodeSignature -LiteralPath $executable).Status -ne "Valid") {
    throw "运行程序签名无效，停止打包"
}
Copy-Item -LiteralPath $executable -Destination (Join-Path $runtimeRoot "camera-mcp.exe") -Force

New-Item -ItemType Directory -Path $releaseRoot -Force | Out-Null
$vsixPath = Join-Path $releaseRoot "hikrobot-genicam-mcp-$Version.vsix"
Push-Location (Join-Path $repositoryRoot "vscode-extension")
try {
    npm ci --omit=dev --ignore-scripts
    if ($LASTEXITCODE -ne 0) { throw "扩展依赖安装失败" }
    npx --yes @vscode/vsce package --out $vsixPath
    if ($LASTEXITCODE -ne 0) { throw "VSIX 打包失败" }
}
finally {
    Pop-Location
}

Add-Type -AssemblyName System.IO.Compression.FileSystem
$signatureProbe = Join-Path $buildRoot ("verify-" + [guid]::NewGuid() + ".exe")
$archive = [System.IO.Compression.ZipFile]::OpenRead($vsixPath)
try {
    $entry = $archive.GetEntry("extension/runtime/windows-x64/camera-mcp.exe")
    if ($null -eq $entry) { throw "成品缺少运行程序" }
    [System.IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $signatureProbe)
    if ((Get-AuthenticodeSignature -LiteralPath $signatureProbe).Status -ne "Valid") { throw "成品运行程序验签失败" }
    if ((Get-FileHash -LiteralPath $signatureProbe).Hash -ne (Get-FileHash -LiteralPath $executable).Hash) { throw "成品运行程序哈希不一致" }
} finally {
    $archive.Dispose()
    if (Test-Path -LiteralPath $signatureProbe) { Remove-Item -LiteralPath $signatureProbe }
}
Write-Host "已生成并验证运行程序签名：$vsixPath"
