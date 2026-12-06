# 메모리 점검 (읽기 전용): Windows 호스트 · Docker 컨테이너 · Node.js 프로세스
# 사용: powershell -NoProfile -ExecutionPolicy Bypass -File scripts\memory-check.ps1 [-OutFile 경로]
# 이 파일은 UTF-8 (BOM) 으로 저장해야 Windows PowerShell 5.1 에서 한글이 깨지지 않습니다.
param(
    [string]$OutFile = "",
    [int]$Top = 12
)

$ErrorActionPreference = 'Continue'

# 콘솔 입출력 UTF-8
$utf8 = New-Object System.Text.UTF8Encoding($false)
try { chcp.com 65001 > $null } catch {}
[Console]::InputEncoding = $utf8
[Console]::OutputEncoding = $utf8
$OutputEncoding = $utf8
$PSDefaultParameterValues['Out-File:Encoding'] = 'utf8'

$lines = New-Object System.Collections.Generic.List[string]
function Add-Line([string]$text) { $lines.Add($text); Write-Output $text }

# 사용자 경로 마스킹: 정규식 대신 리터럴 치환 (InvalidRegularExpression 방지)
$userProfile = $env:USERPROFILE
function Hide-UserPath([string]$s) {
    if ([string]::IsNullOrEmpty($s)) { return '' }
    if ($userProfile) { $s = $s.Replace($userProfile, '%USERPROFILE%') }
    if ($s.Length -gt 160) { $s = $s.Substring(0, 160) + '…' }
    return $s
}

Add-Line ("# 메모리 점검 {0}" -f (Get-Date).ToUniversalTime().ToString('yyyy-MM-ddTHH:mm:ssZ'))

# 1) 호스트 메모리
$os = Get-CimInstance Win32_OperatingSystem
$freeMB = [int]($os.FreePhysicalMemory / 1KB)
$totalMB = [int]($os.TotalVisibleMemorySize / 1KB)
Add-Line ("호스트 여유 MB: {0} / 전체 MB: {1} ({2:N1}% 사용)" -f $freeMB, $totalMB, (100 * ($totalMB - $freeMB) / $totalMB))

Add-Line "## 상위 프로세스 (Working Set)"
Get-Process | Sort-Object WorkingSet64 -Descending | Select-Object -First $Top | ForEach-Object {
    Add-Line ("{0,-32} {1,6} MB" -f $_.ProcessName, [int]($_.WorkingSet64 / 1MB))
}

# 2) Docker 컨테이너 (조회만, 중지·삭제 없음)
Add-Line "## docker"
if (Get-Command docker -ErrorAction SilentlyContinue) {
    $stats = docker stats --no-stream --format "{{.Name}} {{.MemUsage}} {{.CPUPerc}}" 2>&1
    if ($LASTEXITCODE -eq 0) { $stats | ForEach-Object { Add-Line ([string]$_) } }
    else { Add-Line "docker stats 실패: Docker 데몬 응답 없음" }
} else {
    Add-Line "docker 명령을 찾을 수 없음"
}

# 3) Node.js 프로세스 (Win32_Process)
Add-Line "## node 프로세스"
$nodes = @(Get-CimInstance Win32_Process -Filter "Name = 'node.exe'" | Sort-Object WorkingSetSize -Descending)
if ($nodes.Count -eq 0) {
    Add-Line "실행 중인 node 프로세스 없음"
} else {
    $sum = 0
    foreach ($p in $nodes) {
        $mb = [int]($p.WorkingSetSize / 1MB); $sum += $mb
        Add-Line ("{0,7} {1,6} MB {2}" -f $p.ProcessId, $mb, (Hide-UserPath $p.CommandLine))
    }
    Add-Line ("합계: {0}개, {1} MB" -f $nodes.Count, $sum)
}

# 로그 저장 (UTF-8, BOM 없음)
if ($OutFile) {
    $full = [System.IO.Path]::GetFullPath($OutFile)
    [System.IO.File]::WriteAllLines($full, $lines, $utf8)
    Write-Output ("로그 저장: {0}" -f $full)
}
