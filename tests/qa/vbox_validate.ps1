# PyOS - validacion de arranque en Oracle VirtualBox (docs/VALIDACION_ARRANQUE.md)
#
#   powershell -ExecutionPolicy Bypass -File tests\qa\vbox_validate.ps1 -Vdi C:\ruta\pyos-uefi.vdi
#
# Que hace (sin tocar tus otras VMs ni el .vdi original):
#   1. copia el .vdi a la carpeta de resultados y le da un UUID nuevo;
#   2. crea la VM "PyOS-VAL-<fecha>" con la configuracion del QA: EFI, 2 CPU, 4096 MB,
#      VBoxSVGA (32 MB), teclado y raton PS/2, SATA AHCI, NAT con Intel PRO/1000 MT (82540EM)
#      y el puerto serie COM1 a un fichero (PyOS escribe ahi todo su registro de arranque);
#   3. arranca y, en cada fase, guarda una captura de pantalla y lo que haya en el puerto serie;
#   4. en el selector pulsa "1" (LOOK); en LOOK pulsa F1 (menu) y luego flechas + Intro para
#      salir a PyOS Term: asi se comprueba que la interfaz responde al teclado;
#   5. apaga con el boton ACPI, copia VBox.log, borra la VM de prueba (no el resultado) y deja
#      todo en un .zip con registro.json. Envia ese .zip para el analisis.
#
# SIN PROBAR en el entorno de desarrollo: alli VirtualBox no puede ejecutarse (sin VT-x/AMD-V ni
# controlador vboxdrv). La configuracion de la VM (createvm/modifyvm/storageattach) si se probo
# alli con VBoxManage 7.0.16 hasta el arranque, que es donde falla por falta del controlador.
param(
    [Parameter(Mandatory = $true)][string]$Vdi,
    [string]$Out = "$env:USERPROFILE\Desktop\pyos-validacion-vbox",
    [string]$Graphics = "vboxsvga",          # vboxsvga | vmsvga | vboxvga
    [int]$MemoryMB = 4096,
    [int]$Cpus = 1,                          # con 2+, el EFI de VirtualBox 7.2.4 puede caer (#GP en CpuDxe)
    [switch]$Headless,
    [string]$VBoxManage = "C:\Program Files\Oracle\VirtualBox\VBoxManage.exe"
)
$ErrorActionPreference = "Stop"
$t0 = Get-Date
$stamp = $t0.ToString("yyyyMMdd-HHmmss")
$vm = "PyOS-VAL-$stamp"
$Out = Join-Path $Out $stamp
New-Item -ItemType Directory -Force -Path $Out | Out-Null
$serial = Join-Path $Out "serie.log"
$rec = [ordered]@{
    entorno = "Oracle VirtualBox"; fecha = $t0.ToString("s"); vm_nombre = $vm
    anfitrion = (Get-CimInstance Win32_OperatingSystem).Caption + " " + [Environment]::OSVersion.Version
    cpu_anfitrion = (Get-CimInstance Win32_Processor | Select-Object -First 1).Name
    hipervisor = ""; firmware = "EFI de VirtualBox (efi64)"
    vm = [ordered]@{ ram_mb = $MemoryMB; cpus = $Cpus; grafica = $Graphics; vram_mb = 32
                    disco = "SATA AHCI"; red = "NAT, 82540EM"; teclado_raton = "PS/2"; serie = "COM1 -> serie.log" }
    imagen = (Resolve-Path $Vdi).Path; imagen_sha256 = ""
    fases_s = [ordered]@{}; criterios = [ordered]@{}; errores = @(); avisos = @(); capturas = @()
}

