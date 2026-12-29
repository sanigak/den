# DOC: deployment#first-home-administrator
[CmdletBinding()]
param([string]$HueLabel)

function Assert-DenRestricted {
    param([string]$Path, [string[]]$Owners, [string]$ServiceSid, [switch]$Protected)
    $item = Get-Item -LiteralPath $Path -Force
    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Unexpected redirection.' }
    $acl = Get-Acl -LiteralPath $Path
    if ($Protected -and -not $acl.AreAccessRulesProtected) { throw 'Expected protected permissions.' }
    $sidType = [Security.Principal.SecurityIdentifier]
    if ($acl.GetOwner($sidType).Value -notin $Owners) { throw 'Unexpected owner.' }
    $allowed = @($Owners) + 'S-1-3-4'
    $read = [int][Security.AccessControl.FileSystemRights]::ReadAndExecute -bor
            [int][Security.AccessControl.FileSystemRights]::Synchronize
    $grants = @($acl.GetAccessRules($true, $true, $sidType) |
        Where-Object { $_.AccessControlType -eq 'Allow' })
    if (-not $grants.Count) { throw 'Missing permissions.' }
    foreach ($rule in $grants) {
        $sid = $rule.IdentityReference.Value
        if ($sid -in $allowed) { continue }
        if ($sid -ne $ServiceSid -or ([int]$rule.FileSystemRights -band (-bnot $read))) {
            throw 'Unexpected access.'
        }
    }
}

function Set-DenHomeSettings {
    param([string]$Secret, [string]$Pending, [string]$OriginalHash,
          [scriptblock]$Restart, [scriptblock]$Check)
    $rollback = $Pending + '.previous'
    $acl = (Get-Acl -LiteralPath $Secret).Sddl
    $candidateHash = (Get-FileHash -LiteralPath $Pending).Hash
    if ((Get-FileHash -LiteralPath $Secret).Hash -cne $OriginalHash -or
        (Test-Path -LiteralPath $rollback)) { throw 'Concurrent configuration change.' }
    [IO.File]::Replace($Pending, $Secret, $rollback)
    try {
        if ((Get-Acl -LiteralPath $Secret).Sddl -cne $acl) { throw 'Permissions changed.' }
        $since = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
        & $Restart
        & $Check $since
    } catch {
        try {
            if ((Get-FileHash -LiteralPath $Secret).Hash -cne $candidateHash) {
                throw 'Concurrent configuration change.'
            }
            [IO.File]::Replace($rollback, $Secret, [NullString]::Value)
            if ((Get-FileHash -LiteralPath $Secret).Hash -cne $OriginalHash -or
                (Get-Acl -LiteralPath $Secret).Sddl -cne $acl) { throw 'Recovery mismatch.' }
            & $Restart
            & $Check 0
        } catch {
            throw 'Home setup failed. Check protected settings and service recovery before retrying.'
        }
        throw 'Home verification failed. Original settings and service restored.'
    }
    Remove-Item -LiteralPath $rollback -ErrorAction SilentlyContinue
}

if ($MyInvocation.InvocationName -eq '.') { return }
$ErrorActionPreference = 'Stop'
$root = 'C:\ProgramData\DenHub'
$secret = Join-Path $root 'secrets.json'
$helper = Join-Path $PSScriptRoot 'home_setup.py'
$pending = Join-Path $root ('home-' + [Guid]::NewGuid().ToString('N') + '.pending')
$stage = 'administrator and installation'
try {
    $user = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = [Security.Principal.WindowsPrincipal]::new($user)
    if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator) -or
        (Get-Service -Name DenHub).Status -ne 'Running') { throw 'Not ready.' }
    $admins = @('S-1-5-18', 'S-1-5-32-544')
    $serviceSid = ([Security.Principal.NTAccount]::new('NT SERVICE\DenHub')).Translate(
        [Security.Principal.SecurityIdentifier]).Value
    Assert-DenRestricted $root $admins -Protected
    Assert-DenRestricted $secret $admins $serviceSid -Protected
    $original = (Get-FileHash -LiteralPath $secret).Hash
    $state = Get-Content -LiteralPath "$root\den-runtime.json" -Raw | ConvertFrom-Json
    $python = $state.python
    if ($state.root -ne $root -or $state.mode -ne 'production' -or
        $state.release -notmatch '^C:\\ProgramData\\DenHub\\releases\\[0-9]{8}T[0-9]{9}$' -or
        $python -ne "$($state.release)\venv\Scripts\python.exe") { throw 'Unexpected runtime.' }
    $options = @('--candidate', [IO.Path]::GetFileName($pending))
    if ($PSBoundParameters.ContainsKey('HueLabel')) {
        $stage = 'private Hue selection and permissions'
        if ($HueLabel -cnotmatch '\A[a-z][a-z0-9_-]{0,31}\z') { throw 'Invalid selection.' }
        $local = [Environment]::GetFolderPath('LocalApplicationData')
        if ($local -notmatch '^[a-z]:\\' -or [IO.DriveInfo]::new($local.Substring(0,3)).DriveType -ne 'Fixed') {
            throw 'Invalid local storage.'
        }
        $directory = Join-Path $local ('den-hue-' + $HueLabel)
        $selection = Join-Path $directory 'hue_bridge.json'
        $owners = $admins + $user.User.Value
        Assert-DenRestricted $directory $owners
        Assert-DenRestricted $selection $owners
        $options += @('--selection', $selection)
    }
    $stage = 'first setup, verified Tailscale identity, Home Control and optional selection'
    & $python -I -B $helper @options
    if ($LASTEXITCODE -ne 0) { throw 'Preflight failed.' }
    Set-Acl -LiteralPath $pending -AclObject (Get-Acl -LiteralPath $secret)
    Assert-DenRestricted $pending $admins $serviceSid -Protected
} catch {
    if (Test-Path -LiteralPath $pending) { Remove-Item -LiteralPath $pending }
    throw "Home setup stopped before activation. Check $stage."
}

try {
    Set-DenHomeSettings $secret $pending $original {
        Restart-Service -Name DenHub
    } {
        param($since)
        & $python -I -B $helper --since $since
        if ($LASTEXITCODE -ne 0) { throw 'Verification failed.' }
    }
} finally {
    if (Test-Path -LiteralPath $pending) { Remove-Item -LiteralPath $pending }
}
Write-Output 'Den Admin and routine worker verified for this device.'
if ($HueLabel) { Write-Output 'The service observed every selected lamp.' }
