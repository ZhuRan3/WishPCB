param(
 [ValidateSet('L1','L2','L3','L4')][string]$Level='L4',
 [string]$Name, [string]$Phase, [string]$Scope
)
$ErrorActionPreference="Stop"
& python -X utf8 (Join-Path $PSScriptRoot "../workspace.py") Check-Workspace --level=$Level --name=$Name --phase=$Phase --scope=$Scope
if ($LASTEXITCODE -ne 0) { throw "检查或操作未完成，请查看上方原因。" }
