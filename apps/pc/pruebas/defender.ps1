# Revisa archivos con Microsoft Defender. Falla si detecta algo o si no esta revisando.
param([Parameter(Mandatory)][string[]]$Files)
$ErrorActionPreference = "Stop"
# Los servidores de GitHub traen excluidos sus discos.
$settings = Get-MpPreference
if ($settings.ExclusionPath) { Remove-MpPreference -ExclusionPath $settings.ExclusionPath }
Set-MpPreference -MAPSReporting Advanced -SubmitSamplesConsent NeverSend -CloudBlockLevel High -CloudExtendedTimeout 50 -DisableRealtimeMonitoring $false
$tool = "$env:ProgramFiles\Windows Defender\MpCmdRun.exe"
& $tool -SignatureUpdate | Out-Host
Get-MpComputerStatus | Format-List AntivirusEnabled, AntivirusSignatureVersion, AntivirusSignatureLastUpdated | Out-Host

function Test-File($path) {
  & $tool -Scan -ScanType 3 -File (Resolve-Path $path).Path -DisableRemediation | Out-Host
  return $LASTEXITCODE -eq 0
}

# EICAR: un texto inofensivo que todo antivirus debe detectar.
$control = "$env:RUNNER_TEMP\control.txt"
Set-Content $control ('X5O!P%@AP[4\PZX54(P^)7CC)7}$' + 'EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*') -NoNewline
if (Test-File $control) { throw "Defender no esta revisando" }

$bad = @($Files | Where-Object { -not (Test-File $_) })
if ($bad) { throw "Defender detecto algo en: $($bad -join ', ')" }
"Sin detecciones: $($Files -join ', ')"
