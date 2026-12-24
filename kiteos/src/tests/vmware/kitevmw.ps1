#!/usr/bin/env pwsh
<#
.SYNOPSIS
kitevmw: the VMware test bed for KiteOS (Windows host, PowerShell 7).

.DESCRIPTION
Builds the TEST-ONLY "vmtest" ISO in Docker, makes a separate VMware
Workstation VM from it and drives the live desktop over SSH (root, public key
only). See docs/TESTING-VMWARE.md.

  kitevmw.ps1 build [-Fresh] [-Keep] build out/kiteos-<ver>-vmtest-amd64.iso in Docker (caches on the
                                     volume kite-vmtest-build; -Fresh drops them; -Keep leaves the
                                     container for a look)
  kitevmw.ps1 watch                  follow the build's log (/build/vmtest-build.log in kite-vmtest-build)
  kitevmw.ps1 deploy [PATH...]       copy changed files into the running VM (no ISO build)
  kitevmw.ps1 deploy-deb [PKG...]    build kite-* .debs and install them in the running VM
  kitevmw.ps1 restart-shell          restart kite-shell in the VM (after a deploy)
  kitevmw.ps1 create [-Iso X.iso]    make or update the test VM (newest vmtest ISO by default; VM must be off)
  kitevmw.ps1 start                  start the VM (VMware window) and wait for its IP and the desktop
  kitevmw.ps1 stop [-Hard]           power the VM off
  kitevmw.ps1 status                 running VMs and the test VM's IP
  kitevmw.ps1 ip                     the guest's IP address (waits up to -Timeout seconds)
  kitevmw.ps1 wait                   wait until the desktop session is up
  kitevmw.ps1 shot [HOST.png]        screenshot of the guest, copied to the host
  kitevmw.ps1 click X Y [BUTTON]     click at X,Y (layout pixels; left, right or middle)
  kitevmw.ps1 move X Y | scroll DY [DX]
  kitevmw.ps1 type 'TEXT'            type text
  kitevmw.ps1 key COMBO...           e.g. Return, Escape, super, super+space, ctrl+alt+t
  kitevmw.ps1 run 'CMD'              run CMD as the desktop user, in its session
  kitevmw.ps1 ssh ['ROOT CMD']       SSH in as root (interactive without a command)
  kitevmw.ps1 put LOCAL REMOTE       copy a file to the guest
  kitevmw.ps1 get REMOTE LOCAL       copy a file from the guest
  kitevmw.ps1 forget                 forget the guest's SSH host key (new on every boot)

