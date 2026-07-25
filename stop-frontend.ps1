# MediaPilot 前端停止脚本
# 用法: .\stop-frontend.ps1
# 行为: 读 logs/frontend.pid → 杀进程族 → 兜底查端口

$ErrorActionPreference = 'SilentlyContinue'

$RepoRoot = (Resolve-Path "$PSScriptRoot").Path
$LogsDir  = Join-Path $RepoRoot 'logs'
$Port     = 5180
$PidFile  = Join-Path $LogsDir 'frontend.pid'

function Test-Port5180 {
    try {
        return (Test-NetConnection -ComputerName localhost -Port $Port -InformationLevel Quiet -WarningAction SilentlyContinue)
    } catch { return $false }
}

# 1. PID 文件路径
if (-not (Test-Path $PidFile)) {
    Write-Host "[i] $PidFile 不存在" -ForegroundColor DarkGray
} else {
    $pidSaved = (Get-Content -Path $PidFile -Raw -ErrorAction SilentlyContinue).Trim()
    if ($pidSaved -match '^\d+$') {
        $proc = Get-Process -Id ([int]$pidSaved) -ErrorAction SilentlyContinue
        if ($proc) {
            Write-Host "[1/3] 杀 npm PID $pidSaved ($($proc.ProcessName))" -ForegroundColor Cyan
            Stop-Process -Id ([int]$pidSaved) -Force -ErrorAction SilentlyContinue
        } else {
            Write-Host "[i] PID $pidSaved 已不在运行" -ForegroundColor DarkGray
        }
    } else {
        Write-Host "[X] PID 文件内容无效: '$pidSaved'" -ForegroundColor Yellow
    }
    Remove-Item -Force $PidFile -ErrorAction SilentlyContinue
}

# 2. 杀整个 vite 进程族（npm start 是父进程，下面挂着 node + vite）
Write-Host "[2/3] 清理 vite/node 子进程族 ..." -ForegroundColor Cyan
Get-Process -Name 'node' -ErrorAction SilentlyContinue | ForEach-Object {
    try {
        $cmd = (Get-CimInstance Win32_Process -Filter "ProcessId = $($_.Id)" -ErrorAction SilentlyContinue).CommandLine
        if ($cmd -and $cmd -match 'vite') {
            Write-Host "    杀 node PID $($_.Id): $cmd" -ForegroundColor DarkGray
            Stop-Process -Id $_.Id -Force -ErrorAction SilentlyContinue
        }
    } catch {}
}

# 3. 端口兜底检查
Write-Host "[3/3] 验证端口 $Port 已释放 ..." -ForegroundColor Cyan
Start-Sleep -Seconds 1
if (Test-Port5180) {
    Write-Host "[!] 端口 $Port 还在听（PID 文件已清但有进程占着）" -ForegroundColor Yellow
    try {
        $conn = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction Stop | Select-Object -First 1
        if ($conn) {
            $p = Get-Process -Id $conn.OwningProcess -ErrorAction SilentlyContinue
            if ($p) {
                Write-Host "    占用进程: $($p.ProcessName) (PID $($p.Id))" -ForegroundColor Yellow
                Write-Host "    强杀?  y/n " -ForegroundColor Yellow -NoNewline
                $ans = Read-Host
                if ($ans -eq 'y' -or $ans -eq 'Y') {
                    Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue
                    Start-Sleep -Seconds 1
                    if (Test-Port5180) {
                        Write-Host "[X] 强杀后端口仍占用（可能权限不够或进程被 OS 重启）" -ForegroundColor Red
                        exit 1
                    } else {
                        Write-Host "[OK] 强杀成功，端口已释放" -ForegroundColor Green
                    }
                } else {
                    Write-Host "[i] 未强杀，端口 $Port 仍占用" -ForegroundColor Yellow
                }
            }
        }
    } catch {
        Write-Host "[X] 无法获取占用进程详情: $_" -ForegroundColor Red
        exit 1
    }
} else {
    Write-Host "[OK] 端口 $Port 已释放" -ForegroundColor Green
}

exit 0
