param(
    [string]$SourceRoot = (Split-Path -Parent $PSScriptRoot)
)

$ErrorActionPreference = 'Stop'

Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

[System.Windows.Forms.Application]::EnableVisualStyles()

$SourceRoot = $SourceRoot.TrimEnd('\', '/')
$DefaultInstallDir = Join-Path $env:LOCALAPPDATA 'SOULKILLER'
$DefaultMusicDir = [Environment]::GetFolderPath('MyMusic')
if ([string]::IsNullOrWhiteSpace($DefaultMusicDir)) {
    $DefaultMusicDir = Join-Path $env:USERPROFILE 'Music'
}

# Colors — Arasaka Netrunner Dark Palette
$C_BG       = [System.Drawing.Color]::FromArgb(10, 11, 14)
$C_PANEL    = [System.Drawing.Color]::FromArgb(18, 21, 28)
$C_INPUT    = [System.Drawing.Color]::FromArgb(24, 28, 37)
$C_CRIMSON  = [System.Drawing.Color]::FromArgb(255, 42, 75)
$C_CYAN     = [System.Drawing.Color]::FromArgb(0, 240, 255)
$C_TEXT     = [System.Drawing.Color]::FromArgb(236, 240, 246)
$C_MUTED    = [System.Drawing.Color]::FromArgb(148, 160, 180)
$C_BORDER   = [System.Drawing.Color]::FromArgb(48, 56, 72)

$form = New-Object System.Windows.Forms.Form
$form.Text = 'SOULKILLER // INSTALLATION WIZARD'
$form.Size = New-Object System.Drawing.Size(640, 520)
$form.StartPosition = 'CenterScreen'
$form.FormBorderStyle = 'FixedDialog'
$form.MaximizeBox = $false
$form.BackColor = $C_BG
$form.ForeColor = $C_TEXT
$form.Font = New-Object System.Drawing.Font('Segoe UI', 9.5)

$iconPath = Join-Path $SourceRoot 'assets\soulkiller_relic.ico'
if (Test-Path $iconPath) {
    $form.Icon = New-Object System.Drawing.Icon($iconPath)
}

# Header Banner
$header = New-Object System.Windows.Forms.Panel
$header.Location = New-Object System.Drawing.Point(0, 0)
$header.Size = New-Object System.Drawing.Size(640, 68)
$header.BackColor = $C_PANEL
$form.Controls.Add($header)

$accentBar = New-Object System.Windows.Forms.Panel
$accentBar.Location = New-Object System.Drawing.Point(0, 65)
$accentBar.Size = New-Object System.Drawing.Size(640, 3)
$accentBar.BackColor = $C_CRIMSON
$header.Controls.Add($accentBar)

$lblTitle = New-Object System.Windows.Forms.Label
$lblTitle.Text = 'SOULKILLER // NEURAL AUDIO DECK'
$lblTitle.Location = New-Object System.Drawing.Point(20, 12)
$lblTitle.Size = New-Object System.Drawing.Size(580, 26)
$lblTitle.Font = New-Object System.Drawing.Font('Consolas', 14, [System.Drawing.FontStyle]::Bold)
$lblTitle.ForeColor = $C_CRIMSON
$header.Controls.Add($lblTitle)

$lblSub = New-Object System.Windows.Forms.Label
$lblSub.Text = 'One-Click Windows 10/11 Setup: Runtime, Virtual Environment & Relic Shortcuts'
$lblSub.Location = New-Object System.Drawing.Point(21, 39)
$lblSub.Size = New-Object System.Drawing.Size(580, 18)
$lblSub.Font = New-Object System.Drawing.Font('Segoe UI', 9)
$lblSub.ForeColor = $C_CYAN
$header.Controls.Add($lblSub)

# Install Directory Row
$lblInstall = New-Object System.Windows.Forms.Label
$lblInstall.Text = 'Install Directory'
$lblInstall.Location = New-Object System.Drawing.Point(22, 84)
$lblInstall.Size = New-Object System.Drawing.Size(260, 20)
$lblInstall.ForeColor = $C_TEXT
$form.Controls.Add($lblInstall)

$txtInstall = New-Object System.Windows.Forms.TextBox
$txtInstall.Text = $DefaultInstallDir
$txtInstall.Location = New-Object System.Drawing.Point(22, 106)
$txtInstall.Size = New-Object System.Drawing.Size(490, 25)
$txtInstall.BackColor = $C_INPUT
$txtInstall.ForeColor = $C_TEXT
$txtInstall.BorderStyle = 'FixedSingle'
$form.Controls.Add($txtInstall)

$btnBrowseInstall = New-Object System.Windows.Forms.Button
$btnBrowseInstall.Text = 'Browse...'
$btnBrowseInstall.Location = New-Object System.Drawing.Point(520, 105)
$btnBrowseInstall.Size = New-Object System.Drawing.Size(86, 26)
$btnBrowseInstall.FlatStyle = 'Flat'
$btnBrowseInstall.BackColor = $C_PANEL
$btnBrowseInstall.ForeColor = $C_CYAN
$btnBrowseInstall.FlatAppearance.BorderColor = $C_BORDER
$form.Controls.Add($btnBrowseInstall)

# Music Library Directory Row
$lblMusic = New-Object System.Windows.Forms.Label
$lblMusic.Text = 'Local Music Library Folder (DOWNLOAD_DIR)'
$lblMusic.Location = New-Object System.Drawing.Point(22, 142)
$lblMusic.Size = New-Object System.Drawing.Size(340, 20)
$lblMusic.ForeColor = $C_TEXT
$form.Controls.Add($lblMusic)

$txtMusic = New-Object System.Windows.Forms.TextBox
$txtMusic.Text = $DefaultMusicDir
$txtMusic.Location = New-Object System.Drawing.Point(22, 164)
$txtMusic.Size = New-Object System.Drawing.Size(490, 25)
$txtMusic.BackColor = $C_INPUT
$txtMusic.ForeColor = $C_TEXT
$txtMusic.BorderStyle = 'FixedSingle'
$form.Controls.Add($txtMusic)

$btnBrowseMusic = New-Object System.Windows.Forms.Button
$btnBrowseMusic.Text = 'Browse...'
$btnBrowseMusic.Location = New-Object System.Drawing.Point(520, 163)
$btnBrowseMusic.Size = New-Object System.Drawing.Size(86, 26)
$btnBrowseMusic.FlatStyle = 'Flat'
$btnBrowseMusic.BackColor = $C_PANEL
$btnBrowseMusic.ForeColor = $C_CYAN
$btnBrowseMusic.FlatAppearance.BorderColor = $C_BORDER
$form.Controls.Add($btnBrowseMusic)

# Options
$chkShortcuts = New-Object System.Windows.Forms.CheckBox
$chkShortcuts.Text = 'Create Desktop & Start Menu shortcuts (with Relic icon)'
$chkShortcuts.Checked = $true
$chkShortcuts.Location = New-Object System.Drawing.Point(22, 198)
$chkShortcuts.Size = New-Object System.Drawing.Size(380, 22)
$chkShortcuts.ForeColor = $C_MUTED
$form.Controls.Add($chkShortcuts)

$chkLaunch = New-Object System.Windows.Forms.CheckBox
$chkLaunch.Text = 'Launch SOULKILLER when setup finishes'
$chkLaunch.Checked = $true
$chkLaunch.Location = New-Object System.Drawing.Point(22, 222)
$chkLaunch.Size = New-Object System.Drawing.Size(380, 22)
$chkLaunch.ForeColor = $C_MUTED
$form.Controls.Add($chkLaunch)

# Status + Progress
$lblStatus = New-Object System.Windows.Forms.Label
$lblStatus.Text = 'Ready to deploy SOULKILLER.'
$lblStatus.Location = New-Object System.Drawing.Point(22, 256)
$lblStatus.Size = New-Object System.Drawing.Size(584, 20)
$lblStatus.Font = New-Object System.Drawing.Font('Consolas', 9.5)
$lblStatus.ForeColor = $C_CYAN
$form.Controls.Add($lblStatus)

$progress = New-Object System.Windows.Forms.ProgressBar
$progress.Location = New-Object System.Drawing.Point(22, 280)
$progress.Size = New-Object System.Drawing.Size(584, 18)
$progress.Minimum = 0
$progress.Maximum = 100
$progress.Value = 0
$form.Controls.Add($progress)

$txtLog = New-Object System.Windows.Forms.TextBox
$txtLog.Location = New-Object System.Drawing.Point(22, 308)
$txtLog.Size = New-Object System.Drawing.Size(584, 122)
$txtLog.Multiline = $true
$txtLog.ReadOnly = $true
$txtLog.ScrollBars = 'Vertical'
$txtLog.BackColor = $C_PANEL
$txtLog.ForeColor = $C_TEXT
$txtLog.BorderStyle = 'FixedSingle'
$txtLog.Font = New-Object System.Drawing.Font('Consolas', 8.5)
$form.Controls.Add($txtLog)

# Buttons
$btnCancel = New-Object System.Windows.Forms.Button
$btnCancel.Text = 'Cancel'
$btnCancel.Location = New-Object System.Drawing.Point(412, 442)
$btnCancel.Size = New-Object System.Drawing.Size(90, 32)
$btnCancel.FlatStyle = 'Flat'
$btnCancel.BackColor = $C_PANEL
$btnCancel.ForeColor = $C_TEXT
$btnCancel.FlatAppearance.BorderColor = $C_BORDER
$form.Controls.Add($btnCancel)

$btnInstall = New-Object System.Windows.Forms.Button
$btnInstall.Text = 'INSTALL'
$btnInstall.Location = New-Object System.Drawing.Point(510, 442)
$btnInstall.Size = New-Object System.Drawing.Size(96, 32)
$btnInstall.FlatStyle = 'Flat'
$btnInstall.BackColor = $C_CRIMSON
$btnInstall.ForeColor = [System.Drawing.Color]::White
$btnInstall.Font = New-Object System.Drawing.Font('Consolas', 10, [System.Drawing.FontStyle]::Bold)
$btnInstall.FlatAppearance.BorderSize = 0
$form.Controls.Add($btnInstall)

function Write-WizardLog {
    param([string]$Message)
    $txtLog.AppendText("[$((Get-Date).ToString('HH:mm:ss'))] $Message`r`n")
    $txtLog.SelectionStart = $txtLog.TextLength
    $txtLog.ScrollToCaret()
    [System.Windows.Forms.Application]::DoEvents()
}

function Set-WizardStep {
    param([int]$Percent, [string]$StatusText)
    $progress.Value = [Math]::Min(100, [Math]::Max(0, $Percent))
    $lblStatus.Text = $StatusText
    Write-WizardLog $StatusText
}

function Select-FolderDialog {
    param([string]$Description, [string]$InitialPath)
    $dlg = New-Object System.Windows.Forms.FolderBrowserDialog
    $dlg.Description = $Description
    if (Test-Path $InitialPath) { $dlg.SelectedPath = $InitialPath }
    if ($dlg.ShowDialog() -eq [System.Windows.Forms.DialogResult]::OK) {
        return $dlg.SelectedPath
    }
    return $null
}

$btnBrowseInstall.Add_Click({
    $picked = Select-FolderDialog -Description 'Select SOULKILLER install folder' -InitialPath $txtInstall.Text
    if ($picked) { $txtInstall.Text = $picked }
})

$btnBrowseMusic.Add_Click({
    $picked = Select-FolderDialog -Description 'Select your local music library folder' -InitialPath $txtMusic.Text
    if ($picked) { $txtMusic.Text = $picked }
})

$script:IsInstalling = $false
$script:IsComplete = $false

$btnCancel.Add_Click({
    if (-not $script:IsInstalling) {
        $form.Close()
    }
})

function Invoke-LoggedProcess {
    param(
        [string]$FilePath,
        [string]$Arguments,
        [string]$WorkingDir,
        [int[]]$AllowedExitCodes = @(0)
    )
    $outFile = [System.IO.Path]::GetTempFileName()
    $errFile = [System.IO.Path]::GetTempFileName()
    try {
        $proc = Start-Process -FilePath $FilePath -ArgumentList $Arguments `
            -WorkingDirectory $WorkingDir -NoNewWindow -PassThru `
            -RedirectStandardOutput $outFile -RedirectStandardError $errFile
        while (-not $proc.HasExited) {
            [System.Windows.Forms.Application]::DoEvents()
            Start-Sleep -Milliseconds 100
        }
        $proc.WaitForExit()
        foreach ($f in @($outFile, $errFile)) {
            if (Test-Path $f) {
                $lines = Get-Content -Path $f -ErrorAction SilentlyContinue
                foreach ($line in ($lines | Select-Object -Last 8)) {
                    if (-not [string]::IsNullOrWhiteSpace($line)) {
                        Write-WizardLog "  $line"
                    }
                }
            }
        }
        if ($AllowedExitCodes -notcontains $proc.ExitCode) {
            throw "Command failed ($FilePath $Arguments) with exit code $($proc.ExitCode)."
        }
        return $proc.ExitCode
    }
    finally {
        Remove-Item $outFile, $errFile -Force -ErrorAction SilentlyContinue
    }
}

function Refresh-SessionPath {
    $machine = [Environment]::GetEnvironmentVariable('Path', 'Machine')
    $user = [Environment]::GetEnvironmentVariable('Path', 'User')
    $env:Path = "$user;$machine"
}

function Find-Python310Plus {
    $candidates = New-Object System.Collections.Generic.List[string]
    foreach ($cmd in @('python.exe', 'python3.exe')) {
        $found = Get-Command $cmd -ErrorAction SilentlyContinue
        if ($found) { $candidates.Add($found.Source) }
    }
    foreach ($base in @("$env:LocalAppData\Programs\Python", "$env:ProgramFiles\Python312", "$env:ProgramFiles\Python311", "$env:ProgramFiles\Python310")) {
        if (Test-Path $base) {
            Get-ChildItem -Path $base -Filter 'python.exe' -Recurse -Depth 2 -ErrorAction SilentlyContinue | ForEach-Object {
                $candidates.Add($_.FullName)
            }
        }
    }
    foreach ($exe in ($candidates | Select-Object -Unique)) {
        try {
            $verStr = & $exe -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
            if ($LASTEXITCODE -eq 0 -and $verStr) {
                $parts = $verStr.Trim().Split('.')
                if ([int]$parts[0] -eq 3 -and [int]$parts[1] -ge 10) {
                    return $exe
                }
            }
        }
        catch {}
    }
    return $null
}

function Find-Node18Plus {
    $candidates = @()
    $cmd = Get-Command 'node.exe' -ErrorAction SilentlyContinue
    if ($cmd) { $candidates += $cmd.Source }
    $std = Join-Path $env:ProgramFiles 'nodejs\node.exe'
    if (Test-Path $std) { $candidates += $std }
    foreach ($exe in ($candidates | Select-Object -Unique)) {
        try {
            $ver = & $exe -p "process.versions.node.split('.')[0]" 2>$null
            if ($LASTEXITCODE -eq 0 -and [int]$ver -ge 18) {
                return $exe
            }
        }
        catch {}
    }
    return $null
}

function New-Shortcut {
    param([string]$ShortcutPath, [string]$TargetPath, [string]$WorkingDir, [string]$IconFile)
    $parent = Split-Path -Parent $ShortcutPath
    if (-not (Test-Path $parent)) { New-Item -ItemType Directory -Path $parent -Force | Out-Null }
    $wsh = New-Object -ComObject WScript.Shell
    $sc = $wsh.CreateShortcut($ShortcutPath)
    $sc.TargetPath = $TargetPath
    $sc.WorkingDirectory = $WorkingDir
    $sc.WindowStyle = 7
    if ($IconFile -and (Test-Path $IconFile)) {
        $sc.IconLocation = "$IconFile,0"
    }
    $sc.Description = 'SOULKILLER Neural Audio Deck'
    $sc.Save()
}

$btnInstall.Add_Click({
    if ($script:IsComplete) {
        if ($chkLaunch.Checked) {
            $launcher = Join-Path $txtInstall.Text.Trim() 'Start_SOULKILLER.bat'
            if (Test-Path $launcher) {
                Start-Process -FilePath $launcher -WorkingDirectory $txtInstall.Text.Trim() -WindowStyle Minimized
            }
        }
        $form.Close()
        return
    }

    if ($script:IsInstalling) { return }
    $installDir = $txtInstall.Text.Trim().TrimEnd('\', '/')
    $musicDir = $txtMusic.Text.Trim().TrimEnd('\', '/')
    if ([string]::IsNullOrWhiteSpace($installDir) -or [string]::IsNullOrWhiteSpace($musicDir)) {
        [System.Windows.Forms.MessageBox]::Show('Please select both an install directory and a music library folder.', 'SOULKILLER Setup', 'OK', 'Warning') | Out-Null
        return
    }

    $script:IsInstalling = $true
    $btnInstall.Enabled = $false
    $btnCancel.Enabled = $false
    $txtInstall.Enabled = $false
    $txtMusic.Enabled = $false
    $btnBrowseInstall.Enabled = $false
    $btnBrowseMusic.Enabled = $false

    try {
        # 1. Stage application files
        Set-WizardStep -Percent 10 -StatusText "Preparing target directory: $installDir"
        if (-not (Test-Path $installDir)) { New-Item -ItemType Directory -Path $installDir -Force | Out-Null }
        if (-not (Test-Path $musicDir)) { New-Item -ItemType Directory -Path $musicDir -Force | Out-Null }

        $srcNorm = [System.IO.Path]::GetFullPath($SourceRoot).TrimEnd('\')
        $dstNorm = [System.IO.Path]::GetFullPath($installDir).TrimEnd('\')
        if ($srcNorm -ine $dstNorm) {
            Set-WizardStep -Percent 20 -StatusText 'Copying SOULKILLER application files...'
            $roboArgs = "`"$srcNorm`" `"$dstNorm`" /E /R:2 /W:1 /NFL /NDL /NJH /NJS /XD .git .venv node_modules data logs Output"
            Invoke-LoggedProcess -FilePath 'robocopy.exe' -Arguments $roboArgs -WorkingDir $srcNorm -AllowedExitCodes @(0,1,2,3,4,5,6,7) | Out-Null
            # Never carry local secrets if present in source
            Remove-Item (Join-Path $dstNorm '.env'), (Join-Path $dstNorm 'config.json') -Force -ErrorAction SilentlyContinue
        }

        # 2. Check / install Python 3.10+
        Set-WizardStep -Percent 32 -StatusText 'Checking Python 3.10+ runtime...'
        $pythonExe = Find-Python310Plus
        if (-not $pythonExe) {
            $winget = Get-Command 'winget.exe' -ErrorAction SilentlyContinue
            if (-not $winget) {
                throw 'Python 3.10+ is required and winget is unavailable. Install Python 3.12 from https://www.python.org/downloads/ and re-run setup.'
            }
            Set-WizardStep -Percent 38 -StatusText 'Installing Python 3.12 via winget...'
            Invoke-LoggedProcess -FilePath $winget.Source -Arguments 'install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements' -WorkingDir $dstNorm | Out-Null
            Refresh-SessionPath
            $pythonExe = Find-Python310Plus
            if (-not $pythonExe) {
                throw 'Python was installed, but python.exe was not detected yet. Please restart the installer.'
            }
        }
        Write-WizardLog "Using Python: $pythonExe"

        # 3. Create .venv and install Python dependencies
        $venvDir = Join-Path $dstNorm '.venv'
        $venvPy = Join-Path $venvDir 'Scripts\python.exe'
        if (-not (Test-Path $venvPy)) {
            Set-WizardStep -Percent 46 -StatusText 'Creating Python virtual environment (.venv)...'
            Invoke-LoggedProcess -FilePath $pythonExe -Arguments "-m venv `"$venvDir`"" -WorkingDir $dstNorm | Out-Null
        }

        Set-WizardStep -Percent 58 -StatusText 'Installing Python packages (PySide6, PyWebView, FastAPI)...'
        Invoke-LoggedProcess -FilePath $venvPy -Arguments '-m pip install --upgrade pip' -WorkingDir $dstNorm | Out-Null
        Invoke-LoggedProcess -FilePath $venvPy -Arguments '-m pip install -r requirements.txt' -WorkingDir $dstNorm | Out-Null

        # 4. Build frontend if dist/index.html is missing
        $distIndex = Join-Path $dstNorm 'frontend\dist\index.html'
        $frontendDir = Join-Path $dstNorm 'frontend'
        if (-not (Test-Path $distIndex) -and (Test-Path (Join-Path $frontendDir 'package.json'))) {
            Set-WizardStep -Percent 72 -StatusText 'Checking Node.js 18+ for Web UI build...'
            $nodeExe = Find-Node18Plus
            if (-not $nodeExe) {
                $winget = Get-Command 'winget.exe' -ErrorAction SilentlyContinue
                if (-not $winget) {
                    throw 'Node.js 18+ is required to build the frontend because frontend/dist is absent.'
                }
                Set-WizardStep -Percent 76 -StatusText 'Installing Node.js LTS via winget...'
                Invoke-LoggedProcess -FilePath $winget.Source -Arguments 'install -e --id OpenJS.NodeJS.LTS --accept-package-agreements --accept-source-agreements' -WorkingDir $dstNorm | Out-Null
                Refresh-SessionPath
                $nodeExe = Find-Node18Plus
                if (-not $nodeExe) { throw 'Node.js LTS installation succeeded, please reopen the installer.' }
            }
            $nodeBin = Split-Path -Parent $nodeExe
            $env:Path = "$nodeBin;$env:Path"
            Set-WizardStep -Percent 82 -StatusText 'Installing frontend dependencies & compiling UI bundle...'
            Invoke-LoggedProcess -FilePath 'cmd.exe' -Arguments '/c npm install && npm run build' -WorkingDir $frontendDir | Out-Null
        } else {
            Set-WizardStep -Percent 84 -StatusText 'Prebuilt frontend bundle found — skipping Node.js build.'
        }

        # 5. Write .env & config.json
        Set-WizardStep -Percent 90 -StatusText 'Writing .env and config.json...'
        $dataDir = Join-Path $dstNorm 'data'
        if (-not (Test-Path $dataDir)) { New-Item -ItemType Directory -Path $dataDir -Force | Out-Null }

        $envPath = Join-Path $dstNorm '.env'
        if (-not (Test-Path $envPath)) {
            $envContent = @(
                "DOWNLOAD_DIR=`"$musicDir`""
                'DATABASE_DIR="./data"'
                'WEB_GUI_LOCATION="./frontend/dist"'
                'HOST="127.0.0.1"'
                'DOWNTIFY_PORT="80"'
                'WEB_GUI=true'
                'CREATE_M3U=false'
                'ADD_LYRICS=false'
                'ORGANIZE_MUSIC_BY_PLAYLIST=true'
                'FILE_FORMAT="mp3"'
                'AUDIO_QUALITY=320'
                'SLSKD_URL="http://127.0.0.1:5030"'
                'SLSKD_API_KEY=""'
                'YTMUSIC_COOKIES_FILE=""'
                'SOUNDCLOUD_COOKIES_FILE=""'
            ) -join "`r`n"
            Set-Content -Path $envPath -Value $envContent -Encoding UTF8
        }

        $cfgPath = Join-Path $dstNorm 'config.json'
        if (-not (Test-Path $cfgPath)) {
            $cfgObj = [ordered]@{
                download_dir = $musicDir
                database_dir = './data'
                host = '127.0.0.1'
                port = 80
                hud_glass_opacity = 50
            }
            ($cfgObj | ConvertTo-Json -Depth 3) | Set-Content -Path $cfgPath -Encoding UTF8
        }

        # 6. Create shortcuts
        if ($chkShortcuts.Checked) {
            Set-WizardStep -Percent 96 -StatusText 'Creating Desktop & Start Menu shortcuts...'
            $launcherBat = Join-Path $dstNorm 'Start_SOULKILLER.bat'
            $targetIcon = Join-Path $dstNorm 'assets\soulkiller_relic.ico'
            $desktopLink = Join-Path ([Environment]::GetFolderPath('Desktop')) 'SOULKILLER.lnk'
            $startMenuLink = Join-Path ([Environment]::GetFolderPath('Programs')) 'SOULKILLER\SOULKILLER.lnk'
            New-Shortcut -ShortcutPath $desktopLink -TargetPath $launcherBat -WorkingDir $dstNorm -IconFile $targetIcon
            New-Shortcut -ShortcutPath $startMenuLink -TargetPath $launcherBat -WorkingDir $dstNorm -IconFile $targetIcon
        }

        Set-WizardStep -Percent 100 -StatusText 'SOULKILLER installation complete.'
        $script:IsComplete = $true
        $btnInstall.Text = 'FINISH'
        $btnInstall.BackColor = $C_CYAN
        $btnInstall.ForeColor = $C_BG
        $btnInstall.Enabled = $true
        $btnCancel.Text = 'Close'
        $btnCancel.Enabled = $true
    }
    catch {
        $errMsg = $_.Exception.Message
        Write-WizardLog "ERROR: $errMsg"
        $lblStatus.Text = "Setup failed: $errMsg"
        $lblStatus.ForeColor = $C_CRIMSON
        [System.Windows.Forms.MessageBox]::Show($errMsg, 'SOULKILLER Setup Error', 'OK', 'Error') | Out-Null
        $btnInstall.Enabled = $true
        $btnCancel.Enabled = $true
    }
    finally {
        $script:IsInstalling = $false
    }
})

[void]$form.ShowDialog()
