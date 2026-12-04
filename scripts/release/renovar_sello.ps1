<#
.SYNOPSIS
  Renueva el sello de tiempo del Update Center de PyOS (una vez al mes) y lo sube a GitHub.

.DESCRIPTION
  El sello dice «la última versión es la X» y caduca a los 35 días. Si no se renueva, las
  máquinas siguen funcionando, pero `uc estado` dirá «sin confirmar». Pasos:
    1. Mira cuál es la última Release de -Repo y baja su uc-manifest.
    2. Comprueba que es byte a byte el de tu build (-Build, la carpeta publicar de esa versión).
    3. Copia timestamp.key a una carpeta temporal en WSL (700/600), firma el sello con
       scripts/release/renovar_sello.py del código de -Zip, lo comprueba y borra la copia de la
       clave con shred (también si algo falla).
    4. Te enseña el sello y, si escribes RENOVAR, lo sube a la Release «uc-timestamp»
       (la crea como prerelease la primera vez) y comprueba lo que quedó subido.

  Solo toca la Release «uc-timestamp». No cambia ninguna versión ni ningún fichero de main.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\renovar_sello.ps1 -Claves "E:\claves-pyos" `
      -Zip ".\PyOS-v2.0.1.zip" -Build "$env:USERPROFILE\pyos-release\v2.0.1-oficial\publicar"
#>
param(
    [Parameter(Mandatory = $true)] [string] $Claves,
    [Parameter(Mandatory = $true)] [string] $Zip,
    [Parameter(Mandatory = $true)] [string] $Build,
    [string] $Repo = "Elmoderador/PyOS",
    [string] $Salida = "",
    [string] $Distro = "",
    [switch] $SinPreguntar
)
$ErrorActionPreference = "Stop"
$Stamp = Get-Date -Format "yyyyMMdd-HHmmss"
if (-not $Salida) { $Salida = Join-Path $env:USERPROFILE "pyos-release\sello-$Stamp" }

function Paso([string] $t) { Write-Host "`n=== $t ===" -ForegroundColor Cyan }
function Ok([string] $t) { Write-Host "  OK  $t" -ForegroundColor Green }
function Falla([string] $t) { Write-Host "  FALLO  $t" -ForegroundColor Red; exit 1 }
function Run([string] $exe, [string[]] $a) {
    & $exe @a
    if ($LASTEXITCODE -ne 0) { Falla "$exe $($a -join ' ') (código $LASTEXITCODE)" }
}
# ¿Sale con 0? Sin convertir su salida de error en excepción (en PowerShell 5.1, con "Stop",
# cualquier línea en stderr de un programa redirigida con 2>&1 corta el script).
function Sale0([string] $exe, [string[]] $a) {
    $ErrorActionPreference = "Continue"
    & $exe @a 2>&1 | Out-Null
    return ($LASTEXITCODE -eq 0)
}
function WslArgs([string] $cmd) {
    $wa = @()
    if ($Distro) { $wa += @("-d", $Distro) }
    return $wa + @("--exec", "bash", "-lc", $cmd)
}
function WslPath([string] $p) {
    $o = & wsl.exe @(WslArgs "wslpath -a '$($p -replace "\\", "/")'")
    if ($LASTEXITCODE -ne 0) { Falla "wslpath $p" }
    return ($o -join "").Trim()
}

Paso "1/4 Última versión publicada"
foreach ($c in "gh", "wsl.exe") {
    if (-not (Get-Command $c -ErrorAction SilentlyContinue)) { Falla "falta $c" }
}
if (-not (Sale0 "gh" @("auth", "status"))) { Falla "gh sin sesión: ejecuta  gh auth login" }
# 3.0: una ruta que no existe se explica (antes salía el error en inglés de Resolve-Path).
function Ruta([string] $p, [string] $nombre, [string] $que) {
    if (-not (Test-Path -LiteralPath $p)) {
        Falla "-$nombre no existe: $p`n         ($que)"
    }
    return (Resolve-Path -LiteralPath $p).Path
}
$Claves = Ruta $Claves "Claves" "la carpeta (o el USB) donde guardas timestamp.key"
$Zip = Ruta $Zip "Zip" "el PyOS-vX.Y.Z.zip del código de la versión publicada"
$Build = Ruta $Build "Build" "la carpeta publicar de la build oficial, p. ej. Documents\PyOS\pyos-release\v2.0.1-oficial\publicar"
if (-not (Test-Path (Join-Path $Claves "timestamp.key"))) { Falla "no está timestamp.key en ${Claves}" }
if (Test-Path $Salida) { Falla "$Salida ya existe: elige otra -Salida" }
$Ultima = ((& gh release view --repo $Repo --json tagName --jq ".tagName") -join "").Trim()
if ($LASTEXITCODE -ne 0 -or $Ultima -notmatch '^v\d+\.\d+\.\d+$') { Falla "no sé cuál es la última Release de $Repo ($Ultima)" }
Ok "última Release: $Ultima"
$Local = Join-Path $Build "uc-manifest-$Ultima"
if (-not (Test-Path $Local)) { Falla "no está ${Local}: -Build tiene que ser la carpeta publicar de la $Ultima" }

