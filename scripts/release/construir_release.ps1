<#
.SYNOPSIS
  Construye las imágenes de publicación de PyOS desde Windows, con WSL2 y LAS CLAVES DEL PROPIETARIO.

.DESCRIPTION
  edk2 (Python.efi) y las herramientas del disco (mkfs.vfat, mtools, sgdisk, qemu-img) solo existen
  en Linux, así que el trabajo lo hace WSL2. Este script:
    1. Comprueba WSL2, el .zip y que -Salida no exista (nunca pisa una build anterior).
    2. Copia las claves (root, recovery, release, la de sello de tiempo, timestamp.key o solo
       timestamp.pub, y keychain.ucb si existe: 3.0, release.key nueva) a una carpeta temporal DENTRO del disco de WSL (ext4, permisos 700/600):
       en C:\ los permisos de Linux no se aplican. Las claves no pasan por la línea de órdenes ni
       por la pantalla, solo se copian como ficheros.
    3. Descomprime el .zip en WSL y ejecuta scripts/release/construir_release.py desde ahí: se
       construye exactamente el código que se publica.
    4. Copia el resultado (carpeta publicar\, sello\ si hay timestamp.key, y claves_publicas.txt)
       a -Salida.
    5. Borra SIEMPRE la copia temporal de las claves en WSL (shred), también si algo falla.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\construir_release.ps1 `
      -Claves "E:\claves-pyos" -Zip ".\PyOS-v3.0.0.zip" -Salida "C:\Users\oierp\pyos-release\v3.0.0-oficial" `
      -Cambios U -Desde 2.0.1 -Anterior 2.0.1 -ImagenAnterior ".\pyos-v2.0.1.img.gz"
#>
param(
    [Parameter(Mandatory = $true)] [string] $Claves,
    [Parameter(Mandatory = $true)] [string] $Zip,
    [Parameter(Mandatory = $true)] [string] $Salida,
    [string] $Distro = "",
    [string] $Cambios = "U",
    [string] $Antirretroceso = "",
    [string] $Desde = "",
    # Ultima version publicada (o "ninguna"): se comprueba que la nueva sigue U.P.S.
    [Parameter(Mandatory = $true)] [string] $Anterior,
    # 3.0: la pyos-vX.img.gz PUBLICADA de -Anterior (obligatoria salvo con -Anterior ninguna)
    [string] $ImagenAnterior = ""
)
$ErrorActionPreference = "Stop"

function Wsl([string] $cmd) {
    $wa = @()
    if ($Distro) { $wa += @("-d", $Distro) }
    # --exec: sin shell intermedio (si no, el shell de WSL expande antes las $variables)
    $wa += @("--exec", "bash", "-lc", $cmd)
    & wsl.exe @wa
    if ($LASTEXITCODE -ne 0) { throw "WSL falló ($LASTEXITCODE): $cmd" }
}
function WslOut([string] $cmd) {
    $wa = @()
    if ($Distro) { $wa += @("-d", $Distro) }
    $wa += @("--exec", "bash", "-lc", $cmd)
    $o = & wsl.exe @wa
    if ($LASTEXITCODE -ne 0) { throw "WSL falló ($LASTEXITCODE): $cmd" }
    return ($o -join "`n").Trim()
}
function WslPath([string] $winPath) { return WslOut "wslpath -a '$(($winPath -replace "\\", "/") -replace "'", "'\''")'" }

if (-not (Get-Command wsl.exe -ErrorAction SilentlyContinue)) { throw "No hay WSL. Instálalo con: wsl --install -d Ubuntu" }
$Claves = (Resolve-Path $Claves).Path
$Zip = (Resolve-Path $Zip).Path
if (Test-Path $Salida) { throw "$Salida ya existe: elige una carpeta nueva (no se pisa ninguna build anterior)." }
foreach ($r in "root", "recovery", "release") {
    if (-not (Test-Path (Join-Path $Claves "$r.key"))) { throw "Falta $r.key en $Claves" }
}
$ts = @("timestamp.key", "timestamp.pub", "keychain.ucb") | Where-Object { Test-Path (Join-Path $Claves $_) }
if (-not ($ts | Where-Object { $_ -like "timestamp.*" })) { throw "Falta la clave de sello de tiempo (timestamp.key) en ${Claves}: créala con release.py keygen-timestamp" }
foreach ($v in $Cambios, $Antirretroceso, $Desde, $Anterior) {
    if ($v -notmatch '^[A-Za-z0-9=,.+]*$') { throw "valor no válido: $v" }
}
if ($Anterior -ne "ninguna") {
    if (-not $ImagenAnterior) { throw "Falta -ImagenAnterior: la pyos-v$Anterior.img.gz publicada (bájala de su Release)" }
    $ImagenAnterior = (Resolve-Path $ImagenAnterior).Path
}
$name = [IO.Path]::GetFileNameWithoutExtension($Zip)          # PyOS-v3.0.0
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"

$wClaves = WslPath $Claves
$wZip = WslPath $Zip
$tmpKeys = WslOut "umask 077; mktemp -d `$HOME/.pyos-claves.XXXXXX"
try {
    Write-Host "[WSL] claves en $tmpKeys (700/600), solo mientras dura la construcción"
    $extra = ($ts | ForEach-Object { "'$wClaves'/$_" }) -join " "
    Wsl "umask 077; cp '$wClaves'/root.key '$wClaves'/recovery.key '$wClaves'/release.key $extra '$tmpKeys'/ && chmod 700 '$tmpKeys' && chmod 600 '$tmpKeys'/*"

    $wBase = "`$HOME/pyos-release/$name-$stamp"
    Write-Host "[WSL] código del .zip en $wBase/codigo"
    Wsl "mkdir -p $wBase/codigo && cp '$wZip' $wBase/ && cd $wBase/codigo && unzip -q ../$([IO.Path]::GetFileName($Zip))"

    Write-Host "[WSL] construyendo (la primera vez compila edk2: tarda)"
    $opc = "--cambios '$Cambios'"
    if ($Antirretroceso) { $opc += " --antirretroceso '$Antirretroceso'" }
    if ($Desde) { $opc += " --desde '$Desde'" }
    $opc += " --anterior '$Anterior'"
    if ($ImagenAnterior) {
        $wImg = WslPath $ImagenAnterior
        Wsl "cp '$wImg' $wBase/"
        $opc += " --imagen-anterior $wBase/$([IO.Path]::GetFileName($ImagenAnterior))"
    }
    Wsl "cd $wBase/codigo/$name && python3 scripts/release/construir_release.py --claves '$tmpKeys' --salida $wBase/salida --zip $wBase/$([IO.Path]::GetFileName($Zip)) $opc"

    New-Item -ItemType Directory -Path $Salida | Out-Null
    $wSalida = WslPath $Salida
    Wsl "cp -r $wBase/salida/publicar '$wSalida'/ && cp $wBase/salida/claves_publicas.txt '$wSalida'/ && if [ -d $wBase/salida/sello ]; then cp -r $wBase/salida/sello '$wSalida'/; fi"
    Write-Host "`nListo: $Salida\publicar (imágenes, Update Center y SHA256SUMS), $Salida\sello y $Salida\claves_publicas.txt"
    Write-Host "Siguiente: arrancar la imagen (docs\PUBLICAR_3.0.0.md)."
}
finally {
    Write-Host "[WSL] borrando la copia temporal de las claves"
    try { Wsl "shred -u '$tmpKeys'/*.key 2>/dev/null; rm -rf '$tmpKeys'" } catch { Write-Warning "Borra a mano en WSL: $tmpKeys" }
}
