param([Parameter(Mandatory)][string]$Name,[Parameter(Mandatory)][string]$Phase)
$ErrorActionPreference="Stop"
& python -X utf8 (Join-Path $PSScriptRoot "../workspace.py") Initialize-Stage --name=$Name --phase=$Phase
if ($LASTEXITCODE -ne 0) { throw "请先检查项目、缺失项及阶段名称。" }
