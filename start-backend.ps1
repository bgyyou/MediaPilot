# MediaPilot 后端启动脚本
# 端口: 8010（区别于 OPC 的 8005、其他项目的 8000）
# 行为: 后台启动、端口占用检查、health 探活、写 PID

$ErrorActionPreference = 'Stop'

$Port = 8010
$RepoRoot = (Resolve-Path "$PSScriptRoot").Path
$BackendDir = Join-Path $RepoRoot "backend"
$LogsDir = Join-Path $RepoRoot "logs"
$LogFile = Join-Path $LogsDir "backend.log"
$OutLog = Join-Path $LogsDir "backend.out.log"
$ErrLog = Join-Path $LogsDir "backend.err.log"
$PidFile = Join-Path $LogsDir "backend.pid"

# Ensure logs dir
if (-not (Test-Path $LogsDir)) {
    New-Item -ItemType Directory -Path $LogsDir -Force | Out-Null
}

function Write-Banner {
    Write-Host ""
    Write-Host "========================================" -ForegroundColor Cyan
    Write-Host " MediaPilot Backend Startup" -ForegroundColor Cyan
    Write-Host "========================================" -ForegroundColor Cyan
    Write-Host ""
}

function Test-PortInUse {
    param([int]$PortToCheck)
    $conn = Get-NetTCPConnection -LocalPort $PortToCheck -State Listen -ErrorAction SilentlyContinue
    return $null -ne $conn
}

function Get-ProcessOnPort {
    param([int]$PortToCheck)
    $conn = Get-NetTCPConnection -LocalPort $PortToCheck -State Listen -ErrorAction SilentlyContinue
    if ($null -eq $conn) { return $null }
    $pidVal = $conn[0].OwningProcess
    try {
        $proc = Get-Process -Id $pidVal -ErrorAction Stop
        return [PSCustomObject]@{
            PID = $pidVal
            ProcessName = $proc.ProcessName
            Path = $proc.Path
            CommandLine = (Get-CimInstance Win32_Process -Filter "ProcessId=$pidVal" -ErrorAction SilentlyContinue).CommandLine
        }
    } catch {
        return [PSCustomObject]@{
            PID = $pidVal
            ProcessName = "<unknown>"
            Path = $null
            CommandLine = $null
        }
    }
}

function Get-PythonCmd {
    $py = Get-Command python -ErrorAction SilentlyContinue
    if ($py) { return $py.Source }
    $py = Get-Command python3 -ErrorAction SilentlyContinue
    if ($py) { return $py.Source }
    return $null
}

function Test-StalePidFile {
    param([string]$Path)
    if (-not (Test-Path $Path)) { return $null }
    $content = Get-Content $Path -Raw -ErrorAction SilentlyContinue
    if ([string]::IsNullOrWhiteSpace($content)) { return $null }
    $oldPid = 0
    if (-not [int]::TryParse($content.Trim(), [ref]$oldPid)) { return $null }
    $proc = Get-Process -Id $oldPid -ErrorAction SilentlyContinue
    if ($null -eq $proc) { return $null }
    # 同一个 python 进程才算匹配（防止 PID 复用）
    if ($proc.ProcessName -in @("python", "python3", "uvicorn")) {
        return $proc
    }
    return $null
}

# ===== 启动 =====
Write-Banner

# 1) Python 检查
$pythonCmd = Get-PythonCmd
if (-not $pythonCmd) {
    Write-Host "[X] 未找到 Python，请先安装 Python 3.10+ 并加入 PATH" -ForegroundColor Red
    exit 1
}
$pyVer = & $pythonCmd --version 2>&1
Write-Host "[1/5] Python: $pyVer  ($pythonCmd)" -ForegroundColor Green

# 2) 工作目录检查
if (-not (Test-Path $BackendDir)) {
    Write-Host "[X] 后端目录不存在: $BackendDir" -ForegroundColor Red
    exit 1
}
Write-Host "[2/5] Backend dir: $BackendDir" -ForegroundColor Green

# 3) Stale PID 文件检查（之前启动过但进程已死）
$staleProc = Test-StalePidFile -Path $PidFile
if ($staleProc) {
    Write-Host "[!] 旧的 PID 文件指向仍在运行的进程: PID=$($staleProc.Id) $($staleProc.ProcessName)" -ForegroundColor Yellow
    Write-Host "    该进程可能不是本脚本启动的，请先 stop-backend.ps1 或手动 Stop-Process" -ForegroundColor Yellow
    exit 1
} elseif (Test-Path $PidFile) {
    Write-Host "[!] 残留 PID 文件: $PidFile (PID 已失效，自动清理)" -ForegroundColor Yellow
    Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
}

