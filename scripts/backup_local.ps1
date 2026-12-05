param([Parameter(Mandatory=$true)][string]$OutputDirectory, [string]$Project = 'runai')
$ErrorActionPreference = 'Stop'
$destination = [IO.Path]::GetFullPath($OutputDirectory)
New-Item -ItemType Directory -Path $destination -ErrorAction Stop | Out-Null
$container = docker compose -p $Project ps -q postgres
if ($LASTEXITCODE -ne 0 -or -not $container) { throw 'PostgreSQL container is unavailable.' }
$tempDump = '/tmp/runai-backup-' + [Guid]::NewGuid().ToString('N') + '.dump'
try {
    docker exec $container pg_dump -U runai -d runai -Fc -f $tempDump
    if ($LASTEXITCODE -ne 0) { throw 'pg_dump failed.' }
    docker cp "${container}:$tempDump" (Join-Path $destination 'runai.dump')
    if ($LASTEXITCODE -ne 0) { throw 'Backup copy failed.' }
    $profile = if ($env:RUNAI_LOCAL_PROFILE_FILE) { $env:RUNAI_LOCAL_PROFILE_FILE } else { Join-Path $env:LOCALAPPDATA 'RunAI/local-profile' }
    if (Test-Path -LiteralPath $profile) {
        Copy-Item -LiteralPath $profile -Destination (Join-Path $destination 'local-profile')
    }
} finally {
    docker exec $container rm -f -- $tempDump | Out-Null
}
Write-Output $destination
