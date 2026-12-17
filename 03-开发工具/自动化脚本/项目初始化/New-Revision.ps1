param(
 [Parameter(Mandatory)][string]$Name,
 [Parameter(Mandatory)][ValidateSet('阶段','风险','指定')][string]$Trigger,
 [Parameter(Mandatory)][string]$Base,
 [Parameter(Mandatory)][string]$Reason,
 [Parameter(Mandatory)][string]$Eda,
 [string]$Decision='未关联',[string]$Evidence='未验证',[string]$Issues='待核实',
 [switch]$Saved
)
$ErrorActionPreference='Stop'
if (!$Saved) { throw '核实目标工程已保存并停止写入后才可传入 -Saved' }
& python -X utf8 (Join-Path $PSScriptRoot '../workspace.py') New-Revision --name=$Name --trigger=$Trigger --base=$Base --reason=$Reason --eda=$Eda --decision=$Decision --evidence=$Evidence --issues=$Issues --saved
if ($LASTEXITCODE -ne 0) { throw '快照失败，核对工作源、修订记录和残留目录。' }
