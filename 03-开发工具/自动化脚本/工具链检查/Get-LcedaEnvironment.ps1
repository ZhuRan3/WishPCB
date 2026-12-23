param(
 [ValidateSet('ENV1','ENV2','ENV3','ENV4')][string]$Level='ENV2',
 [ValidateSet('session','search','api')][string]$Probe='session'
)
$ErrorActionPreference="Stop"
if ($Level -ne 'ENV2' -and $PSBoundParameters.ContainsKey('Probe')) { throw '仅 ENV2 接受 -Probe' }
if ($Level -eq 'ENV4') {
 & python -X utf8 (Join-Path $PSScriptRoot "../../测试与实验/回归测试/CLI环境回归.py")
} else {
 $commands=@(Get-Command lceda-pro -All -ErrorAction SilentlyContinue)
 if ($commands.Count -ne 1 -or $commands[0].CommandType -ne 'Application') { throw 'lceda-pro 未找到或解析冲突，请先核对 Get-Command lceda-pro -All' }
 $file=Get-Item -LiteralPath $commands[0].Source
 $product=$file.VersionInfo.ProductVersion
 if (-not $product) { throw '缺少客户端产品版本，请核对安装文件' }
 Write-Output "安装文件 $($file.VersionInfo.ProductName) $product"
 if ($Level -eq 'ENV3') { Write-Output "PowerShell $($PSVersionTable.PSVersion) / $([System.Environment]::OSVersion)" }
 & python -X utf8 (Join-Path $PSScriptRoot "../workspace.py") Get-LcedaEnvironment --env-level $Level --probe $Probe --client-version $product
}
if ($LASTEXITCODE -ne 0) { throw "检查或操作未完成，请查看上方原因。" }
