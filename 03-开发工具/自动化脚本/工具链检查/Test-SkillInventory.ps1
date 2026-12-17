param()
$ErrorActionPreference="Stop"
& python -X utf8 (Join-Path $PSScriptRoot "../workspace.py") Test-SkillInventory
if ($LASTEXITCODE -ne 0) { throw "检查或操作未完成，请查看上方原因。" }
