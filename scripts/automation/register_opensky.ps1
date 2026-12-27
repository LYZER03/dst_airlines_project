#Requires -Version 5.1
[CmdletBinding(SupportsShouldProcess)]
param([switch]$Install)
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$python = Join-Path $root '.venv\Scripts\python.exe'
$name = 'DST Airlines - OpenSky LFPG'
$sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
$start = [datetime]::UtcNow.Date.AddHours(5).ToString("yyyy-MM-dd'T'HH:mm:ss'Z'")
$xml = @"
<Task version="1.3" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <Triggers>
    <CalendarTrigger>
      <StartBoundary>$start</StartBoundary>
      <ScheduleByDay><DaysInterval>1</DaysInterval></ScheduleByDay>
    </CalendarTrigger>
    <LogonTrigger><Delay>PT1M</Delay><UserId>$sid</UserId></LogonTrigger>
  </Triggers>
  <Principals>
    <Principal id="User">
      <UserId>$sid</UserId>
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>true</RunOnlyIfNetworkAvailable>
    <ExecutionTimeLimit>PT50M</ExecutionTimeLimit>
    <RestartOnFailure><Interval>PT1H</Interval><Count>2</Count></RestartOnFailure>
  </Settings>
  <Actions Context="User">
    <Exec>
      <Command>$([Security.SecurityElement]::Escape($python))</Command>
      <Arguments>-B -m scripts.automation.opensky_windows --execute --scheduled</Arguments>
      <WorkingDirectory>$([Security.SecurityElement]::Escape($root))</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"@
if (-not $Install) {
    return [xml]$xml
}
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) { throw 'Python absent' }
if (-not (Test-Path -LiteralPath "$HOME\.opensky\credentials.json" -PathType Leaf)) {
    throw 'Identifiants OpenSky absents'
}
$branch = git -C $root branch --show-current
if ($branch -ne 'main') { throw 'Installation depuis main uniquement' }
if ($PSCmdlet.ShouldProcess($name, 'Register-ScheduledTask')) {
    Register-ScheduledTask -TaskName $name -Xml $xml
}
