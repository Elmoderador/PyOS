<#
.SYNOPSIS
  Verifica en Windows los artefactos de una Release de PyOS (sin claves privadas).

.DESCRIPTION
  1. Siempre, con PowerShell: están los 5 ficheros de la Release, SHA256SUMS lista exactamente
     los ficheros de la carpeta (desde la 2.0.1 también los del Update Center) y todas las sumas
     coinciden.
  2. Si hay WSL2 y -Publicas: la verificación completa de scripts/release/verificar_release.py
     (claves de la imagen, firma del manifiesto, .vdi/.vhdx/.vmdk iguales a la .img, .zip). Con
     -ConUC, también que los ficheros del Update Center son los de la imagen; con -Sello, el sello
     de tiempo; con -Anterior (pyos-vX.img.gz de la versión anterior), que el cargador es el mismo
     si el manifiesto dice que no cambia.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File .\verificar_release.ps1 -Carpeta .\publicar -Version 2.0.1 `
      -Publicas .\claves_publicas.txt -Codigo .\PyOS-v2.0.1 -ConUC -Sello .\sello
#>
param(
    [Parameter(Mandatory = $true)] [string] $Carpeta,
    [Parameter(Mandatory = $true)] [string] $Version,
    [string] $Publicas = "",
    [string] $Codigo = "",
    [switch] $ConUC,
    [string] $Sello = "",
    [string] $Anterior = "",
    [string] $Distro = ""
)
$ErrorActionPreference = "Stop"
$Carpeta = (Resolve-Path $Carpeta).Path
$v = "v$Version"
$imagenes = @("PyOS-$v.zip", "pyos-$v.vdi", "pyos-$v.vmdk", "pyos-$v.vhdx", "pyos-$v.img.gz")
$fallos = 0
$sums = @{}
foreach ($l in Get-Content (Join-Path $Carpeta "SHA256SUMS")) {
    if ($l.Trim()) { $p = $l -split "\s+", 2; $sums[$p[1].Trim().TrimStart("*")] = $p[0].ToLower() }
}
$enCarpeta = @(Get-ChildItem $Carpeta -File | Where-Object { $_.Name -ne "SHA256SUMS" } | ForEach-Object { $_.Name })
foreach ($n in $imagenes) {
    if (-not $sums.ContainsKey($n)) { Write-Host "FALLO SHA256SUMS no lista $n"; $fallos++ }
}
if ((@($sums.Keys | Sort-Object) -join ",") -ne (@($enCarpeta | Sort-Object) -join ",")) {
    Write-Host "FALLO SHA256SUMS no lista justo los ficheros de la carpeta"; $fallos++
}
foreach ($n in @($sums.Keys | Sort-Object)) {
    $p = Join-Path $Carpeta $n
    if (-not (Test-Path $p)) { Write-Host "FALLO falta $n"; $fallos++; continue }
    $h = (Get-FileHash $p -Algorithm SHA256).Hash.ToLower()
    if ($h -eq $sums[$n]) { Write-Host "OK    $n" } else { Write-Host "FALLO $n ($h)"; $fallos++ }
}
if ($fallos) { Write-Host "`n$fallos fallos: NO publiques estos ficheros."; exit 1 }

if ($Publicas -and $Codigo) {
    function WslPath([string] $x) {
        $wa = @(); if ($Distro) { $wa += @("-d", $Distro) }
        return ((& wsl.exe @($wa + @("--exec", "wslpath", "-a", ($x -replace "\\", "/")))) -join "").Trim()
    }
    $wc = WslPath (Resolve-Path $Codigo).Path
    $wd = WslPath $Carpeta
    $wp = WslPath (Resolve-Path $Publicas).Path
    $cmd = "cd '$wc' && python3 scripts/release/verificar_release.py '$wd' --version $Version --publicas '$wp'"
    if ($ConUC) { $cmd += " --con-uc" }
    if ($Sello) { $cmd += " --sello '$(WslPath (Resolve-Path $Sello).Path)'" }
    if ($Anterior) { $cmd += " --anterior '$(WslPath (Resolve-Path $Anterior).Path)'" }
    $wa = @(); if ($Distro) { $wa += @("-d", $Distro) }
    & wsl.exe @($wa + @("--exec", "bash", "-lc", $cmd))
    if ($LASTEXITCODE -ne 0) { exit 1 }
} else {
    Write-Host "`nSumas correctas. Para la verificación completa pasa -Publicas y -Codigo (necesita WSL2)."
}
