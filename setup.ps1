$ErrorActionPreference = 'Stop'
$ProjectRoot = Split-Path -Parent $MyInvocation.MyCommand.Path
$env:MPLCONFIGDIR = Join-Path $ProjectRoot 'work\matplotlib-config'
$Runtime = Join-Path $ProjectRoot '.python-runtime'
$PythonZip = Join-Path $ProjectRoot 'work\python-3.13.17-embed-amd64.zip'
$GetPip = Join-Path $ProjectRoot 'work\get-pip.py'
$BasePython = Join-Path $Runtime 'python.exe'

New-Item -ItemType Directory -Force -Path (Split-Path -Parent $PythonZip) | Out-Null
if (-not (Test-Path $BasePython)) {
    if (-not (Test-Path $PythonZip)) {
        Invoke-WebRequest 'https://www.python.org/ftp/python/3.13.17/python-3.13.17-embed-amd64.zip' -OutFile $PythonZip
    }
    $ExpectedHash = '9E35319BFFEDAB8B36AD44D8F377CB4F1733BCEC257A0B6D04D94F01486DDB38'
    $ActualHash = (Get-FileHash -LiteralPath $PythonZip -Algorithm SHA256).Hash
    if ($ActualHash -ne $ExpectedHash) { throw 'The downloaded Python runtime did not match the published SHA-256 checksum.' }
    New-Item -ItemType Directory -Force -Path $Runtime | Out-Null
    Expand-Archive -LiteralPath $PythonZip -DestinationPath $Runtime -Force
    New-Item -ItemType Directory -Force -Path (Join-Path $Runtime 'Lib\site-packages') | Out-Null
    @('python313.zip', '.', 'Lib', 'Lib\site-packages', '', 'import site') | Set-Content -LiteralPath (Join-Path $Runtime 'python313._pth') -Encoding ascii
}
if (-not (Test-Path (Join-Path $Runtime 'Lib\site-packages\pip'))) {
    if (-not (Test-Path $GetPip)) { Invoke-WebRequest 'https://bootstrap.pypa.io/get-pip.py' -OutFile $GetPip }
    & $BasePython $GetPip --no-warn-script-location
    if ($LASTEXITCODE -ne 0) { throw 'Could not bootstrap pip in the local Python runtime.' }
}
if (-not (Test-Path (Join-Path $Runtime 'Lib\site-packages\virtualenv'))) {
    & $BasePython -m pip install virtualenv
    if ($LASTEXITCODE -ne 0) { throw 'Could not install virtualenv in the local Python runtime.' }
}
if (-not (Test-Path (Join-Path $ProjectRoot '.venv\Scripts\python.exe'))) {
    & $BasePython -m virtualenv --no-seed (Join-Path $ProjectRoot '.venv')
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the project virtual environment.' }
}
if (-not (Test-Path (Join-Path $ProjectRoot '.venv\Lib\site-packages\pip\__main__.py'))) {
    & (Join-Path $ProjectRoot '.venv\Scripts\python.exe') $GetPip --no-warn-script-location
    if ($LASTEXITCODE -ne 0) { throw 'Could not bootstrap pip in the project virtual environment.' }
}
& (Join-Path $ProjectRoot '.venv\Scripts\python.exe') -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw 'Could not install pip in the project virtual environment.' }
& (Join-Path $ProjectRoot '.venv\Scripts\python.exe') -m pip install -r (Join-Path $ProjectRoot 'requirements.txt')
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed.' }
& (Join-Path $ProjectRoot '.venv\Scripts\python.exe') scripts\bootstrap.py
if ($LASTEXITCODE -ne 0) { throw 'Project data/model bootstrap failed.' }
Write-Host 'Environment, datasets, models, reports, and database are ready.'

