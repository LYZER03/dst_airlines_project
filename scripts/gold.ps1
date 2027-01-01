#Requires -Version 5.1
param([switch]$Enregistrer)

$ErrorActionPreference = 'Stop'
if ($env:OS -ne 'Windows_NT') { throw 'Sous Linux, utiliser python -m scripts.gold.' }
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python -PathType Leaf)) {
    throw 'Python absent. Configurer .venv depuis la racine du projet.'
}

$folder = Join-Path $env:LOCALAPPDATA 'DST-Airlines'
$file = Join-Path $folder 'dst_team_reader.dpapi'
if (-not $Enregistrer -and (Test-Path -LiteralPath $file -PathType Leaf)) {
    try {
        $password = ConvertTo-SecureString (Get-Content -LiteralPath $file -Raw)
    } catch {
        throw 'Lecture du mot de passe impossible. Relancer avec -Enregistrer.'
    }
} else {
    $password = Read-Host 'Mot de passe PostgreSQL de dst_team_reader' -AsSecureString
}
if (-not $password.Length) { throw 'Mot de passe vide.' }

# Garder les variables PostgreSQL dans le seul processus Python.
$start = [System.Diagnostics.ProcessStartInfo]::new()
$start.FileName = $python
$start.WorkingDirectory = $root
$start.Arguments = '-B -m scripts.gold'
$start.UseShellExecute = $false
$start.EnvironmentVariables['DST_GOLD_TRANSPORT'] = 'loopback'
$start.EnvironmentVariables['DST_GOLD_TEST_PORT'] = '15433'
$start.EnvironmentVariables['PGUSER'] = 'dst_team_reader'
$start.EnvironmentVariables['PGPASSWORD'] = [pscredential]::new('dst_team_reader', $password).GetNetworkCredential().Password
try {
    $child = [System.Diagnostics.Process]::Start($start)
} finally {
    $start.EnvironmentVariables.Remove('PGPASSWORD')
}
try {
    $child.WaitForExit()
    $code = $child.ExitCode
} finally {
    $child.Dispose()
}

# Chiffrer avant de toucher au fichier existant.
if ($Enregistrer -and $code -eq 0) {
    try {
        $encrypted = ConvertFrom-SecureString $password
        [void][System.IO.Directory]::CreateDirectory($folder)
        Set-Content -LiteralPath $file -Value $encrypted -NoNewline -Encoding ASCII
        Write-Host 'Acces Gold enregistre pour ce compte Windows.'
    } catch {
        Write-Warning 'Bilan termine, mais enregistrement impossible. Utiliser la saisie manuelle.'
    }
}
exit $code
