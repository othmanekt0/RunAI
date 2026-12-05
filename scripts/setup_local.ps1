param([switch]$SkipModels, [switch]$PrepareVisionSearch, [string]$SourceDirectory)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
function Invoke-Checked($Executable, [string[]]$Arguments) {
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Executable failed ($LASTEXITCODE)." }
}
if (-not (Test-Path -LiteralPath '.venv/Scripts/python.exe')) {
    Invoke-Checked py @('-3.12','-m','venv','.venv')
}
$python = (Resolve-Path -LiteralPath '.venv/Scripts/python.exe').Path
Invoke-Checked $python @('-m','pip','install','-r','requirements-lock-windows.txt')
Invoke-Checked docker @('compose','up','-d','--wait','postgres')
$corpusArgs = @('-m','scripts.prepare_local_corpus','--prepare-encoder')
if ($SourceDirectory) { $corpusArgs += @('--source-dir',$SourceDirectory) }
Invoke-Checked $python $corpusArgs
if ($PrepareVisionSearch) { Invoke-Checked $python @('-m','scripts.evaluate_figures','--download') }
if (-not $SkipModels) {
    Invoke-Checked ollama @('pull','qwen3:1.7b')
    Invoke-Checked ollama @('pull','qwen2.5vl:3b')
}
Write-Output 'Setup complete. Start the FastAPI and Streamlit commands from README.md.'
