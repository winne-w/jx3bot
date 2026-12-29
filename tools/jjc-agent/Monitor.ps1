param([switch]$Once, [switch]$SelfTest, [switch]$LocalOps, [string]$Endpoint = $env:JJC_HEALTH_URL)
$ErrorActionPreference = 'Stop'
$labels = @{
    forbidden='上游拒绝访问，请核查权限'; expired='登录已过期'; paused='全局暂停'
    network_error='网络异常'; rate_limited='上游限流'; manual_required='待人工核实'
    ready='未暂停'; stale='心跳过期'; unconfigured='未配置'; online='在线'
    idle='空闲'; disabled='已禁用'; unknown='未知'; legacy='原有同步配置'
}
function Format-HealthSummary($Data) {
    if ($Data.accounts -isnot [array] -or !$labels.ContainsKey([string]$Data.global)) { throw 'Invalid state' }
    $lines = @("同步 $($labels[$Data.global])  ·  $([int]$Data.workers) 个 Worker 有心跳")
    $seen = @{}
    foreach ($row in $Data.accounts) {
        $id = $row.account
        if ($id -isnot [string] -or $id -notmatch '\A[0-9]{2,32}\z' -or $seen.ContainsKey($id) -or !$labels.ContainsKey([string]$row.status)) { throw 'Invalid account' }
        $seen[$id] = $true
        $lines += "推栏$id  $($labels[$row.status])"
    }
    $lines -join [Environment]::NewLine
}
function Read-JjcHealth {
    if ($Endpoint -and !$LocalOps) {
        if (([Uri]$Endpoint).Scheme -ne 'https' -or !$env:JJC_HEALTH_KEY) { throw 'HTTPS configuration required' }
        $headers = @{Authorization = "Bearer $env:JJC_HEALTH_KEY"}
        $reply = Invoke-RestMethod -Method Post -Uri ($Endpoint.TrimEnd('/')+'/heartbeat') -Headers $headers -TimeoutSec 10 -MaximumRedirection 0
        return $reply.data
    }
    if (!$Once -and !$LocalOps) { throw 'HTTPS configuration required for background mode' }
    $reply = & wsl.exe -d Ubuntu -- timeout 20 bash -ic "aliyun 'docker exec -w /app jx3bot python -m scripts.jjc_health --heartbeat'" 2>$null
    if ($LASTEXITCODE -ne 0) { throw 'Service unavailable' }
    return ($reply | Select-Object -Last 1 | ConvertFrom-Json)
}
if ($SelfTest) {
    foreach ($n in 0..5) {
        $rows = @(for ($i=1; $i -le $n; $i++) { @{account=('{0:D2}' -f $i);status='unconfigured'} })
        $text = Format-HealthSummary @{global='ready';workers=4;accounts=$rows}
        if (($text -split [Environment]::NewLine).Count -ne ($n+1)) { throw 'Unexpected count' }
    }
    $text = Format-HealthSummary @{global='forbidden';workers=4;accounts=$rows}
    if ($text -notmatch '拒绝访问' -or $text -match '过期') { throw 'Misclassified' }
    $rows[1].account='01'
    try { Format-HealthSummary @{global='ready';workers=4;accounts=$rows} } catch { return 'OK' }
    throw 'Duplicate binding accepted'
}
if ($Once) { return Format-HealthSummary (Read-JjcHealth) }
if (!$LocalOps -and (!$Endpoint -or !$env:JJC_HEALTH_KEY)) { throw '请配置 JJC_HEALTH_URL 和 JJC_HEALTH_KEY' }
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
$tray = New-Object System.Windows.Forms.NotifyIcon
$tray.Icon = [Drawing.SystemIcons]::Information
$tray.Text = 'JX3Bot 竞技同步'
$menu = New-Object System.Windows.Forms.ContextMenuStrip
$summary = $menu.Items.Add('正在连接')
$summary.Enabled = $false
function Sync-JjcMenu($rows) {
    while ($menu.Items.Count -gt 2) {
        $old = $menu.Items[1]
        $menu.Items.RemoveAt(1)
        $old.Dispose()
    }
    foreach ($row in $rows) {
        $id = $row.account
        $item = [System.Windows.Forms.ToolStripMenuItem]::new("打开推栏$id")
        $menu.Items.Insert($menu.Items.Count - 1, $item)
        $item.Tag = Join-Path $PSScriptRoot "MuMu-$id.lnk"
        $item.Enabled = $row.status -ne 'disabled' -and (Test-Path -LiteralPath $item.Tag -PathType Leaf)
        $item.add_Click({
            param($sender,$eventArgs)
            if (Test-Path -LiteralPath $sender.Tag -PathType Leaf) { Start-Process -FilePath $sender.Tag -WindowStyle Normal }
        })
    }
}
$menu.Items.Add('退出').add_Click({[Windows.Forms.Application]::ExitThread()})
$tray.ContextMenuStrip = $menu
$timer = New-Object System.Windows.Forms.Timer
$timer.Interval = 500
$script:nextCheck = [DateTime]::MinValue
$script:pending = $null
function Update-JjcTray {
    if (!$script:pending) {
        if ([DateTime]::UtcNow -lt $script:nextCheck) { return }
        $script:nextCheck = [DateTime]::UtcNow.AddSeconds(30)
        $script:reader = [PowerShell]::Create()
        $null = $script:reader.AddScript('param($Endpoint,$LocalOps) $ErrorActionPreference="Stop"; ' + ${function:Read-JjcHealth}.ToString()).AddArgument($Endpoint).AddArgument([bool]$LocalOps)
        $script:pending = $script:reader.BeginInvoke()
        return
    }
    if (!$script:pending.IsCompleted) { return }
    try {
        $result = $script:reader.EndInvoke($script:pending)
        $value = Format-HealthSummary $result[0]
        if ($summary.Text -ne $value) { Sync-JjcMenu $result[0].accounts }
    } catch {
        Sync-JjcMenu @()
        $value = '监控连接失败，账号状态未知'
    }
    finally {
        $script:reader.Dispose()
        $script:pending = $null
    }
    if ($summary.Text -ne $value) {
        $summary.Text = $value
        $tray.ShowBalloonTip(6000,'竞技同步状态',$value,[Windows.Forms.ToolTipIcon]::Info)
    }
}
$timer.add_Tick({ Update-JjcTray })
try {
    $tray.Visible = $true
    Update-JjcTray
    $timer.Start()
    [Windows.Forms.Application]::Run()
} finally {
    if ($script:pending) { $script:reader.Dispose() }
    $timer.Dispose()
    $tray.Dispose()
    $menu.Dispose()
}
