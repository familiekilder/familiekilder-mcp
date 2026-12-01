# Install familiekilder-mcp into .\familiekilder-mcp and open the local setup wizard.
# Usage: irm https://familiekilder.github.io/familiekilder-mcp/install.ps1 | iex

$script:familiekilderExitCode = 0

function Invoke-FamiliekilderInstall {
    param(
        [string[]]$SetupArgs = @()
    )

    # Pure ASCII source avoids mojibake when Windows PowerShell 5.1 reads UTF-8 without BOM.
    $ae = [char]0x00E6
    $oe = [char]0x00F8
    $aa = [char]0x00E5

    # Function scope: under iex these must not change the caller's preferences.
    $ErrorActionPreference = 'Stop'
    $ProgressPreference = 'SilentlyContinue'
    $targetName = 'familiekilder-mcp'
    $defaultArchiveUrl = 'https://github.com/familiekilder/familiekilder-mcp/archive/refs/heads/main.zip'
    $baseDir = (Get-Location).Path
    $targetDir = Join-Path $baseDir $targetName

    function Set-ExitAndFail([string]$Message) {
        [Console]::Error.WriteLine("familiekilder-mcp-oppsett: $Message")
        $script:familiekilderExitCode = 1
    }

    function Test-IsReparsePoint([string]$Path) {
        if (-not (Test-Path -LiteralPath $Path)) {
            return $false
        }
        $item = Get-Item -LiteralPath $Path -Force
        return [bool]($item.Attributes -band [IO.FileAttributes]::ReparsePoint)
    }

    function Test-Python311([string]$Executable) {
        if (-not $Executable) {
            return $false
        }
        if ($Executable -like '*\WindowsApps\python*.exe') {
            return $false
        }
        if (-not (Test-Path -LiteralPath $Executable -PathType Leaf)) {
            return $false
        }
        try {
            $global:LASTEXITCODE = $null
            & $Executable -I -c 'import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)' *> $null
            return ($LASTEXITCODE -eq 0)
        } catch {
            return $false
        }
    }

    function Find-PyLauncherCandidates {
        $candidates = New-Object System.Collections.Generic.List[string]
        $pyCmd = Get-Command py -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if (-not $pyCmd) {
            return @()
        }
        try {
            # `py -0p` only lists installed runtimes and never triggers Python Install Manager auto-install.
            $global:LASTEXITCODE = $null
            $lines = & $pyCmd.Source -0p 2>$null
            if ($LASTEXITCODE -ne 0 -or -not $lines) {
                return @()
            }
            $defaultCandidates = New-Object System.Collections.Generic.List[string]
            $otherCandidates = New-Object System.Collections.Generic.List[string]
            foreach ($line in $lines) {
                $text = [string]$line
                if ($text -match '^\s*-(?:V:)?3\.(\d+)\b[^\s]*\s+(\*\s+)?(.+?)\s*$') {
                    $minor = [int]$Matches[1]
                    $isDefault = [bool]$Matches[2]
                    $exePath = $Matches[3].Trim().Trim('"')
                    if ($minor -ge 11 -and (Test-Path -LiteralPath $exePath -PathType Leaf)) {
                        if ($isDefault) {
                            $defaultCandidates.Add($exePath)
                        } else {
                            $otherCandidates.Add($exePath)
                        }
                    }
                }
            }
            foreach ($item in $defaultCandidates) { $candidates.Add($item) }
            foreach ($item in $otherCandidates) { $candidates.Add($item) }
        } catch {
            return @()
        }
        return $candidates.ToArray()
    }

    function Find-Python {
        if ($env:FAMILIEKILDER_PYTHON) {
            if (Test-Python311 $env:FAMILIEKILDER_PYTHON) {
                return $env:FAMILIEKILDER_PYTHON
            }
            return $null
        }

        # The first Python 3.11+ that can create a venv wins. One without venv support is
        # returned only when no other is found, so the caller can say what is missing.
        $candidates = New-Object System.Collections.Generic.List[string]
        foreach ($exePath in (Find-PyLauncherCandidates)) {
            $candidates.Add($exePath)
        }
        foreach ($name in @('python3', 'python')) {
            $cmds = Get-Command $name -CommandType Application -All -ErrorAction SilentlyContinue
            foreach ($cmd in $cmds) {
                $candidates.Add($cmd.Source)
            }
        }

        $firstWithoutVenv = $null
        foreach ($candidate in $candidates) {
            if (Test-Python311 $candidate) {
                if (Test-VenvSupport $candidate) {
                    return $candidate
                }
                if (-not $firstWithoutVenv) {
                    $firstWithoutVenv = $candidate
                }
            }
        }
        return $firstWithoutVenv
    }

    function Write-MissingPython {
        [Console]::Error.WriteLine('familiekilder-mcp krever Python 3.11 eller nyere.')
        [Console]::Error.WriteLine("Installer Python 3.11+ fra https://www.python.org/downloads/windows/ og kj${oe}r kommandoen p${aa} nytt.")
        $script:familiekilderExitCode = 1
    }

    function Test-VenvSupport([string]$PythonExe) {
        try {
            $global:LASTEXITCODE = $null
            & $PythonExe -I -c 'import venv, ensurepip' *> $null
            return ($LASTEXITCODE -eq 0)
        } catch {
            return $false
        }
    }

    function Test-ExistingInstall([string]$PythonExe, [string]$Directory) {
        $scriptsDir = Join-Path $Directory 'scripts'
        $setupPy = Join-Path $scriptsDir 'setup.py'
        $pyproject = Join-Path $Directory 'pyproject.toml'
        if ((Test-IsReparsePoint $Directory) -or (Test-IsReparsePoint $scriptsDir) -or (Test-IsReparsePoint $setupPy) -or (Test-IsReparsePoint $pyproject)) {
            return $false
        }
        if (-not (Test-Path -LiteralPath $setupPy -PathType Leaf) -or -not (Test-Path -LiteralPath $pyproject -PathType Leaf)) {
            return $false
        }
        try {
            $global:LASTEXITCODE = $null
            # Single quotes inside Python avoid PowerShell 5.1 double-quote stripping.
            & $PythonExe -I -c "import pathlib, sys, tomllib; d = tomllib.loads(pathlib.Path(sys.argv[1]).read_text(encoding='utf-8')); raise SystemExit(0 if d.get('project', {}).get('name') == 'familiekilder-mcp' else 1)" $pyproject *> $null
            return ($LASTEXITCODE -eq 0)
        } catch {
            return $false
        }
    }

    function Confirm-ExistingInstall([string]$Directory) {
        if ($env:FAMILIEKILDER_REUSE_EXISTING -eq '1') {
            return $true
        }
        try {
            if ([Console]::IsInputRedirected) {
                return $false
            }
            $answer = Read-Host "Mappen $Directory finnes allerede. Starte oppsettet derfra? Svar j bare hvis du installerte den selv. [j/N]"
        } catch {
            return $false
        }
        return ([string]$answer).Trim() -match '^(j|ja)$'
    }

    if (Test-Path -LiteralPath $targetDir) {
        if (Test-IsReparsePoint $targetDir) {
            Set-ExitAndFail "$targetName kan ikke v${ae}re en symbolsk lenke."
            return
        }
        if (-not (Test-Path -LiteralPath $targetDir -PathType Container)) {
            Set-ExitAndFail "$targetName finnes allerede og er ikke en mappe. Kj${oe}r kommandoen fra en annen mappe."
            return
        }

        $scriptsDir = Join-Path $targetDir 'scripts'
        $setupScript = Join-Path $scriptsDir 'setup.py'
        $pyprojectFile = Join-Path $targetDir 'pyproject.toml'
        if ((Test-IsReparsePoint $scriptsDir) -or (Test-IsReparsePoint $setupScript) -or (Test-IsReparsePoint $pyprojectFile)) {
            Set-ExitAndFail "Mappen $targetName inneholder symbolske lenker og kan ikke brukes."
            return
        }
        if (-not (Test-Path -LiteralPath $setupScript -PathType Leaf) -or -not (Test-Path -LiteralPath $pyprojectFile -PathType Leaf)) {
            Set-ExitAndFail "Mappen $targetName finnes allerede, men ser ikke ut som en familiekilder-mcp-installasjon. Kj${oe}r kommandoen fra en annen mappe."
            return
        }

        # Validate with a Python from the system, never with one from the folder itself:
        # the folder may come from someone else, and its code runs only after a yes.
        $pythonExe = Find-Python
        if (-not $pythonExe) {
            Write-MissingPython
            return
        }
        if (-not (Test-ExistingInstall $pythonExe $targetDir)) {
            Set-ExitAndFail "Mappen $targetName finnes allerede, men ser ikke ut som en familiekilder-mcp-installasjon. Kj${oe}r kommandoen fra en annen mappe."
            return
        }
        if (-not (Confirm-ExistingInstall $targetDir)) {
            Set-ExitAndFail "Bruker ikke den eksisterende mappen $targetName. Svar j for ${aa} starte den, eller kj${oe}r kommandoen fra en annen mappe for en ny installasjon. Uten terminal: sett FAMILIEKILDER_REUSE_EXISTING=1."
            return
        }

        $privateDir = Join-Path $targetDir '.private'
        $venvDir = Join-Path $privateDir 'venv'
        $venvScripts = Join-Path $venvDir 'Scripts'
        $venvPython = Join-Path $venvScripts 'python.exe'
        if ((-not (Test-IsReparsePoint $privateDir)) -and (-not (Test-IsReparsePoint $venvDir)) -and (-not (Test-IsReparsePoint $venvScripts)) -and (-not (Test-IsReparsePoint $venvPython)) -and (Test-Path -LiteralPath $venvPython -PathType Leaf)) {
            $global:LASTEXITCODE = $null
            & $venvPython -I -c 'import familiekilder.source_cli' *> $null
            if ($LASTEXITCODE -eq 0) {
                Write-Host "Starter eksisterende oppsett i $targetDir ..."
                $global:LASTEXITCODE = $null
                & $venvPython -I -m familiekilder setup @SetupArgs
                $script:familiekilderExitCode = if ($null -eq $LASTEXITCODE) { 0 } else { [int]$LASTEXITCODE }
                return
            }
        }

        if (-not (Test-VenvSupport $pythonExe)) {
            Set-ExitAndFail "Python mangler st${oe}tte for virtuelle milj${oe}er (venv/ensurepip)."
            return
        }

        Write-Host "Fullf${oe}rer oppsett i $targetDir ..."
        $global:LASTEXITCODE = $null
        & $pythonExe -I $setupScript @SetupArgs
        $script:familiekilderExitCode = if ($null -eq $LASTEXITCODE) { 0 } else { [int]$LASTEXITCODE }
        return
    }

    $pythonExe = Find-Python
    if (-not $pythonExe) {
        Write-MissingPython
        return
    }
    if (-not (Test-VenvSupport $pythonExe)) {
        Set-ExitAndFail "Python mangler st${oe}tte for virtuelle milj${oe}er (venv/ensurepip)."
        return
    }

    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
    } catch {
        # PowerShell Core manages TLS protocols automatically.
    }

    $archiveUrl = if ($env:FAMILIEKILDER_ARCHIVE_URL) { $env:FAMILIEKILDER_ARCHIVE_URL } else { $defaultArchiveUrl }
    $stageName = ".familiekilder-install-$([guid]::NewGuid().ToString('N'))"
    $stageDir = Join-Path $baseDir $stageName
    $zipFile = Join-Path $stageDir 'source.zip'
    $extractedRoot = Join-Path $stageDir 'root'

    try {
        New-Item -ItemType Directory -Path $stageDir | Out-Null
        Write-Host "Laster ned familiekilder-mcp til $targetDir ..."
        try {
            Invoke-WebRequest -UseBasicParsing -Uri $archiveUrl -OutFile $zipFile
        } catch {
            Set-ExitAndFail 'Kunne ikke laste ned kildekoden.'
            return
        }

        $extractCode = @'
from pathlib import Path, PurePosixPath
import os
import sys
import zipfile

archive_path = Path(sys.argv[1])
root_dir = Path(sys.argv[2]).resolve()
target_dir = Path(sys.argv[3])
root_dir.mkdir(parents=True, exist_ok=True)

top_levels = set()
entries = []
with zipfile.ZipFile(archive_path, "r") as archive:
    for info in archive.infolist():
        if info.filename.startswith("/") or "\\" in info.filename:
            raise SystemExit(f"Ugyldig sti i arkivet: {info.filename}")
        raw_name = info.filename
        while raw_name.startswith("./"):
            raw_name = raw_name[2:]
        if not raw_name or raw_name == ".":
            continue
        posix_path = PurePosixPath(raw_name)
        if posix_path.is_absolute() or ".." in posix_path.parts or not posix_path.parts:
            raise SystemExit(f"Ugyldig sti i arkivet: {info.filename}")
        mode = (info.external_attr >> 16) & 0o170000
        if mode == 0o120000:
            raise SystemExit(f"Symbolske lenker i arkivet stottes ikke: {info.filename}")
        top_levels.add(posix_path.parts[0])
        entries.append((info, posix_path.parts[1:]))

    if len(top_levels) != 1:
        raise SystemExit("Arkivet har ikke en samlet rotmappe.")

    for info, relative_parts in entries:
        if not relative_parts:
            continue
        target = (root_dir / Path(*relative_parts)).resolve()
        if not target.is_relative_to(root_dir):
            raise SystemExit(f"Sti utenfor malmappen: {info.filename}")
        if info.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info, "r") as source, target.open("wb") as handle:
                while True:
                    chunk = source.read(65536)
                    if not chunk:
                        break
                    handle.write(chunk)