# Con "Stop", en PowerShell 5.1 la salida de error de VBoxManage (p. ej. su barra «0%...100%»)
# cortaría el script: aquí se recoge como texto.
function VB { $ErrorActionPreference = "Continue"; & $VBoxManage @args 2>&1 | ForEach-Object { "$_" } | Out-String }
function Elapsed { [math]::Round(((Get-Date) - $t0).TotalSeconds, 1) }
function SerialText {
    if (-not (Test-Path $serial)) { return "" }
    $fs = [IO.File]::Open($serial, 'Open', 'Read', 'ReadWrite')
    try { (New-Object IO.StreamReader($fs, [Text.Encoding]::UTF8)).ReadToEnd() } finally { $fs.Close() }
}
function WaitFor($needle, $secs) {
    # $needle: un texto o varios (el primero que aparezca). 5.0.0 pasó el cargador al inglés;
    # las imágenes anteriores siguen en castellano.
    $end = (Get-Date).AddSeconds($secs)
    while ((Get-Date) -lt $end) {
        $txt = SerialText
        foreach ($n in @($needle)) { if ($txt.Contains($n)) { return $true } }
        Start-Sleep -Milliseconds 500
    }
    return $false
}
function Shot($name) {
    $f = Join-Path $Out "$name.png"
    VB controlvm $vm screenshotpng $f | Out-Null
    $script:rec.capturas += [ordered]@{ fase = $name; fichero = "$name.png"; t_s = (Elapsed) }
}
function Keys([string[]]$codes) { VB controlvm $vm keyboardputscancode @codes | Out-Null; Start-Sleep -Milliseconds 400 }

if (-not (Test-Path $VBoxManage)) { throw "No encuentro VBoxManage en $VBoxManage" }
$rec.hipervisor = "VirtualBox " + (VB --version).Trim()
$rec.imagen_sha256 = (Get-FileHash -Algorithm SHA256 $Vdi).Hash.ToLower()
$disk = Join-Path $Out "disco-de-prueba.vdi"
Copy-Item $Vdi $disk
VB internalcommands sethduuid $disk | Out-Null

