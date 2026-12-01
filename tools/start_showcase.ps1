param([string]$Database='D:/axm2/samplecraft-ai/.local/samplecraft-showcase-v1/workspace.sqlite3')
$ErrorActionPreference='Stop'
$projectRoot='D:/axm2/samplecraft-ai'
$localRoot=[IO.Path]::GetFullPath((Join-Path $projectRoot '.local'))+[IO.Path]::DirectorySeparatorChar
$resolvedDatabase=[IO.Path]::GetFullPath($Database)
if(-not $resolvedDatabase.StartsWith($localRoot,[StringComparison]::OrdinalIgnoreCase) -or -not (Test-Path -LiteralPath $resolvedDatabase -PathType Leaf)){throw '仅允许启动项目.local内已有的展示库'}
$pidPointer=Join-Path $projectRoot '.local/batch-agent-20261201/preview-pid.txt'
$ownedProcessId=[int](Get-Content -LiteralPath $pidPointer)
$currentProcess=Get-CimInstance Win32_Process -Filter ('ProcessId='+$ownedProcessId)
$listener=Get-NetTCPConnection -LocalPort 8064 -State Listen -ErrorAction SilentlyContinue
if($listener -and @($listener.OwningProcess | Select-Object -Unique)[0] -ne $ownedProcessId){throw '8064由其他进程占用，未停止任何进程'}
if($currentProcess){
 if($currentProcess.CommandLine -notlike '*samplecraft.start*--port*8064*' -or $currentProcess.CommandLine -notlike '*D:/axm2/samplecraft-ai/.local/*'){throw '预览PID不是本项目服务，未停止'}
 Stop-Process -Id $ownedProcessId
}
$runPath=Join-Path $projectRoot ('.local/showcase-service-'+[DateTime]::Now.ToString('yyyyMMdd-HHmmss'))
New-Item -ItemType Directory -Path $runPath | Out-Null
# Preserve the existing shared provider configuration and budget file. No ledger resets.
$env:SAMPLECRAFT_ENABLE_AGENT='1'
$env:SAMPLECRAFT_ENABLE_LIVE_MODEL='1'
$env:SAMPLECRAFT_ALLOW_EXTERNAL_MODEL='1'
$env:SAMPLECRAFT_ENABLE_ASSISTANT='0'
$env:SAMPLECRAFT_AGENT_CONFIG_PATH=Join-Path $projectRoot '.local/batch-agent-20261201/live-config.json'
$service=Start-Process -FilePath 'D:/conda/python.exe' -ArgumentList @('-B','-X','utf8','-m','samplecraft.start','--db',$resolvedDatabase.Replace('\','/'),'--port','8064') -WorkingDirectory $projectRoot -WindowStyle Hidden -RedirectStandardOutput (Join-Path $runPath 'stdout.log') -RedirectStandardError (Join-Path $runPath 'stderr.log') -PassThru
[IO.File]::WriteAllText($pidPointer,[string]$service.Id)
[IO.File]::WriteAllText((Join-Path $projectRoot '.local/active-showcase-db.txt'),$resolvedDatabase)
[IO.File]::WriteAllText((Join-Path $runPath 'pid.txt'),[string]$service.Id)
Write-Output ('Preview PID '+$service.Id)
Write-Output ('Database '+$resolvedDatabase)
