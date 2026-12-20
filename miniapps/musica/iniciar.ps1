param(
  [string]$Relogio = "smalltv.local",
  [string]$App = "",
  [string]$Ignorar = "",
  [ValidateSet("vidro", "limpo")][string]$Estilo = "vidro",
  [string]$Pacote = "musica-vidro"
)

$ErrorActionPreference = "Stop"

if (-not $env:SMALLTV_CHAVE) {
  $sec = Read-Host -Prompt "Cole a chave de escrita (32 hex) de Miniapps -> Home Assistant" -AsSecureString
  $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)
  try {
    $env:SMALLTV_CHAVE = [Runtime.InteropServices.Marshal]::PtrToStringAuto($bstr).Trim()
  } finally {
    [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
  }
}

$script = Join-Path $PSScriptRoot "musica.py"
$argsList = @($script, "enviar", "--relogio", $Relogio, "--estilo", $Estilo, "--pacote", $Pacote, "--mostrar-agora")
if ($App) {
  $argsList += @("--app", $App)
}
if ($Ignorar) {
  $argsList += @("--ignorar", $Ignorar)
}

Write-Host "Sincronizando musica com http://$Relogio ($Estilo, Ctrl+C para parar)..."
python @argsList
