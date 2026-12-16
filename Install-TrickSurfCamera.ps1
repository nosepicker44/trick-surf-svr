# Install the offline SDK camera in the selected Windows CS:S installation.
param([Parameter(Mandatory=$true)][string]$GameDirectory)
$ErrorActionPreference = 'Stop'
$game = (Resolve-Path -LiteralPath $GameDirectory).Path
if (!(Test-Path -LiteralPath (Join-Path $game 'cstrike_win64.exe'))) { throw 'Select the folder containing cstrike_win64.exe.' }
$bin = Join-Path $game 'bin/x64'
$camera = 'svr_tricksurf_camera64.dll'
$source = Join-Path $PSScriptRoot $camera
if (!(Test-Path -LiteralPath $source)) { $source = Join-Path $PSScriptRoot "bin/$camera" }
if (!(Test-Path -LiteralPath $source)) { throw 'Build the x64 camera DLL or extract the release first.' }

$manifest = Join-Path $bin 'sdkenginetools.txt'
$existing = Test-Path -LiteralPath $manifest
$text = if ($existing) { [IO.File]::ReadAllText($manifest) } else { '"enginetools"' + "`r`n{`r`n}`r`n" }
$entry = '    "library" "svr_tricksurf_camera64.dll"'
$registered = $text -match '(?im)^\s*"library"\s+"svr_tricksurf_camera64\.dll"\s*$'
if (!$registered) {
    $end = $text.LastIndexOf('}')
    if ($end -lt 0 -or $text -notmatch '(?i)"?enginetools"?\s*\{') { throw "Unrecognized manifest in $manifest" }
    $updated = $text.Insert($end, $entry + "`r`n")
}
Copy-Item -LiteralPath $source -Destination (Join-Path $bin $camera) -Force
if (!$registered) {
    $temp = Join-Path $bin ([IO.Path]::GetRandomFileName())
    try {
        [IO.File]::WriteAllText($temp, $updated, [Text.UTF8Encoding]::new($false))
        if ($existing) { [IO.File]::Replace($temp, $manifest, "$manifest.svr-$([Guid]::NewGuid()).bak") }
        else { [IO.File]::Move($temp, $manifest) }
    } finally { if (Test-Path -LiteralPath $temp) { Remove-Item -LiteralPath $temp } }
}
Write-Output "Installed the TrickSurf camera in $bin"
