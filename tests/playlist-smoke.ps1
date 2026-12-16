# Run against a built SVR directory with the camera installed. Requires ffmpeg and ffprobe on PATH.
param(
    [Parameter(Mandatory=$true)][string]$SvrDirectory,
    [string]$Launcher = '.\svr_launcher64.exe'
)
$ErrorActionPreference = 'Stop'
$svr = (Resolve-Path -LiteralPath $SvrDirectory).Path
$dir = Join-Path ([IO.Path]::GetTempPath()) ('svr-smoke-' + [Guid]::NewGuid())
[void][IO.Directory]::CreateDirectory($dir)
foreach ($item in @(@('dust',-832,-760,176),@('train',-1760,1568,-208))) {
    $rows = @('10|80|0.70|500')
    for ($i=0; $i -lt 100; $i++) {
        $x = $item[1]+$i
        $yaw = if ($i -lt 50) { 179 } else { -179 }
        $keys = if ($i -lt 50) { 520 } else { 263558 }
        $rows += "$x|$($item[2])|$($item[3])|0|$yaw|$keys|0|0|0|0"
    }
    [IO.File]::WriteAllLines((Join-Path $dir "$($item[0]).replay"), [string[]]$rows)
}
[IO.File]::WriteAllLines((Join-Path $dir 'list.txt'),[string[]]@('de_dust2|dust.replay','de_train|train.replay','de_dust2|dust.replay'))
$out = Join-Path $dir 'smoke.mp4'
Push-Location $svr
try {
    & $Launcher cstrike_steam.ini --playlist (Join-Path $dir 'list.txt') --output $out
    if ($LASTEXITCODE -ne 0) { throw "Render failed. Inspect $svr\data\svr_log.txt." }
    $count = & ffprobe -v error -count_frames -select_streams v:0 -show_entries stream=nb_read_frames -of default=nw=1:nk=1 $out
    if ($LASTEXITCODE -ne 0 -or [int]$count -ne 256) { throw "Expected 256 frames with the stock 120 fps profile, got $count." }
    $stream = (& ffprobe -v error -select_streams v:0 -show_entries stream=width,height,avg_frame_rate -of json $out | ConvertFrom-Json).streams[0]
    if ($stream.width -ne 1920 -or $stream.height -ne 1080 -or $stream.avg_frame_rate -ne '120/1') {
        throw 'Expected the 1080p120 playlist preset.'
    }
    # Three 71-tick clips end at cumulative frames 86, 171 and 256.
    # Verify black endpoints and compare the fully visible frames to both maps.
    $samples = Join-Path $dir 'colors.rgb'
    & ffmpeg -v error -i $out -vf 'crop=iw:ih/3:0:0,scale=1:1' -pix_fmt rgb24 -f rawvideo $samples
    if ($LASTEXITCODE -ne 0) { throw 'Could not decode the movie for the map-cut check.' }
    $rgb = [IO.File]::ReadAllBytes($samples)
    if ($rgb.Length -ne 256*3) { throw "Unexpected sample count in $samples" }
    foreach ($i in @(0, 85, 86, 170, 171, 255)) {
        if (($rgb[3*$i] + $rgb[3*$i+1] + $rgb[3*$i+2]) -gt 18) { throw "Missing black endpoint at frame $i." }
    }
    foreach ($i in ((21..64) + (107..149) + (192..234))) {
        $dust = 0; $train = 0
        for ($channel=0; $channel -lt 3; $channel++) {
            $v = [int]$rgb[3*$i+$channel]
            $dust += [Math]::Pow($v-$rgb[3*43+$channel], 2)
            $train += [Math]::Pow($v-$rgb[3*128+$channel], 2)
        }
        if (($i -ge 86 -and $i -lt 171) -ne ($train -lt $dust)) {
            throw "Wrong map at frame $i. Inspect $out"
        }
    }
    Write-Output "Verified 256 frames and both map cuts. Inspect the HUD in $out"

    # Reuse a single file with a sidecar, a line override, then the sidecar again.
    [IO.File]::WriteAllLines((Join-Path $dir 'dust.replay.ini'), [string[]]@(
        'range=full','speed=2','hud_theme=classic','fade_in_ms=0','fade_out_ms=0'))
    [IO.File]::WriteAllLines((Join-Path $dir 'edits.txt'), [string[]]@(
        'de_dust2|dust.replay',
        'de_dust2|dust.replay|start=30|end=69|speed=0.5|hold_in_ms=100|hold_out_ms=100|fov=75|hud_theme=ember|input_enabled=0',
        'de_dust2|dust.replay'))
    $edited = Join-Path $dir 'edits.mp4'
    & $Launcher cstrike_steam.ini --playlist (Join-Path $dir 'edits.txt') --output $edited --theme mono
    if ($LASTEXITCODE -ne 0) { throw 'Edited playlist failed.' }
    $count = & ffprobe -v error -count_frames -select_streams v:0 -show_entries stream=nb_read_frames -of default=nw=1:nk=1 $edited
    if ($LASTEXITCODE -ne 0 -or [int]$count -ne 240) { throw "Expected 60 + 120 + 60 frames, got $count." }
    Write-Output "Verified 240 frames across three cuts. Inspect the HUD in $edited"
} finally { Pop-Location }
