# PyOS 2.0.0 - matriz manual de QA en VirtualBox y Hyper-V (decisión E3, prueba T-UC-15).
#
# SIN PROBAR en el entorno de desarrollo (no hay Windows ni hipervisores): es el guion para el
# QA del propietario. Crea una VM por hipervisor con el disco de la build local y muestra la
# lista de comprobación. No borra VMs existentes con otro nombre ni toca discos de 1.x.
#
#   powershell -ExecutionPolicy Bypass -File tests\qa\vm_matrix.ps1 -Build C:\ruta\build\uefi
#   (Hyper-V necesita una consola de administrador)
#
param(
    [Parameter(Mandatory = $true)][string]$Build,
    [string]$Name = "PyOS-2.0-QA",
    [switch]$SoloVirtualBox,
    [switch]$SoloHyperV
)
$ErrorActionPreference = "Stop"

function Copia($origen, $destino) {
    if (-not (Test-Path $origen)) { throw "no existe $origen (genera los discos con mkuefi)" }
    Copy-Item $origen $destino -Force
    return (Resolve-Path $destino).Path
}

function VirtualBox {
    $vb = "C:\Program Files\Oracle\VirtualBox\VBoxManage.exe"
    if (-not (Test-Path $vb)) { Write-Warning "VirtualBox no está instalado"; return }
    $vm = "$Name-VBox"
    $disco = Copia (Join-Path $Build "pyos-uefi.vdi") (Join-Path $env:TEMP "$vm.vdi")
    & $vb internalcommands sethduuid $disco | Out-Null       # UUID nuevo: copia independiente
    & $vb createvm --name $vm --ostype Other_64 --register | Out-Null
    & $vb modifyvm $vm --memory 512 --firmware efi64 --ioapic on `
        --graphicscontroller vboxsvga --vram 32 --mouse ps2 --keyboard ps2 `
        --nic1 nat --nictype1 82540EM
    & $vb storagectl $vm --name SATA --add sata --controller IntelAhci
    & $vb storageattach $vm --storagectl SATA --port 0 --device 0 --type hdd --medium $disco
    & $vb startvm $vm | Out-Null
    Write-Host "VirtualBox: VM '$vm' arrancada con $disco"
}

function HyperV {
    if (-not (Get-Command New-VM -ErrorAction SilentlyContinue)) {
        Write-Warning "Hyper-V no está disponible (o la consola no es de administrador)"; return
    }
    $vm = "$Name-HyperV"
    $disco = Copia (Join-Path $Build "pyos-uefi.vhdx") (Join-Path $env:TEMP "$vm.vhdx")
    New-VM -Name $vm -Generation 2 -MemoryStartupBytes 512MB -VHDPath $disco | Out-Null
    # Generación 2 = UEFI. PyOS no lleva firma de Microsoft: sin arranque seguro.
    Set-VMFirmware -VMName $vm -EnableSecureBoot Off
    $sw = Get-VMSwitch | Where-Object { $_.Name -eq "Default Switch" } | Select-Object -First 1
    if ($sw) { Connect-VMNetworkAdapter -VMName $vm -SwitchName $sw.Name }
    # La e1000 que conoce PyOS es "adaptador de red heredado", que Hyper-V solo da en
    # generación 1: en generación 2 PyOS arranca sin red (dato a anotar en el QA).
    Start-VM -Name $vm
    vmconnect.exe localhost $vm
    Write-Host "Hyper-V: VM '$vm' arrancada con $disco"
}

if (-not $SoloHyperV) { VirtualBox }
if (-not $SoloVirtualBox) { HyperV }

@"

Lista de comprobación (anota OK / FALLA y una captura de cada punto):
  1. El selector de arranque aparece; PyOS Term y PyOS LOOK arrancan.
  2. 'uc estado': 2.0.0 (stable), conjunto A buena, conjunto B vacía.
  3. 'diag': volumen de sistema verificado; bootloader copia A.
  4. LOOK: barra de tareas, Alt+1..4 (escritorios), Alt+L (lanzador), menú Sistema
     (Monitor, Diagnóstico, Actualizaciones, Avisos), Editor, Explorador, Terminal.
  5. Red (VirtualBox, NAT): 'ifconfig', 'ping -c 2 10.0.2.2', 'uc buscar'
     (con GitHub real: sin una Release 2.x publicada debe decir 'al día').
  6. Actualización con un .ucb de prueba firmado con las claves de ESA build:
     'uc importar /root/up.ucb', 'reboot', esperar 'update confirmed' ('actualización confirmada' antes de 5.0.0),
     'uc historial', 'uc volver', 'reboot', 'uc estado' -> 2.0.0.
  7. Selector de arranque -> 'PyOS (versión anterior)' / 'PyOS (previous version)' con una 2.0.1 confirmada.
  8. Apagado con el botón de la VM (ACPI): 'System halted.' ('Sistema detenido' antes de 5.0.0).
"@ | Write-Host
