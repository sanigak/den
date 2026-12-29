# DOC: den_tv#publication
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)]
    [ValidateSet('Install','Verify','Stop')]
    [string]$Action,
    [string]$Python
)

$ErrorActionPreference = 'Stop'
$taskName = 'Den TV - web stories'
$project = Split-Path $PSScriptRoot -Parent
$script = Join-Path $project 'scripts\export_den_tv.py'
$root = 'C:\ProgramData\DenHub'
$folder = Join-Path $root 'tv'
$target = Join-Path $folder 'program.json'
$owner = [Security.Principal.WindowsIdentity]::GetCurrent().User
$arguments = '-B "' + $script + '" --destination "' + $target + '"'
$existing = Get-ScheduledTask -TaskName $taskName -ErrorAction SilentlyContinue
if ($existing -and ($existing.Actions.Count -ne 1 -or $existing.Actions[0].Arguments -ne $arguments)) {
    throw 'Another task has this name. Review the existing task.'
}
if ($Action -eq 'Stop') {
    if ($existing) {
        Disable-ScheduledTask -TaskName $taskName | Out-Null
        if ($existing.State -eq 'Running') { Stop-ScheduledTask -TaskName $taskName }
    }
    return
}

if ($Action -eq 'Install') {
    $runtime = Get-Content -Raw -LiteralPath (Join-Path $root 'den-runtime.json') | ConvertFrom-Json
    if ($runtime.root -ne $root -or $runtime.mode -ne 'production' -or $runtime.stagingCopy) {
        throw 'Use this only on the production station computer.'
    }
    $station = Join-Path (Split-Path $project -Parent) 'den-tv\bulletins.py'
    if (-not (Test-Path -LiteralPath $script -PathType Leaf) -or -not (Test-Path -LiteralPath $station -PathType Leaf)) {
        throw 'Install both projects side by side.'
    }
    if (-not $Python) { $Python = (Get-Command python.exe -CommandType Application).Source }
    $pythonw = Join-Path (Split-Path $Python -Parent) 'pythonw.exe'
    if (-not [IO.Path]::IsPathRooted($pythonw) -or -not (Test-Path -LiteralPath $pythonw -PathType Leaf)) {
        throw 'Select the Windows Python installation used for Den TV.'
    }
    if (Test-Path -LiteralPath $folder) {
        $item = Get-Item -LiteralPath $folder -Force
        if (-not $item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -or
            @(Get-ChildItem -LiteralPath $folder -Force | Where-Object { $_.Name -ne 'program.json' }).Count) {
            throw 'The publication folder must be dedicated to Den TV.'
        }
    } else {
        New-Item -ItemType Directory -Path $folder | Out-Null
    }
    $acl = [Security.AccessControl.DirectorySecurity]::new()
    $acl.SetAccessRuleProtection($true,$false)
    $identity = ([Security.Principal.NTAccount]::new('NT SERVICE\DenHub')).Translate([Security.Principal.SecurityIdentifier])
    $permissions = @{'S-1-5-18'='FullControl'; 'S-1-5-32-544'='FullControl'}
    $permissions[$owner.Value] = 'Modify'
    $permissions[$identity.Value] = 'ReadAndExecute'
    foreach ($key in $permissions.Keys) {
        $sid = [Security.Principal.SecurityIdentifier]::new($key)
        $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
            $sid,$permissions[$key],'ContainerInherit,ObjectInherit','None','Allow'))
    }
    Set-Acl -LiteralPath $folder -AclObject $acl

    $program = New-ScheduledTaskAction -Execute $pythonw -Argument $arguments -WorkingDirectory $project
    $schedule = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(5) -RepetitionInterval (New-TimeSpan -Minutes 5)
    $account = New-ScheduledTaskPrincipal -UserId $owner.Value -LogonType Interactive -RunLevel Limited
    $options = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 2)
    Register-ScheduledTask -TaskName $taskName -Action $program -Principal $account -Trigger $schedule -Settings $options -Description 'Refresh the private Den TV story file for household browsers.' -Force | Out-Null
    $previous = (Get-Item -LiteralPath $target -ErrorAction SilentlyContinue).LastWriteTimeUtc
    $published = $false
    Start-ScheduledTask -TaskName $taskName
    for ($i=0; $i -lt 45; $i++) {
        Start-Sleep -Seconds 1
        $written = (Get-Item -LiteralPath $target -ErrorAction SilentlyContinue).LastWriteTimeUtc
        if ($written -and $written -ne $previous -and (Get-ScheduledTask -TaskName $taskName).State -ne 'Running') {
            $published = $true
            break
        }
    }
    if (-not $published) { throw 'No new snapshot within 45 seconds. Check the publication task result.' }
}
$task = Get-ScheduledTask -TaskName $taskName
$info = Get-ScheduledTaskInfo -TaskName $taskName
if ($task.State -eq 'Disabled' -or $task.Principal.RunLevel -ne 'Limited' -or
    $task.Principal.LogonType -ne 'Interactive' -or $task.Triggers[0].Repetition.Interval -ne 'PT5M' -or
    $info.LastTaskResult -ne 0 -or -not (Test-Path -LiteralPath $target -PathType Leaf)) {
    throw ("Check the Den TV publication task. Last result " + $info.LastTaskResult)
}
$feed = Get-Content -LiteralPath $target -Raw -Encoding UTF8 | ConvertFrom-Json
if ($feed.version -ne 1 -or ($feed.stories -isnot [array])) { throw 'Unexpected Den TV file.' }
[ordered]@{success=$true; stories=$feed.stories.Count; updated=(Get-Item -LiteralPath $target).LastWriteTimeUtc.ToString('o'); next=$info.NextRunTime.ToString('o')} | ConvertTo-Json