$fase = "crear la VM"
try {
    VB createvm --name $vm --ostype Other_64 --register | Out-Null
    VB modifyvm $vm --memory $MemoryMB --cpus $Cpus --firmware efi64 --ioapic on `
        --graphicscontroller $Graphics --vram 32 --mouse ps2 --keyboard ps2 `
        --nic1 nat --nictype1 82540EM --uart1 0x3F8 4 --uartmode1 file $serial | Out-Null
    VB storagectl $vm --name SATA --add sata --controller IntelAhci | Out-Null
    VB storageattach $vm --storagectl SATA --port 0 --device 0 --type hdd --medium $disk | Out-Null
    $type = if ($Headless) { "headless" } else { "gui" }
    $fase = "arrancar"
    $r = VB startvm $vm --type $type
    if ($LASTEXITCODE -ne 0) { throw "startvm: $r" }
    Start-Sleep 10; Shot "0-firmware-10s"
    $fase = "firmware, Shell y etapa 1 (hasta el selector)"
    if (-not (WaitFor @("Your rules.", "Esperando tu elecci") 300)) { Shot "x-sin-selector"; throw "no aparecio el selector en 300 s" }
    $rec.fases_s.selector = Elapsed; Shot "1-selector"
    Keys @("02", "82")                                         # "1": PyOS LOOK
    $fase = "cargador"
    if (-not (WaitFor @("jumping to kernel_main", "saltando a kernel_main") 300)) { Shot "x-sin-cargador"; throw "el cargador no salto al kernel" }
    $rec.fases_s.cargador = Elapsed
    $fase = "kernel"
    if (-not (WaitFor @("init: started /sbin/init.py", "init: lanzado /sbin/init.py") 300)) { Shot "x-sin-kernel"; throw "el kernel no lanzo init" }
    $rec.fases_s.kernel = Elapsed
    $fase = "LOOK"
    if (-not (WaitFor @("look: desktop ready", "escritorio listo") 600)) { Shot "x-sin-look"; throw "LOOK no termino de arrancar" }
    $rec.fases_s.look = Elapsed
    Start-Sleep 8; Shot "2-look"
    $fase = "teclado en LOOK"
    Keys @("3b", "bb"); Start-Sleep 5; Shot "3-look-menu-f1"   # F1
    foreach ($i in 1..3) { Keys @("e0", "48", "e0", "c8"); Start-Sleep 1 }   # flecha arriba
    Keys @("1c", "9c")                                         # Intro
    if (-not (WaitFor @("you left PyOS LOOK", "has salido de PyOS LOOK") 300)) { Shot "x-teclado"; throw "LOOK no respondio al teclado" }
    $rec.fases_s.teclado = Elapsed; Start-Sleep 3; Shot "4-term"
    $fase = "apagado"
    VB controlvm $vm acpipowerbutton | Out-Null
    if (-not (WaitFor @("System halted.", "Sistema detenido") 180)) { $rec.avisos += "no se vio 'Sistema detenido' tras el boton ACPI" }
    $fase = "fin"
} catch {
    $rec.errores += "se detuvo en la fase '$fase': $($_.Exception.Message)"
} finally {
    Start-Sleep 3
    VB controlvm $vm poweroff | Out-Null
    Start-Sleep 3
    $info = VB showvminfo $vm --machinereadable
    $m = [regex]::Match($info, 'LogFldr="([^"]+)"')
    if ($m.Success -and (Test-Path (Join-Path $m.Groups[1].Value "VBox.log"))) {
        Copy-Item (Join-Path $m.Groups[1].Value "VBox.log") (Join-Path $Out "VBox.log")
    }
    $info | Set-Content (Join-Path $Out "vm-config.txt")
    VB storageattach $vm --storagectl SATA --port 0 --device 0 --medium none | Out-Null
    VB unregistervm $vm --delete | Out-Null              # solo la VM de prueba
    VB closemedium disk $disk | Out-Null
}
$log = SerialText
$rec.criterios."1_firmware_detecta_disco" = $log.Contains("PyOS")       # PyOS solo arranca desde el disco
$rec.criterios."2_cargador" = $log.Contains("PyOS bootloader: saltando a kernel_main")
$rec.criterios."3_kernel" = ($log.Contains("init: started /sbin/init.py") -or $log.Contains("init: lanzado /sbin/init.py"))
$rec.criterios."4_llega_a_look" = ($log.Contains("look: desktop ready") -or $log.Contains("escritorio listo"))
$rec.criterios."5_teclado_en_look" = ($log.Contains("you left PyOS LOOK") -or $log.Contains("has salido de PyOS LOOK"))
$bad = ($log -split "`n") | Where-Object { $_ -match "!!!! X64 Exception|Oops|PANICO|PÁNICO|panic" } | Select-Object -First 20
$rec.errores += $bad
$rec.criterios."6_sin_bloqueos" = (-not $bad) -and ($fase -eq "fin")
$m = [regex]::Match($log, "(?:look: desktop ready in|escritorio listo en) (\d+) ms")
$rec.look_listo_ms_segun_look = if ($m.Success) { [int]$m.Groups[1].Value } else { $null }
$rec.tiempo_hasta_look_s = $rec.fases_s.look
$ok = ($rec.criterios.Values | Where-Object { -not $_ }).Count -eq 0
$rec.resultado = if ($ok) { "SUPERADA" } else { "NO SUPERADA" }
$rec.total_s = Elapsed
$rec | ConvertTo-Json -Depth 6 | Set-Content -Encoding UTF8 (Join-Path $Out "registro.json")
Remove-Item (Join-Path $Out "disco-de-prueba.vdi") -ErrorAction SilentlyContinue
$zip = "$Out.zip"
Compress-Archive -Path "$Out\*" -DestinationPath $zip -Force
Write-Host ""
Write-Host "Resultado: $($rec.resultado)"
$rec.criterios.GetEnumerator() | ForEach-Object { Write-Host ("  {0,-26} {1}" -f $_.Key, $_.Value) }
if ($rec.errores) { Write-Host "Errores:"; $rec.errores | ForEach-Object { Write-Host "  $_" } }
Write-Host "Evidencias: $zip"
