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
  # Pasta, nao arquivo unico: o Claude Code chama o .exe a cada mensagem (statusLine), e o arquivo unico se
  # descompacta inteiro em toda chamada (cerca de 4 s, contra menos de 0,5 s em pasta)
  "--onedir",
  "--windowed",
  "--name", "SmallTV-Companheiro",
  "--icon", $icoPath,
  "--distpath", $SaidaDir,
  "--workpath", $workDir,
  "--specpath", $specDir,
  "--paths", $compDir,
  "--add-data", "${musicaPy};miniapps/musica",
  "--add-data", "${tokensmallPy};miniapps/tokensmall",
  # musica.py e tokensmall.py entram como dados e o motor os carrega pelo caminho: sem isto o PyInstaller nao ve os
  # imports deles (glob, uuid) e o .exe para na abertura com ModuleNotFoundError
  "--paths", (Split-Path -Parent $musicaPy),
  "--paths", (Split-Path -Parent $tokensmallPy),
  "--hidden-import", "musica",
  "--hidden-import", "tokensmall",
  "--hidden-import", "PIL.Image",
  "--hidden-import", "PIL.ImageFilter",
  "--hidden-import", "PIL.ImageOps",
  $entrada
)

python @pyArgs
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

$pastaApp = Join-Path $SaidaDir "SmallTV-Companheiro"
Copy-Item (Join-Path $repoRoot "LICENSE") (Join-Path $pastaApp "LICENSE.txt")
python (Join-Path $compDir "licencas.py") (Join-Path $pastaApp "LICENCAS-TERCEIROS.txt")
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

# A pasta vai inteira no zip: quem extrai na Area de Trabalho nao fica com mil arquivos soltos
$versao = python -c "import sys; sys.path.insert(0, sys.argv[1]); import config_comp; print(config_comp.VERSAO)" $compDir
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
$zip = Join-Path $SaidaDir "SmallTV-Companheiro-$versao-windows.zip"
if (Test-Path $zip) { Remove-Item $zip }
Compress-Archive -Path $pastaApp -DestinationPath $zip
$sha = (Get-FileHash $zip -Algorithm SHA256).Hash.ToLower()
[IO.File]::WriteAllText("$zip.sha256", "$sha  $(Split-Path -Leaf $zip)`n")

Write-Host "Executavel gerado em: $(Join-Path $pastaApp 'SmallTV-Companheiro.exe')"
Write-Host "Zip: $zip ($sha)"