if not (root_dir / "scripts" / "setup.py").is_file():
    raise SystemExit("Arkivet mangler scripts/setup.py.")

try:
    # On Windows os.rename uses MoveFileExW without MOVEFILE_REPLACE_EXISTING,
    # so it fails atomically if target_dir already exists in any form.
    os.rename(root_dir, target_dir)
except FileExistsError:
    raise SystemExit("Malmappen familiekilder-mcp ble opprettet underveis. Prov igjen.")
except OSError as exc:
    raise SystemExit(f"Kunne ikke flytte filene til {target_dir}: {exc.strerror or exc}")
'@
        $extractScript = Join-Path $stageDir 'extract.py'
        [IO.File]::WriteAllText($extractScript, $extractCode, [Text.UTF8Encoding]::new($false))
        $global:LASTEXITCODE = $null
        & $pythonExe -I $extractScript $zipFile $extractedRoot $targetDir
        if ($LASTEXITCODE -ne 0) {
            Set-ExitAndFail 'Kunne ikke pakke ut eller plassere kildekoden.'
            return
        }
    } finally {
        if (Test-Path -LiteralPath $stageDir) {
            Remove-Item -LiteralPath $stageDir -Recurse -Force -ErrorAction SilentlyContinue
        }
    }

    $setupScript = Join-Path $targetDir 'scripts\setup.py'
    $global:LASTEXITCODE = $null
    & $pythonExe -I $setupScript @SetupArgs
    $script:familiekilderExitCode = if ($null -eq $LASTEXITCODE) { 0 } else { [int]$LASTEXITCODE }
}

Invoke-FamiliekilderInstall -SetupArgs $args
if ($MyInvocation.MyCommand.Path) {
    exit $script:familiekilderExitCode
}
if ($script:familiekilderExitCode -ne 0) {
    # Under iex, exit would close the caller's window. A thrown error leaves the window
    # open, sets $? to false and stops a chain such as `irm ... | iex; next-command`.
    $global:LASTEXITCODE = $script:familiekilderExitCode
    throw "familiekilder-mcp-oppsett avsluttet med kode $($script:familiekilderExitCode)."
}
