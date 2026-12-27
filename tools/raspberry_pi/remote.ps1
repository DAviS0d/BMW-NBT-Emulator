param(
    [Parameter(Mandatory=$true)][string]$PiHost,
    [ValidateSet('Probe','Deploy','Install','Build','Test','Flash','CanTest','NbtTest','InstallDesktop')][string]$Action = 'Probe',
    [string]$PiUser = 'davisod',
    [switch]$WithFirmware
)
$ErrorActionPreference = 'Stop'
if ($PiHost -notmatch '^[A-Za-z0-9][A-Za-z0-9.-]*$' -or
    $PiUser -notmatch '^[a-z_][a-z0-9_-]*$') { throw 'Invalid SSH target' }
if ($PiHost -in @('localhost','127.0.0.1','0.0.0.0') -or $PiHost.StartsWith('127.')) {
    throw 'Specify the actual Raspberry Pi address'
}
$target = "$PiUser@$PiHost"
$sshOptions = @('-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=10')
# The known_hosts identity must already have been verified. Password entry is
# handled by OpenSSH itself and never saved in project files.
& ssh @sshOptions $target 'hostname; uname -m; test "$(uname -s)" = Linux && test "$(uname -m)" = aarch64'
if ($LASTEXITCODE -ne 0) { throw 'SSH / Linux ARM64 verification failed' }
switch ($Action) {
    'Probe' {
        Get-Content -Raw -LiteralPath "$PSScriptRoot/diagnostics.py" |
            & ssh @sshOptions $target 'python3 -'
    }
    'Deploy' {
        $repoRoot = (Resolve-Path "$PSScriptRoot/../..").Path
        & ssh @sshOptions $target 'mkdir -p ~/BMW-NBT-Emulator/tools/raspberry_pi ~/BMW-NBT-Emulator/work/bridge-v2/host ~/BMW-NBT-Emulator/work/bridge-v2/tests ~/BMW-NBT-Emulator/work/graphics-port/native-controls ~/BMW-NBT-Emulator/firmware ~/BMW-NBT-Emulator/outputs/raspberry-pi ~/BMW-NBT-Emulator/docs'
        if ($LASTEXITCODE -ne 0) { throw 'Remote directory creation failed' }
        $files = @(Get-ChildItem -LiteralPath $PSScriptRoot -File |
            Where-Object { $_.Extension -in @('.py','.sh') } | ForEach-Object FullName)
        & scp @sshOptions @files "${target}:BMW-NBT-Emulator/tools/raspberry_pi/"
        if ($LASTEXITCODE -ne 0) { throw 'Script transfer failed' }
        $hostFiles = @(Get-ChildItem -LiteralPath "$repoRoot/work/bridge-v2/host" -File |
            Where-Object { $_.Extension -in @('.c','.h','.inc') } | ForEach-Object FullName)
        & scp @sshOptions @hostFiles "${target}:BMW-NBT-Emulator/work/bridge-v2/host/"
        if ($LASTEXITCODE -ne 0) { throw 'Renderer source transfer failed' }
        $controls = @(Get-ChildItem -Path "$repoRoot/work/graphics-port/native-controls/*.py" -File | ForEach-Object FullName)
        & scp @sshOptions @controls "${target}:BMW-NBT-Emulator/work/graphics-port/native-controls/"
        if ($LASTEXITCODE -ne 0) { throw 'Input source transfer failed' }
        & scp @sshOptions "$repoRoot/work/bridge-v2/tests/test_host_e2e.py" "$repoRoot/work/bridge-v2/tests/test_linux_dma.c" "${target}:BMW-NBT-Emulator/work/bridge-v2/tests/"
        if ($LASTEXITCODE -ne 0) { throw 'Renderer test transfer failed' }
        & scp @sshOptions -r "$repoRoot/firmware/arduino_can" "${target}:BMW-NBT-Emulator/firmware/"
        if ($LASTEXITCODE -ne 0) { throw 'Arduino source transfer failed' }
        & scp @sshOptions "$repoRoot/docs/RASPBERRY_PI.md" "${target}:BMW-NBT-Emulator/docs/"
        if ($LASTEXITCODE -ne 0) { throw 'Documentation transfer failed' }
        if ($WithFirmware) {
            $assets = "$repoRoot/outputs/raspberry-pi"
            $blobs = @('nbt-tcg.elf.gz','shader-cache.tar.gz','firmware-manifest.json') |
                ForEach-Object { Join-Path $assets $_ }
            foreach ($blob in $blobs) {
                if (!(Test-Path -LiteralPath $blob)) { throw 'Run prepare_firmware.py locally first' }
            }
            & scp @sshOptions @blobs "${target}:BMW-NBT-Emulator/outputs/raspberry-pi/"
            if ($LASTEXITCODE -ne 0) { throw 'Firmware asset transfer failed' }
            & ssh @sshOptions $target 'python3 ~/BMW-NBT-Emulator/tools/raspberry_pi/unpack_firmware.py'
        }
    }
    'Install' { & ssh @sshOptions -t $target 'sudo -v && sh ~/BMW-NBT-Emulator/tools/raspberry_pi/install-dependencies.sh' }
    'Build' { & ssh @sshOptions $target 'cd ~/BMW-NBT-Emulator && sh tools/raspberry_pi/build-renderer.sh && sh tools/raspberry_pi/build-arduino.sh' }
    'Test' {
        & ssh @sshOptions -t $target 'sudo -v && python3 ~/BMW-NBT-Emulator/tools/raspberry_pi/diagnostics.py && sh ~/BMW-NBT-Emulator/tools/raspberry_pi/test-software.sh'
    }
    'Flash' { & ssh @sshOptions $target 'python3 ~/BMW-NBT-Emulator/tools/raspberry_pi/flash_arduino.py --authorized' }
    'CanTest' { & ssh @sshOptions -t $target 'sudo -v && cd ~/BMW-NBT-Emulator && python3 tools/raspberry_pi/test_arduino.py && sudo -n python3 tools/raspberry_pi/socketcan_arduino.py' }
    'NbtTest' { & ssh @sshOptions $target 'python3 ~/BMW-NBT-Emulator/tools/raspberry_pi/test_nbt.py' }
    'InstallDesktop' { & ssh @sshOptions $target 'python3 ~/BMW-NBT-Emulator/tools/raspberry_pi/install_desktop.py' }
}
if ($LASTEXITCODE -ne 0) { throw "Remote action $Action failed" }
