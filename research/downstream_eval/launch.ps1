# Start run.py as an independent process (created by WMI, so it survives the Claude session ending).
# usage: powershell -File launch.ps1 <name> <args for run.py...>
param([string]$name)
$rest = $args -join ' '
$dir = "E:\253_project\system_eval"
New-Item -ItemType Directory -Force "$dir\logs" | Out-Null
Remove-Item "$dir\logs\$name.log" -ErrorAction SilentlyContinue
$script = if ($env:SYSEVAL_SCRIPT) { $env:SYSEVAL_SCRIPT } else { "run.py" }
$cmd = "cmd.exe /c cd /d $dir && uv run python -W ignore $script $rest > logs\$name.log 2>&1 & echo EXIT %errorlevel% >> logs\$name.log"
$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{CommandLine = $cmd; CurrentDirectory = $dir}
"started $name pid=$($r.ProcessId) rc=$($r.ReturnValue)"
