# DOC: fire_tv#relay
#Requires -RunAsAdministrator
[CmdletBinding()]
param(
    [Parameter(Mandatory)][ValidateSet('Install', 'Remove')][string]$Action,
    [Parameter(Mandatory)][string]$Pythonw
)
$ErrorActionPreference = 'Stop'
$folder = Join-Path $env:LOCALAPPDATA 'Den\FireTV'
$config = Get-Content -LiteralPath (Join-Path $folder 'config.json') -Raw | ConvertFrom-Json
$exe = (Get-Item -LiteralPath $Pythonw -ErrorAction Stop).FullName
if ([IO.Path]::GetFileName($exe) -ne 'pythonw.exe') { throw 'Select the installed pythonw.exe.' }
$scriptPath = (Get-Item -LiteralPath (Join-Path $PSScriptRoot 'relay.py')).FullName
$arguments = '-B "' + $scriptPath + '" --lan'
$name = 'Den TV - Fire screens'
$rule = 'DenTV-Fire'
$user = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$existing = Get-ScheduledTask -TaskName $name -TaskPath '\' -ErrorAction SilentlyContinue
$firewall = Get-NetFirewallRule -Name $rule -ErrorAction SilentlyContinue
if ($Action -eq 'Remove') {
    if ($existing -and ($existing.Actions.Count -ne 1 -or $existing.Actions.Execute -ne $exe -or
        $existing.Actions.Arguments -ne $arguments)) { throw 'Different startup action. Inspect before removal.' }
    if ($firewall -and ($firewall.DisplayName -ne $name -or
        ($firewall | Get-NetFirewallApplicationFilter).Program -ne $exe)) { throw 'Different firewall rule.' }
    if ($firewall) { $firewall | Remove-NetFirewallRule }
    if ($existing) {
        $existing | Stop-ScheduledTask
        $existing | Unregister-ScheduledTask -Confirm:$false
    }
    return
}
if ($existing -or $firewall) { throw 'A startup task or firewall rule already exists.' }
$address = [string]$config.host
$peers = @($config.peers)
if ($config.port -ne 8767 -or !$peers.Count -or $peers -contains $address) { throw 'Invalid endpoints.' }
foreach ($ip in (@($address) + $peers)) {
    if ($ip -isnot [string] -or $ip -notmatch '^(10\.|172\.(1[6-9]|2[0-9]|3[01])\.|192\.168\.)' -or
        ([IPAddress]$ip).ToString() -ne $ip) { throw 'Expected private IPv4 addresses.' }
}
$nic = @(Get-NetIPAddress -AddressFamily IPv4 -IPAddress $address |
    Where-Object { $_.AddressState -eq 'Preferred' })
if ($nic.Count -ne 1 -or $nic[0].InterfaceAlias -ne 'Wi-Fi') { throw 'Check the Wi-Fi address.' }
if (Get-NetTCPConnection -LocalPort 8767 -State Listen -ErrorAction SilentlyContinue) {
    throw 'Stop the preview relay or other listener first.'
}
$launch = New-ScheduledTaskAction -Execute $exe -Argument $arguments -WorkingDirectory $folder
$login = New-ScheduledTaskTrigger -AtLogOn -User $user
$principal = New-ScheduledTaskPrincipal -UserId $user -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
    -RestartCount 120 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -MultipleInstances IgnoreNew
$created = $null
$allowed = $null
try {
    $created = Register-ScheduledTask -TaskName $name -Action $launch -Trigger $login -Principal $principal -Settings $settings
    $allowed = New-NetFirewallRule -Name $rule -DisplayName $name -Program $exe -Direction Inbound -Action Allow `
        -Protocol TCP -LocalPort 8767 -LocalAddress $address -RemoteAddress $peers -Profile Any `
        -InterfaceAlias $nic[0].InterfaceAlias -EdgeTraversalPolicy Block
    Start-ScheduledTask -TaskName $name
    for ($attempt=0; $attempt -lt 20; $attempt++) {
        Start-Sleep -Seconds 1
        $socket = Get-NetTCPConnection -LocalPort 8767 -LocalAddress $address -State Listen -ErrorAction SilentlyContinue
        if ($socket -and (Get-Process -Id $socket.OwningProcess).Path -eq $exe -and
            (Get-ScheduledTask -TaskName $name).State -eq 'Running') { return }
    }
    throw 'Relay did not start.'
} catch {
    if ($allowed) { $allowed | Remove-NetFirewallRule }
    if ($created) {
        $created | Stop-ScheduledTask
        $created | Unregister-ScheduledTask -Confirm:$false
    }
    throw
}