The test VM lives in %USERPROFILE%\.vm_workspace\KiteOS-test; nothing else is
touched. Set KITEVMW_IP to skip asking VMware for the address.
#>
param(
    [Parameter(Position = 0)][string]$Command = 'help',
    [Parameter(Position = 1, ValueFromRemainingArguments)][string[]]$Rest = @(),
    [string]$Iso,
    [int]$Timeout = 300,
    [switch]$Hard,
    [switch]$Keep,
    [switch]$Fresh
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 3

$Repo = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$VmDir = Join-Path $env:USERPROFILE '.vm_workspace\KiteOS-test'
$Vmx = Join-Path $VmDir 'KiteOS-test.vmx'
$KnownHosts = Join-Path $VmDir 'known_hosts'
$Key = Join-Path $env:USERPROFILE '.ssh\id_ed25519'
$PubKey = "$Key.pub"
$VmwareDir = 'C:\Program Files\VMware\VMware Workstation'
$Vmrun = Join-Path $VmwareDir 'vmrun.exe'
$VDisk = Join-Path $VmwareDir 'vmware-vdiskmanager.exe'
$BuildName = 'kite-vmtest-build'
$BuildVolume = 'kite-vmtest-build'
$BuilderImage = 'kite-vmtest-builder'

function Fail([string]$msg) { Write-Error "kitevmw: $msg" -ErrorAction Continue; exit 1 }
function Say([string]$msg) { Write-Host "==> $msg" }

function Invoke-Vmrun {
    $out = & $Vmrun -T ws @args 2>&1
    $script:VmrunExit = $LASTEXITCODE
    ($out | Out-String).Trim()
}

function Test-VmRunning {
    $list = Invoke-Vmrun list
    return [bool]($list -split "`r?`n" | Where-Object { $_.Trim() -ieq $Vmx })
}

# ---------------------------------------------------------------- build
# The worktree as it is now (HEAD, uncommitted and untracked files, not
# ignored ones) as a tar from git archive: Linux modes, symlinks and LF
# endings, which a copy of the NTFS folder would not have.
function New-SourceTar([string]$tar) {
    $index = Join-Path ([IO.Path]::GetTempPath()) "kitevmw-index-$PID"
    $env:GIT_INDEX_FILE = $index
    try {
        git -C $Repo read-tree HEAD; if ($LASTEXITCODE) { Fail 'git read-tree failed' }
        git -C $Repo add -A 2>$null; if ($LASTEXITCODE) { Fail 'git add (temporary index) failed' }
        # New scripts have no x bit on NTFS: give it to the ones with #!.
        foreach ($f in (git -C $Repo diff --cached --name-only --diff-filter=A HEAD)) {
            $p = Join-Path $Repo $f
            if ((Test-Path -LiteralPath $p -PathType Leaf) -and ((Get-Content -LiteralPath $p -TotalCount 1 -ErrorAction SilentlyContinue) -match '^#!')) {
                git -C $Repo update-index --chmod=+x -- $f
            }
        }
        $tree = (git -C $Repo write-tree).Trim()
    } finally {
        Remove-Item Env:GIT_INDEX_FILE -ErrorAction SilentlyContinue
        Remove-Item -Force $index -ErrorAction SilentlyContinue
    }
    git -C $Repo archive --format=tar -o $tar $tree; if ($LASTEXITCODE) { Fail 'git archive failed' }
}

# The tools image: debian:trixie plus what build.sh's scripts install. Docker
# rebuilds it only when builder.Dockerfile changed (its layer cache).
function Update-BuilderImage {
    $base = if ($env:KITE_BASE_IMAGE) { $env:KITE_BASE_IMAGE } else { 'debian:trixie' }
    Say "tools image $BuilderImage (from $base)"
    & docker build -q -t $BuilderImage --build-arg "BASE=$base" -f (Join-Path $PSScriptRoot 'builder.Dockerfile') $PSScriptRoot | Out-Null
    if ($LASTEXITCODE) { Fail 'docker build of the tools image failed' }
}

# Start the build container (tools image, the build volume at /build).
function Start-BuildContainer([string]$name) {
    & docker rm -f $name 2>$null | Out-Null
    $envArgs = @()
    foreach ($v in 'KITE_VERSION', 'KITE_MIRROR', 'KITE_SECURITY_MIRROR', 'KITE_BRAVE_MIRROR', 'KITE_ONLYOFFICE_MIRROR', 'KITE_VSCODE_MIRROR', 'KITE_TRUST_NEW_KEYS') {
        if ([Environment]::GetEnvironmentVariable($v)) { $envArgs += @('-e', "$v=$([Environment]::GetEnvironmentVariable($v))") }
    }
    if ($env:KITEVMW_DNS) { $envArgs += @('--dns', $env:KITEVMW_DNS) }
    & docker run -d --name $name --privileged -v "${BuildVolume}:/build" @envArgs $BuilderImage sleep infinity | Out-Null
    if ($LASTEXITCODE) { Fail 'docker run failed' }
}

# The local build: Docker, with the vmtest-only speed-ups. Sources on the
# volume kite-vmtest-build (ext4 in Docker's VM, never the NTFS worktree),
# which also keeps live-build's cache and the slow .debs between builds.
function Invoke-Build {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { Fail 'Docker is needed for the build' }
    if (-not (Test-Path $PubKey)) { Fail "no public key at $PubKey" }
    $out = Join-Path $Repo 'out'
    New-Item -ItemType Directory -Force $out | Out-Null
    $tar = Join-Path $out 'vmtest-src.tar'
    Say 'snapshot of the worktree'
    New-SourceTar $tar
    Update-BuilderImage
    if ($Fresh) { Say "-Fresh: dropping the caches (volume $BuildVolume)"; & docker volume rm $BuildVolume 2>$null | Out-Null }
    Start-BuildContainer $BuildName
    $started = Get-Date
    try {
        & docker cp $tar "${BuildName}:/tmp/src.tar"; if ($LASTEXITCODE) { Fail 'docker cp failed' }
        & docker cp $PubKey "${BuildName}:/tmp/vmtest.pub"; if ($LASTEXITCODE) { Fail 'docker cp failed' }
        & docker cp (Join-Path $PSScriptRoot 'vmtest-build.sh') "${BuildName}:/tmp/vmtest-build.sh"; if ($LASTEXITCODE) { Fail 'docker cp failed' }
        Say "building; the log is /build/vmtest-build.log in $BuildName (follow it: $PSCommandPath watch)"
        & docker exec $BuildName bash /tmp/vmtest-build.sh /tmp/src.tar /tmp/vmtest.pub
        $rc = $LASTEXITCODE
        & docker cp "${BuildName}:/build/vmtest-build.log" (Join-Path $out 'vmtest-build.log') | Out-Null
        if ($rc) { Fail "build failed (exit $rc): see $(Join-Path $out 'vmtest-build.log')" }
        $iso = (& docker exec $BuildName sh -c 'ls /build/out/*.iso | head -n1').Trim()
        foreach ($f in $iso, "$iso.sha256") { & docker cp "${BuildName}:$f" $out; if ($LASTEXITCODE) { Fail "copying $f failed" } }
        & docker exec $BuildName sh -c 'rm -f /build/out/*' | Out-Null
        Say ("done in {0:N1} min: {1}" -f ((Get-Date) - $started).TotalMinutes, (Join-Path $out (Split-Path -Leaf $iso)))
    } finally {
        Remove-Item -Force $tar -ErrorAction SilentlyContinue
        # The container is only for the build: stopped and removed; the volume
        # (caches) and the image stay. -Keep leaves the container for a look.
        if ($Keep) { Say "kept for a look: container $BuildName; remove with: docker rm -f $BuildName" }
        else { & docker rm -f $BuildName 2>$null | Out-Null }
    }
}

# ---------------------------------------------------------------- deploy
# Where a repository file lives on the guest: package trees and the ISO's
# includes map straight to /; anything else has no place there.
function Get-GuestPath([string]$rel) {
    $rel = $rel -replace '\\', '/'
    if ($rel -match '^packages/[^/]+/DEBIAN/') { return $null }
    if ($rel -match '^packages/[^/]+/(.+)$') { return '/' + $Matches[1] }
    if ($rel -match '^live/config/includes\.chroot/(.+)$') { return '/' + $Matches[1] }
    if ($rel -match '^live/flavours/vmtest/includes\.chroot/(.+)$') { return '/' + $Matches[1] }
    return $null
}

# Copy files into the running live system (its RAM overlay: gone at the next
# boot). No PATH: every file changed against HEAD that has a place on the guest.
function Invoke-Deploy([string[]]$paths) {
    if (-not $paths) {
        $paths = @(git -C $Repo diff --name-only HEAD) + @(git -C $Repo ls-files -o --exclude-standard)
    }
    $done = 0
    foreach ($p in $paths) {
        $full = if ([IO.Path]::IsPathRooted($p)) { $p } else { Join-Path $Repo $p }
        $rel = [IO.Path]::GetRelativePath($Repo, (Resolve-Path -LiteralPath $full).Path)
        $dest = Get-GuestPath $rel
        if (-not $dest) { Say "skipped (no place on the guest; needs a .deb or an ISO build): $rel"; continue }
        if (-not (Test-Path -LiteralPath $full -PathType Leaf)) { continue }
        $mode = '0644'
        $staged = git -C $Repo ls-files -s -- $rel
        if ($staged -match '^100755' -or (Get-Content -LiteralPath $full -TotalCount 1 -ErrorAction SilentlyContinue) -match '^#!') { $mode = '0755' }
        Invoke-Scp $full 'vm:/tmp/kitevmw-deploy'
        $rc = Invoke-Ssh ("sed -i 's/\r$//' /tmp/kitevmw-deploy && install -D -m $mode /tmp/kitevmw-deploy " + (ConvertTo-ShArg $dest) + ' && rm -f /tmp/kitevmw-deploy')
        if ($rc) { Fail "installing $dest failed" }
        Say "$rel -> $dest ($mode)"
        $done++
    }
    Say "$done file(s) deployed (the live system forgets them at the next boot)"
}

# Build kite-* .debs from the worktree in a throw-away container and install
# them in the running VM. PKG: kite-shell, kite-system, ... or
# kite-wayfire-plugins (the compositor plug-ins). No PKG: all the package trees.
function Invoke-DeployDeb([string[]]$pkgs) {
    if (-not (Get-Command docker -ErrorAction SilentlyContinue)) { Fail 'Docker is needed for deploy-deb' }
    $all = @(Get-ChildItem (Join-Path $Repo 'packages') -Directory | ForEach-Object Name)
    if (-not $pkgs) { $pkgs = $all }
    foreach ($p in $pkgs) { if ($p -notin $all -and $p -ne 'kite-wayfire-plugins') { Fail "unknown package '$p' (have: $($all -join ', '), kite-wayfire-plugins)" } }
    $tmp = Join-Path ([IO.Path]::GetTempPath()) "kitevmw-debs-$PID"
    New-Item -ItemType Directory -Force $tmp | Out-Null
    $tar = Join-Path $tmp 'src.tar'
    $name = 'kite-vmtest-deb'
    New-SourceTar $tar
    Update-BuilderImage
    & docker rm -f $name 2>$null | Out-Null
    & docker run -d --name $name $BuilderImage sleep infinity | Out-Null
    if ($LASTEXITCODE) { Fail 'docker run failed' }
    try {
        & docker cp $tar "${name}:/tmp/src.tar" | Out-Null
        $cmd = 'set -e; mkdir -p /src /debs; tar -xf /tmp/src.tar -C /src; cd /src; scripts/build-packages.sh /debs >/dev/null'
        if ('kite-wayfire-plugins' -in $pkgs) { $cmd += '; scripts/build-compositor.sh /debs >/dev/null 2>&1' }
        & docker exec $name bash -c $cmd
        if ($LASTEXITCODE) { Fail 'building the packages failed' }
        $files = @()
        foreach ($p in $pkgs) {
            $deb = (& docker exec $name sh -c "ls /debs/${p}_*.deb 2>/dev/null | head -n1").Trim()
            if (-not $deb) { Fail "no .deb for $p" }
            & docker cp "${name}:$deb" $tmp | Out-Null
            $files += Join-Path $tmp (Split-Path -Leaf $deb)
        }
    } finally {
        & docker rm -f $name 2>$null | Out-Null
    }
    $remote = @()
    foreach ($f in $files) { Invoke-Scp $f 'vm:/tmp/'; $remote += '/tmp/' + (Split-Path -Leaf $f) }
    Remove-Item -Recurse -Force $tmp -ErrorAction SilentlyContinue
    $list = ($remote | ForEach-Object { ConvertTo-ShArg $_ }) -join ' '
    $rc = Invoke-Ssh "dpkg -i $list && rm -f $list"
    if ($rc) { Fail "dpkg -i failed ($rc)" }
    Say "installed: $(($files | ForEach-Object { Split-Path -Leaf $_ }) -join ', ') (restart what uses them, e.g. $PSCommandPath restart-shell)"
}

# Restart the KiteOS shell in the session: end it cleanly (its guard ends
# with it) and start the guard again, detached, as the desktop user.
$RestartShell = @'
pkill -TERM -f 'python3 /usr/lib/kite/shell/kite-shell$' || true
for i in $(seq 1 50); do pgrep -f '^/bin/sh /usr/lib/kite/shell/kite-shell-guard' >/dev/null || break; sleep 0.1; done
setsid -f /bin/sh /usr/lib/kite/shell/kite-shell-guard >/dev/null 2>&1 </dev/null
sleep 2; pgrep -fa 'python3 /usr/lib/kite/shell/kite-shell$' >/dev/null && echo 'kite-shell restarted'
'@

# ---------------------------------------------------------------- VM
# The owner's spec (2026-12-03): 4 GB, 2 processors, 32 GB SCSI (LSI Logic)
# disk, CD/DVD 2 (SATA) = the ISO, CD/DVD (SATA) = auto detect, e1000 bridged
# (automatic), USB, sound and display auto detect, 3D on. Own values only.
function Get-VmxText([string]$isoPath) {
    @"
.encoding = "UTF-8"
config.version = "8"
virtualHW.version = "22"
displayName = "KiteOS-test"
guestOS = "debian13-64"
numvcpus = "2"
cpuid.coresPerSocket = "1"
memsize = "4096"
mks.enable3d = "TRUE"
svga.graphicsMemoryKB = "8388608"
svga.vramSize = "268435456"
svga.guestBackedPrimaryAware = "TRUE"
pciBridge0.present = "TRUE"
pciBridge4.present = "TRUE"
pciBridge4.virtualDev = "pcieRootPort"
pciBridge4.functions = "8"
pciBridge5.present = "TRUE"
pciBridge5.virtualDev = "pcieRootPort"
pciBridge5.functions = "8"
pciBridge6.present = "TRUE"
pciBridge6.virtualDev = "pcieRootPort"
pciBridge6.functions = "8"
pciBridge7.present = "TRUE"
pciBridge7.virtualDev = "pcieRootPort"
pciBridge7.functions = "8"
vmci0.present = "TRUE"
hpet0.present = "TRUE"
nvram = "KiteOS-test.nvram"
tools.syncTime = "FALSE"
powerType.powerOff = "soft"
powerType.powerOn = "soft"
powerType.suspend = "soft"
powerType.reset = "soft"
scsi0.virtualDev = "lsilogic"
scsi0.present = "TRUE"
scsi0:0.fileName = "KiteOS-test.vmdk"
scsi0:0.present = "TRUE"
sata0.present = "TRUE"
sata0:0.present = "TRUE"
sata0:0.deviceType = "cdrom-raw"
sata0:0.fileName = "auto detect"
sata0:0.autodetect = "TRUE"
sata0:1.deviceType = "cdrom-image"
sata0:1.fileName = "$isoPath"
sata0:1.present = "TRUE"
sata0:1.startConnected = "TRUE"
ethernet0.present = "TRUE"
ethernet0.connectionType = "bridged"
ethernet0.virtualDev = "e1000"
ethernet0.addressType = "generated"
ethernet0.linkStatePropagation.enable = "TRUE"
usb.present = "TRUE"
ehci.present = "TRUE"
usb_xhci.present = "TRUE"
usb.generic.allowHID = "TRUE"
sound.present = "TRUE"
sound.autoDetect = "TRUE"
sound.fileName = "-1"
floppy0.present = "FALSE"
uuid.action = "create"
msg.autoAnswer = "TRUE"
"@
}

function Find-Iso {
    if ($Iso) { return (Resolve-Path $Iso).Path }
    $f = Get-ChildItem (Join-Path $Repo 'out') -Filter 'kiteos-*-vmtest-amd64.iso' -ErrorAction SilentlyContinue |
        Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if (-not $f) { Fail 'no vmtest ISO in out\: run "kitevmw.ps1 build" or pass -Iso' }
    return $f.FullName
}

function Invoke-Create {
    if (Test-Path $Vmx) { if (Test-VmRunning) { Fail "the test VM is running: stop it first ($PSCommandPath stop)" } }
    $src = Find-Iso
    New-Item -ItemType Directory -Force $VmDir | Out-Null
    # The VM boots its own copy, so a new build never fights a running VM.
    $isoCopy = Join-Path $VmDir 'KiteOS-test.iso'
    Say "ISO: $src -> $isoCopy"
    Copy-Item -Force $src $isoCopy
    $vmdk = Join-Path $VmDir 'KiteOS-test.vmdk'
    if (-not (Test-Path $vmdk)) {
        Say 'new 32 GB disk'
        & $VDisk -c -s 32GB -a lsilogic -t 0 $vmdk | Out-Null
        if ($LASTEXITCODE) { Fail 'vmware-vdiskmanager failed' }
    }
    if (Test-Path $Vmx) {
        # Keep what VMware added (UUIDs, MAC address, PCI slots); point the CD at the copy.
        $lines = Get-Content $Vmx | Where-Object { $_ -notmatch '^sata0:1\.fileName\s*=' }
        $lines += "sata0:1.fileName = `"$isoCopy`""
        Set-Content -Path $Vmx -Value $lines -Encoding utf8NoBOM
        Say "updated $Vmx"
    } else {
        Set-Content -Path $Vmx -Value (Get-VmxText $isoCopy) -Encoding utf8NoBOM
        Say "created $Vmx"
    }
    Remove-Item -Force $KnownHosts -ErrorAction SilentlyContinue
}

function Get-GuestIp {
    if ($env:KITEVMW_IP) { return $env:KITEVMW_IP }
    $deadline = (Get-Date).AddSeconds($Timeout)
    do {
        $ip = Invoke-Vmrun getGuestIPAddress $Vmx
        if ($script:VmrunExit -eq 0 -and $ip -match '^\d+\.\d+\.\d+\.\d+$') { return $ip }
        Start-Sleep -Seconds 3
    } while ((Get-Date) -lt $deadline)
    Fail "no guest IP after $Timeout s (is the VM running the vmtest ISO? last answer: $ip)"
}

function Invoke-Start {
    if (-not (Test-Path $Vmx)) { Invoke-Create }
    if (Test-VmRunning) { Say 'the test VM is already running' }
    else {
        Remove-Item -Force $KnownHosts -ErrorAction SilentlyContinue
        Say "starting $Vmx"
        # Not through a pipe: the VMware window that vmrun opens inherits its
        # output handles and keeps them open, so reading them would never end.
        $psi = [Diagnostics.ProcessStartInfo]::new($Vmrun)
        foreach ($a in '-T', 'ws', 'start', $Vmx, 'gui') { $psi.ArgumentList.Add($a) }
        $psi.UseShellExecute = $false
        $proc = [Diagnostics.Process]::Start($psi)
        $proc.WaitForExit()
        if ($proc.ExitCode) { Fail "vmrun start failed (exit $($proc.ExitCode))" }
    }
    $ip = Get-GuestIp
    Say "guest IP: $ip"
    $deadline = (Get-Date).AddSeconds($Timeout)
    while ((Invoke-Ssh -Quiet 'true') -ne 0) {
        if ((Get-Date) -gt $deadline) { Fail "SSH to $ip did not answer within $Timeout s" }
        Start-Sleep -Seconds 3
    }
    if ((Invoke-Ssh "kite-vmtest wait $Timeout") -ne 0) { Fail 'the desktop session did not come up' }
}

# ---------------------------------------------------------------- SSH
function Get-SshOpts {
    @('-i', $Key, '-o', 'IdentitiesOnly=yes', '-o', 'BatchMode=yes', '-o', 'PasswordAuthentication=no',
      '-o', 'StrictHostKeyChecking=accept-new', '-o', "UserKnownHostsFile=$KnownHosts",
      '-o', 'ConnectTimeout=10', '-o', 'LogLevel=ERROR')
}

# The live system makes new host keys on every boot: when the saved key no
# longer matches, forget it and try once more (only this VM's known_hosts).
function Repair-HostKey([string]$ip) {
    if (-not (Test-Path $KnownHosts)) { return $false }
    $probe = (& ssh (Get-SshOpts) -o StrictHostKeyChecking=yes "root@$ip" true 2>&1 | Out-String)
    if ($probe -match 'IDENTIFICATION HAS CHANGED|Host key verification failed') {
        & ssh-keygen -q -R $ip -f $KnownHosts 2>$null | Out-Null
        return $true
    }
    return $false
}

# Runs a command over ssh; its output goes to the console, the function
# returns only the exit status.
function Invoke-Ssh {
    param([switch]$Quiet, [Parameter(ValueFromRemainingArguments)][string[]]$Remote = @())
    $ip = Get-GuestIp
    $opts = Get-SshOpts
    $rc = 255
    for ($try = 0; $try -lt 2; $try++) {
        if ($Quiet) { & ssh $opts "root@$ip" @Remote 2>$null | Out-Null }
        else { & ssh $opts "root@$ip" @Remote | Out-Host }
        $rc = $LASTEXITCODE
        if ($rc -ne 255 -or -not (Repair-HostKey $ip)) { break }
    }
    return $rc
}

# One remote command line: each argument quoted for the guest's shell.
function ConvertTo-ShArg([string]$s) { "'" + ($s -replace "'", "'\''") + "'" }
function Invoke-KiteVmtest([string[]]$a) {
    $line = 'kite-vmtest ' + (($a | ForEach-Object { ConvertTo-ShArg $_ }) -join ' ')
    $rc = Invoke-Ssh $line
    exit $rc
}

function Invoke-Scp([string]$from, [string]$to) {
    $ip = Get-GuestIp
    $from = $from -replace '^vm:', "root@${ip}:"
    $to = $to -replace '^vm:', "root@${ip}:"
    for ($try = 0; $try -lt 2; $try++) {
        & scp -q (Get-SshOpts) $from $to
        $rc = $LASTEXITCODE
        if ($rc -eq 0 -or -not (Repair-HostKey $ip)) { break }
    }
    if ($rc) { Fail "scp failed ($rc)" }
}

# ---------------------------------------------------------------- main
switch ($Command) {
    'build' { Invoke-Build }
    'watch' { & docker exec $BuildName tail -n 40 -F /build/vmtest-build.log; exit $LASTEXITCODE }
    'deploy' { Invoke-Deploy $Rest }
    'deploy-deb' { Invoke-DeployDeb $Rest }
    'restart-shell' { Invoke-KiteVmtest @('run', $RestartShell) }
    'create' { Invoke-Create }
    'start' { Invoke-Start }
    'stop' {
        $o = Invoke-Vmrun stop $Vmx $(if ($Hard) { 'hard' } else { 'soft' })
        if ($script:VmrunExit) { Fail "vmrun stop failed: $o" }
    }
    'status' {
        Invoke-Vmrun list
        if (Test-VmRunning) { "test VM IP: $(Invoke-Vmrun getGuestIPAddress $Vmx)" } else { 'test VM: not running' }
    }
    'ip' { Get-GuestIp }
    'forget' { Remove-Item -Force $KnownHosts -ErrorAction SilentlyContinue }
    'ssh' {
        # Interactive: ssh keeps the console (nothing captured in between).
        if (-not $Rest) { & ssh -t (Get-SshOpts) "root@$(Get-GuestIp)"; exit $LASTEXITCODE }
        exit (Invoke-Ssh @Rest)
    }
    'shot' {
        $dest = if ($Rest.Count -ge 1) { $Rest[0] } else {
            New-Item -ItemType Directory -Force (Join-Path $VmDir 'shots') | Out-Null
            Join-Path $VmDir ("shots\shot-{0:yyyyMMdd-HHmmss}.png" -f (Get-Date))
        }
        $rc = Invoke-Ssh 'kite-vmtest shot /tmp/kite-vmtest-shot.png'
        if ($rc) { Fail "screenshot failed ($rc)" }
        Invoke-Scp 'vm:/tmp/kite-vmtest-shot.png' $dest
        (Resolve-Path $dest).Path
    }
    { $_ -in 'click', 'move', 'scroll', 'type', 'key', 'run', 'wait', 'env' } { Invoke-KiteVmtest (@($Command) + $Rest) }
    'put' { if ($Rest.Count -ne 2) { Fail 'usage: put LOCAL REMOTE' }; Invoke-Scp $Rest[0] "vm:$($Rest[1])" }
    'get' { if ($Rest.Count -ne 2) { Fail 'usage: get REMOTE LOCAL' }; Invoke-Scp "vm:$($Rest[0])" $Rest[1] }
    default { Get-Help $PSCommandPath -Detailed | Out-String | Write-Host }
}