$Tmp = Join-Path $env:TEMP "pyos-sello-$Stamp"
New-Item -ItemType Directory -Path $Tmp | Out-Null
Run "gh" @("release", "download", $Ultima, "--repo", $Repo, "--pattern", "uc-manifest-$Ultima", "--dir", $Tmp)
$Publicado = Join-Path $Tmp "uc-manifest-$Ultima"
Ok "uc-manifest-$Ultima bajado de GitHub"

Paso "2/4 Firmar el sello (en WSL; la clave solo vive ahí mientras tanto)"
Expand-Archive $Zip -DestinationPath (Join-Path $Tmp "codigo")
$Codigo = Get-ChildItem (Join-Path $Tmp "codigo") -Directory | Select-Object -First 1
if (-not (Test-Path (Join-Path $Codigo.FullName "scripts\release\renovar_sello.py"))) { Falla "el .zip no trae scripts/release/renovar_sello.py (hace falta la 2.0.1 o posterior)" }
$wCodigo = WslPath $Codigo.FullName
$wClaves = WslPath $Claves
$wLocal = WslPath $Local
$wPublicado = WslPath $Publicado
New-Item -ItemType Directory -Path $Salida | Out-Null
$wSalida = WslPath $Salida
$pub = ""
if (Test-Path (Join-Path $Claves "timestamp.pub")) { $pub = "'$wClaves'/timestamp.pub" }
Run "wsl.exe" (WslArgs "umask 077; t=`$(mktemp -d) && cp '$wClaves'/timestamp.key $pub `$t/ && chmod 600 `$t/* && cd '$wCodigo' && python3 scripts/release/renovar_sello.py --clave `$t/timestamp.key --manifiesto '$wLocal' --publicado '$wPublicado' --ultima '$Ultima' --salida `$t/sello && cp `$t/sello/uc-timestamp-stable `$t/sello/uc-timestamp-stable.sig '$wSalida'/; rc=`$?; shred -u `$t/timestamp.key 2>/dev/null; rm -rf `$t; exit `$rc")
$Ficheros = @("uc-timestamp-stable", "uc-timestamp-stable.sig") | ForEach-Object { Join-Path $Salida $_ }
foreach ($f in $Ficheros) { if (-not (Test-Path $f)) { Falla "no se creó $f" } }
Ok "sello firmado y comprobado en $Salida"

Paso "3/4 Confirmar"
if (-not $SinPreguntar) {
    $r = Read-Host "¿Subir este sello a la Release uc-timestamp de ${Repo}? (escribe RENOVAR)"
    if ($r -cne "RENOVAR") { Write-Host "Parado. No se ha subido nada." -ForegroundColor Yellow; exit 2 }
}

Paso "4/4 Subir"
if (Sale0 "gh" @("release", "view", "uc-timestamp", "--repo", $Repo)) {
    Run "gh" (@("release", "upload", "uc-timestamp", "--repo", $Repo, "--clobber") + $Ficheros)
} else {
    Run "gh" (@("release", "create", "uc-timestamp", "--repo", $Repo, "--prerelease", "--latest=false",
        "--title", "Sello de tiempo del Update Center",
        "--notes", "Sello de tiempo firmado del Update Center de PyOS (2.0.1 y posteriores): dice cuál es la última versión y caduca a los 35 días. Se renueva cada mes. No es una versión de PyOS: no hay nada que descargar aquí.") + $Ficheros)
}
$Vuelta = Join-Path $Tmp "vuelta"
New-Item -ItemType Directory -Path $Vuelta | Out-Null
Run "gh" @("release", "download", "uc-timestamp", "--repo", $Repo, "--dir", $Vuelta)
foreach ($f in $Ficheros) {
    $n = Split-Path -Leaf $f
    $a = (Get-FileHash $f -Algorithm SHA256).Hash
    $b = (Get-FileHash (Join-Path $Vuelta $n) -Algorithm SHA256).Hash
    if ($a -ne $b) { Falla "lo subido de $n no coincide" }
}
Remove-Item -Recurse -Force $Tmp
Ok "sello de $Ultima publicado y comprobado"
Write-Host "Próxima renovación: antes del $((Get-Date).AddDays(30).ToString('yyyy-MM-dd')) (caduca a los 35 días)."
