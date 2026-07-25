# MediaPilot 前端启动脚本（后台模式，端口 5180）
# 用法: .\start-frontend.ps1
# 行为: 探测端口 → 写日志 → Start-Process 启动 npm run dev → 探活 → 写 PID
# 端口被占时明确报错，绝不静默换端口（strictPort）

$ErrorActionPreference = 'Stop'

$RepoRoot = (Resolve-Path "$PSScriptRoot").Path
$WebDir   = Join-Path $RepoRoot 'web'
$LogsDir  = Join-Path $RepoRoot 'logs'
$Port     = 5180
$LogFile  = Join-Path $LogsDir 'frontend.log'
$ErrFile  = Join-Path $LogsDir 'frontend.err.log'
$PidFile  = Join-Path $LogsDir 'frontend.pid'

if (-not (Test-Path $LogsDir)) { New-Item -ItemType Directory -Path $LogsDir | Out-Null }

# 1. 端口探测
Write-Host "[1/4] 探测端口 $Port ..." -ForegroundColor Cyan
$portInUse = $false
try {
    $probe = Test-NetConnection -ComputerName localhost -Port $Port -InformationLevel Quiet -WarningAction SilentlyContinue
    if ($probe) { $portInUse = $true }
} catch { $portInUse = $false }

if ($portInUse) {
    Write-Host "[X] 端口 $Port 已被占用！" -ForegroundColor Red
    try {
        $conn = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction Stop | Select-Object -First 1
        if ($conn) {
            $proc = Get-Process -Id $conn.OwningProcess -ErrorAction SilentlyContinue
            if ($proc) {
                Write-Host "    占用进程: $($proc.ProcessName) (PID $($proc.Id))" -ForegroundColor Yellow
                Write-Host "    命令行:   $($proc.Path)" -ForegroundColor Yellow
            } else {
                Write-Host "    占用 PID: $($conn.OwningProcess) (无法获取进程详情)" -ForegroundColor Yellow
            }
        }
    } catch {
        Write-Host "    (无法获取占用进程详情: $_)" -ForegroundColor Yellow
    }
    Write-Host "    提示: 不是 MediaPilot 进程在用? 换端口或先停掉占用方。" -ForegroundColor Yellow
    Write-Host "    停止 MediaPilot: .\stop-frontend.ps1" -ForegroundColor Yellow
    exit 1
}

# 2. 清理旧日志（轮转）
if (Test-Path $LogFile) {
    $ts = Get-Date -Format 'yyyyMMdd-HHmmss'
    Move-Item -Force $LogFile (Join-Path $LogsDir "frontend.log.$ts") -ErrorAction SilentlyContinue
}
if (Test-Path $ErrFile) {
    $ts = Get-Date -Format 'yyyyMMdd-HHmmss'
    Move-Item -Force $ErrFile (Join-Path $LogsDir "frontend.err.log.$ts") -ErrorAction SilentlyContinue
}

# 3. 后台启动
Write-Host "[2/4] 启动 vite (npm run dev) 后台进程 ..." -ForegroundColor Cyan
if (-not (Test-Path (Join-Path $WebDir 'node_modules'))) {
    Write-Host "[X] web/node_modules 不存在，请先在 web/ 目录跑 npm install" -ForegroundColor Red
    exit 1
}

# Start-Process with redirected streams; PID = the npm process; we kill the tree in stop script.
$proc = Start-Process -FilePath 'npm.cmd' `
    -ArgumentList 'run','dev' `
    -WorkingDirectory $WebDir `
    -RedirectStandardOutput $LogFile `
    -RedirectStandardError  $ErrFile `
    -NoNewWindow `
    -PassThru
Write-Host "    npm PID: $($proc.Id)" -ForegroundColor Gray

# PID 落盘（用于 stop 脚本）
Set-Content -Path $PidFile -Value $proc.Id -Encoding UTF8

# 4. 探活（vite 启动慢，等 5s 后再试）
Write-Host "[3/4] 等待 vite 启动并探活 http://localhost:$Port/ ..." -ForegroundColor Cyan
$alive = $false
for ($i = 0; $i -lt 10; $i++) {
    Start-Sleep -Seconds 1
    try {
        $resp = Invoke-WebRequest -Uri "http://localhost:$Port/" -Method GET -TimeoutSec 3 -UseBasicParsing -ErrorAction Stop
        if ($resp.StatusCode -ge 200 -and $resp.StatusCode -lt 500) {
            $alive = $true
            break
        }
    } catch {
        # 还没起来 / 连接被拒 → 继续等
    }
}

if (-not $alive) {
    Write-Host "[X] 探活失败（10s 内未响应）" -ForegroundColor Red
    Write-Host "    日志尾部（stdout, 最多 30 行）:" -ForegroundColor Yellow
    if (Test-Path $LogFile) {
        Get-Content $LogFile -Tail 30 -ErrorAction SilentlyContinue | ForEach-Object { Write-Host "    | $_" -ForegroundColor DarkGray }
    } else {
        Write-Host "    (stdout 日志不存在)" -ForegroundColor DarkGray
    }
    Write-Host "    日志尾部（stderr, 最多 30 行）:" -ForegroundColor Yellow
    if (Test-Path $ErrFile) {
        Get-Content $ErrFile -Tail 30 -ErrorAction SilentlyContinue | ForEach-Object { Write-Host "    | $_" -ForegroundColor DarkGray }
    } else {
        Write-Host "    (stderr 日志不存在)" -ForegroundColor DarkGray
    }
    Write-Host "    清理: 停止 PID $($proc.Id) 并删除 PID 文件" -ForegroundColor Yellow
    try { Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue } catch {}
    Remove-Item -Force $PidFile -ErrorAction SilentlyContinue
    exit 1
}

# 5. 成功提示
Write-Host "[4/4] 探活通过 ✓" -ForegroundColor Green
Write-Host ""
Write-Host "========================================" -ForegroundColor Green
Write-Host " MediaPilot 前端已起在 $Port" -ForegroundColor Green
Write-Host " 区别于其他项目的 5173 端口" -ForegroundColor Green
Write-Host "========================================" -ForegroundColor Green
Write-Host " 访问:    http://localhost:$Port/" -ForegroundColor White
Write-Host " 日志:    $LogFile" -ForegroundColor White
Write-Host " PID 文件: $PidFile (npm PID = $($proc.Id))" -ForegroundColor White
Write-Host " 停止:    .\stop-frontend.ps1" -ForegroundColor White
Write-Host "========================================" -ForegroundColor Green
Write-Host " 代理:    /api/* → http://localhost:8010/*" -ForegroundColor DarkCyan
Write-Host "========================================" -ForegroundColor Green
exit 0