# 4) 端口占用检查
Write-Host "[3/5] 探测端口 $Port..." -ForegroundColor Yellow
$probe = Test-NetConnection -ComputerName localhost -Port $Port -InformationLevel Quiet -WarningAction SilentlyContinue
if ($probe) {
    $info = Get-ProcessOnPort -PortToCheck $Port
    Write-Host ""
    Write-Host "[X] 端口 $Port 已被占用！" -ForegroundColor Red
    if ($info) {
        Write-Host "    PID         : $($info.PID)" -ForegroundColor Red
        Write-Host "    进程名      : $($info.ProcessName)" -ForegroundColor Red
        if ($info.Path) { Write-Host "    路径        : $($info.Path)" -ForegroundColor Red }
        if ($info.CommandLine) { Write-Host "    命令行      : $($info.CommandLine)" -ForegroundColor Red }
    } else {
        Write-Host "    (无法读取进程信息)" -ForegroundColor Red
    }
    Write-Host ""
    Write-Host "    请确认这不是 OPC (8005) 或其他项目 (8000) 的进程。" -ForegroundColor Yellow
    Write-Host "    如果是 MediaPilot 残留进程:  .\stop-backend.ps1" -ForegroundColor Yellow
    Write-Host "    如果是其他项目: 改用别的端口或停掉它" -ForegroundColor Yellow
    Write-Host "    MediaPilot 后端只使用 $Port，不会自动换端口。" -ForegroundColor Yellow
    exit 1
}
Write-Host "    端口空闲" -ForegroundColor Green

# 5) 启动 uvicorn（后台）
Write-Host "[4/5] 启动 uvicorn (后台模式)..." -ForegroundColor Yellow

# 用 Start-Process 脱壳，stdout/stderr 直接重定向到日志文件（不持有 pipe，
# 父脚本退出不会拖死子进程；Start-Process 是脱离当前 shell 的标准做法）
# 注意：main.py 内是 `from backend.config.settings import settings`，必须以
# "backend.main:app" 形式 import，working dir 也必须是仓库根目录
$proc = Start-Process `
    -FilePath $pythonCmd `
    -WorkingDirectory $RepoRoot `
    -ArgumentList "-m", "uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "$Port", "--log-level", "info" `
    -RedirectStandardOutput $OutLog `
    -RedirectStandardError $ErrLog `
    -WindowStyle Hidden `
    -PassThru `
    -ErrorAction Stop

Start-Sleep -Milliseconds 500

# 写 PID
$proc.Id | Out-File -FilePath $PidFile -Encoding ascii -NoNewline

Write-Host "    PID=$($proc.Id), 日志: $OutLog / $ErrLog" -ForegroundColor Green

# 6) Health 探活
Write-Host "[5/5] 等待服务就绪 (3s 后探活 /health)..." -ForegroundColor Yellow
$ok = $false
$healthResp = $null
for ($i = 0; $i -lt 10; $i++) {
    Start-Sleep -Seconds 1
    if ($proc.HasExited) {
        Write-Host ""
        Write-Host "[X] 进程已退出 (ExitCode=$($proc.ExitCode))" -ForegroundColor Red
        break
    }
    try {
        $resp = Invoke-WebRequest -Uri "http://localhost:$Port/health" -UseBasicParsing -TimeoutSec 3 -ErrorAction Stop
        if ($resp.StatusCode -eq 200) {
            $ok = $true
            $healthResp = $resp.Content
            break
        }
    } catch {
        # 还没就绪，再等等
    }
}

if (-not $ok) {
    Write-Host ""
    Write-Host "[X] 探活失败：http://localhost:$Port/health 不可达" -ForegroundColor Red
    if (Test-Path $ErrLog) {
        Write-Host ""
        Write-Host "---- 错误日志末尾 30 行 ----" -ForegroundColor Yellow
        Get-Content $ErrLog -Tail 30 -Encoding UTF8 -ErrorAction SilentlyContinue | ForEach-Object { Write-Host $_ }
    }
    Write-Host ""
    Write-Host "完整日志: $LogFile / $OutLog / $ErrLog" -ForegroundColor Yellow
    exit 1
}

# 成功
Write-Host ""
Write-Host "========================================" -ForegroundColor Green
Write-Host " MediaPilot 后端已起在 8010" -ForegroundColor Green
Write-Host " (区别于 OPC 的 8005 / 其他项目的 8000)" -ForegroundColor Green
Write-Host "========================================" -ForegroundColor Green
Write-Host ""
Write-Host "  PID       : $($proc.Id)" -ForegroundColor Green
Write-Host "  地址       : http://localhost:$Port" -ForegroundColor Green
Write-Host "  API 文档   : http://localhost:$Port/docs" -ForegroundColor Green
Write-Host "  健康检查   : http://localhost:$Port/health" -ForegroundColor Green
Write-Host "  日志       : $LogFile" -ForegroundColor Green
Write-Host "  PID 文件   : $PidFile" -ForegroundColor Green
Write-Host ""
Write-Host "  停止: .\stop-backend.ps1" -ForegroundColor Cyan
Write-Host ""

# 输出 health JSON
if ($healthResp) {
    Write-Host "  /health 响应:" -ForegroundColor Cyan
    try {
        $j = $healthResp | ConvertFrom-Json -ErrorAction Stop
        Write-Host ("    " + ($j | ConvertTo-Json -Compress)) -ForegroundColor Gray
    } catch {
        Write-Host "    $healthResp" -ForegroundColor Gray
    }
    Write-Host ""
}
