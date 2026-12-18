param([Parameter(Mandatory)][string]$Name,[Parameter(Mandatory)][string]$Approval,[string]$BaselineFile)
$ErrorActionPreference="Stop"
$extra = @()
if ($PSBoundParameters.ContainsKey('BaselineFile')) {
 $extra = @('--baseline', (Get-Item -LiteralPath $BaselineFile -ErrorAction Stop).FullName)
}
& python -X utf8 (Join-Path $PSScriptRoot "../workspace.py") New-HardwareProject --name=$Name --approval=$Approval @extra
if ($LASTEXITCODE -ne 0) { throw "检查或操作未完成，请查看上方原因。" }
