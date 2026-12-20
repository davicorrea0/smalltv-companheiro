param(
  [string]$SaidaDir = "",
  [switch]$InstalarDeps
)

$ErrorActionPreference = "Stop"

$compDir = $PSScriptRoot
$repoRoot = Split-Path -Parent (Split-Path -Parent $compDir)
if (-not $SaidaDir) {
  $SaidaDir = Join-Path $repoRoot "build"
}

$workDir = Join-Path $SaidaDir "companheiro-work"
$specDir = Join-Path $SaidaDir "companheiro-spec"
New-Item -ItemType Directory -Force -Path $SaidaDir, $workDir, $specDir | Out-Null

if ($InstalarDeps) {
  python -m pip install pillow==12.3.0 pyinstaller==6.22.3
  if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}

python -c "import PIL, PyInstaller" 2>$null
if ($LASTEXITCODE -ne 0) {
  Write-Error "Instale Pillow e PyInstaller antes (ou rode com -InstalarDeps): pip install pillow pyinstaller"
  exit 1
}

$icoPath = Join-Path $workDir "smalltv.ico"
python (Join-Path $compDir "companheiro.py") gerar-ico $icoPath
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$musicaPy = Join-Path (Join-Path (Split-Path -Parent $compDir) "musica") "musica.py"
$tokensmallPy = Join-Path (Join-Path (Split-Path -Parent $compDir) "tokensmall") "tokensmall.py"
$entrada = Join-Path $compDir "companheiro.py"

$pyArgs = @(
  "-m", "PyInstaller",
  "--noconfirm",
  "--clean",
  "--onefile",
  "--windowed",
  "--name", "SmallTV-Companheiro",
  "--icon", $icoPath,
  "--distpath", $SaidaDir,
  "--workpath", $workDir,
  "--specpath", $specDir,
  "--paths", $compDir,
  "--add-data", "${musicaPy};miniapps/musica",
  "--add-data", "${tokensmallPy};miniapps/tokensmall",
  "--hidden-import", "PIL.Image",
  "--hidden-import", "PIL.ImageFilter",
  "--hidden-import", "PIL.ImageOps",
  $entrada
)

python @pyArgs
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$exeGerado = Join-Path $SaidaDir "SmallTV-Companheiro.exe"
Write-Host "Executavel gerado em: $exeGerado"
