# MediaPilot 后端停止脚本
# 端口: 8010
# 行为: 优先按 PID 文件停；如果 PID 文件丢了但端口仍有进程，警告询问是否强杀

$ErrorActionPreference = 'Stop'

$Port = 8010
$RepoRoot = (Resolve-Path "$PSScriptRoot").Path
$LogsDir = Join-Path $RepoRoot "logs"
$PidFile = Join-Path $LogsDir "backend.pid"

Write-Host ""
Write-Host "========================================" -ForegroundColor Cyan
Write-Host " MediaPilot Backend Stop" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""

function Get-ListeningPid {
    param([int]$PortToCheck)
    $conn = Get-NetTCPConnection -LocalPort $PortToCheck -State Listen -ErrorAction SilentlyContinue
    if ($null -eq $conn) { return $null }
    return $conn[0].OwningProcess
}

function Get-ProcInfo {
    param([int]$PidToCheck)
    try {
        $proc = Get-Process -Id $PidToCheck -ErrorAction Stop
        $cmd = (Get-CimInstance Win32_Process -Filter "ProcessId=$PidToCheck" -ErrorAction SilentlyContinue).CommandLine
        return [PSCustomObject]@{
            PID = $PidToCheck
            ProcessName = $proc.ProcessName
            CommandLine = $cmd
        }
    } catch {
        return $null
    }
}

# 1) 按 PID 文件停
$stopped = $false
if (Test-Path $PidFile) {
    $raw = Get-Content $PidFile -Raw -ErrorAction SilentlyContinue
    $pidVal = 0
    if (-not [string]::IsNullOrWhiteSpace($raw) -and [int]::TryParse($raw.Trim(), [ref]$pidVal)) {
        $info = Get-ProcInfo -PidToCheck $pidVal
        if ($info) {
            Write-Host "[1/3] PID 文件指向: PID=$($info.PID) 进程=$($info.ProcessName)" -ForegroundColor Yellow
            try {
                Stop-Process -Id $info.PID -Force -ErrorAction Stop
                $stopped = $true
                Write-Host "    已 Stop-Process" -ForegroundColor Green
            } catch {
                Write-Host "    Stop-Process 失败: $_" -ForegroundColor Red
            }
        } else {
            Write-Host "[1/3] PID 文件指向 PID=$pidVal，但进程已不存在" -ForegroundColor Yellow
        }
    } else {
        Write-Host "[1/3] PID 文件内容无效: '$raw'" -ForegroundColor Yellow
    }
    Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
} else {
    Write-Host "[1/3] 未找到 PID 文件: $PidFile" -ForegroundColor Yellow
}

# 等几秒让进程优雅退出
if ($stopped) {
    Start-Sleep -Seconds 2
}

# 2) 兜底：检查端口 8010 是否还有别的进程在听
Write-Host "[2/3] 检查端口 $Port 残留进程..." -ForegroundColor Yellow
$listener = Get-ListeningPid -PortToCheck $Port
$stillThere = $false
if ($listener) {
    $info = Get-ProcInfo -PidToCheck $listener
    if ($info) {
        Write-Host ""
        Write-Host "[!] 端口 $Port 仍有进程在听：" -ForegroundColor Yellow
        Write-Host "    PID         : $($info.PID)" -ForegroundColor Yellow
        Write-Host "    进程名      : $($info.ProcessName)" -ForegroundColor Yellow
        if ($info.CommandLine) { Write-Host "    命令行      : $($info.CommandLine)" -ForegroundColor Yellow }
        $stillThere = $true
    }
} else {
    Write-Host "    端口空闲" -ForegroundColor Green
}

# 3) 询问是否强杀
if ($stillThere) {
    Write-Host ""
    Write-Host "    确认要强杀 PID=$listener 吗？" -ForegroundColor Yellow
    $ans = Read-Host "    输入 y 确认强杀（其他任意键取消）"
    if ($ans -eq 'y' -or $ans -eq 'Y') {
        try {
            Stop-Process -Id $listener -Force -ErrorAction Stop
            Write-Host "    已强杀 PID=$listener" -ForegroundColor Green
            Start-Sleep -Seconds 1
            # 再确认一次
            $listener2 = Get-ListeningPid -PortToCheck $Port
            if ($listener2) {
                Write-Host "    [X] 端口 $Port 仍被 PID=$listener2 占用" -ForegroundColor Red
            } else {
                Write-Host "    端口 $Port 已空闲" -ForegroundColor Green
            }
        } catch {
            Write-Host "    强杀失败: $_" -ForegroundColor Red
        }
    } else {
        Write-Host "    取消强杀" -ForegroundColor Yellow
    }
}

Write-Host ""
Write-Host "========================================" -ForegroundColor Cyan
Write-Host " Done" -ForegroundColor Cyan
Write-Host "========================================" -ForegroundColor Cyan
Write-Host ""
