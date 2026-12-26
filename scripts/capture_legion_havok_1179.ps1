# LEGION build 1179 research capture. Run from any directory with RIFT open.
# Pins the live executable, prebuilt read-only reader, static disassembly and
# ownership collector sources. Each run specializes a private Taxi-owned copy
# under artifacts. No game input, sibling writes or navigation entry points.
$ErrorActionPreference = 'Stop'
function Assert-Pin($path, $pin) {
    if ((Get-FileHash -LiteralPath $path).Hash -ne $pin) { throw "SHA mismatch for $path" }
}
if ($env:COMPUTERNAME -ne 'LEGION') { throw 'Expected LEGION' }
$games = @(Get-Process rift_x64)
if ($games.Count -ne 1) { throw 'Expected one game process' }
$game = $games[0]
$epoch = $game.StartTime.ToUniversalTime().Ticks
$build = 'df954b798331e18359be62a31cc74b49fc3f50b87385ebb080a5448256322c01'
Assert-Pin $game.Path $build
$reader = 'C:/work/riftreader2/src/RiftReader2.Live/bin/Release/net10.0-windows/win-x64/RiftReader2.Live.exe'
Assert-Pin $reader 'c224fdfc40687c36bd15531573f22bfb87c76f5552508b09131e67612b48933b'
$artifacts = Join-Path (Split-Path $PSScriptRoot -Parent) 'artifacts'
$work = Join-Path $artifacts ('havok-transform-1179-' + [DateTime]::UtcNow.ToString('yyyyMMddTHHmmssfffffffZ'))
New-Item -ItemType Directory $work | Out-Null
Copy-Item (Join-Path $artifacts 'havok-static-1179-20261206T0744221795453Z/evidence.json') $work
$pins = @{
    'inspect_live_player_collision.py' = '25a58de500bc4c8081d16281905f4e8280e388c8d7e725941edfdb0251e13c78'
    'inspect_live_havok_filter.py' = '4264b661ffc3e6fcdee52754cb63801170334204eb243cfb768646e372efd51a'
    'p0_proxy_manifold_evidence.py' = '81550c6ec8733f76f9767549823296c679b3da1e3e5ff903c7ceab99dba58c1c'
    'p0_player_phantom_pose.py' = 'cbdd349bd830d26c9f3821f86b2d3be5c15454074592cd7db7a377991457a047'
}
foreach ($name in $pins.Keys) {
    Copy-Item (Join-Path 'C:/work/RiftWorld/tools' $name) $work
    Assert-Pin (Join-Path $work $name) $pins[$name]
}
# Preserve the pinned collector's ownership join, inline-link, transform and
# final epoch checks. Change only the static evidence used by its preflight.
$entry = Join-Path $work 'inspect_live_player_collision.py'
$body = [IO.File]::ReadAllText($entry)
$needle = 'native_pose_sources = verify_static_evidence(repo) if args.include_phantom_pose else None'
if (-not $body.Contains($needle)) { throw 'Unrecognized collector' }
$admission = @"
raw = Path(__file__).with_name("evidence.json").read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if digest != "b59cdb30f2638e3e901e8baca777d544be558a8bc919675c39e5487b485a6a21":
            raise InspectionError("Disassembly SHA mismatch")
        evidence = json.loads(raw)
        if args.executable_sha256 != evidence["sha256"] or not args.include_phantom_pose:
            raise InspectionError("Expected build 1179 transform acquisition")
        native_pose_sources = [{"path": "../evidence.json", "sha256": digest,
                                "imageSha256": evidence["sha256"],
                                "functions": {k: v["sha256"] for k, v in evidence["functions"].items()}}]
"@
[IO.File]::WriteAllText($entry, $body.Replace($needle, $admission))
python -E -s -B $entry --expected-host LEGION --reader $reader --pid $game.Id --start-ticks $epoch --executable-sha256 $build --include-phantom-pose --owner-scoped-membership --include-position --out-dir (Join-Path $work 'capture')
if ($LASTEXITCODE -ne 0) { throw "Acquisition failed; receipts in $work" }
