#requires -Version 5.1
<#
.SYNOPSIS
  Windows-friendly installer for dre-skills (Claude Code, OpenAI Codex, generic SKILL.md agents).

.EXAMPLE
  .\install.ps1
  .\install.ps1 -Project C:\path\to\repo -Target all
  .\install.ps1 -Skill dre-verify -DryRun
  .\install.ps1 -Uninstall
#>
[CmdletBinding()]
param(
    [ValidateSet("all", "claude", "codex", "agents")]
    [string]$Target = "all",
    [string]$Dir = "",
    [string]$Project = "",
    [string]$Skill = "",
    [switch]$NoDeps,
    [switch]$Symlink,
    [switch]$Force,
    [switch]$Uninstall,
    [switch]$DryRun,
    [switch]$Help
)

$ErrorActionPreference = "Stop"

if ($Help) {
    Get-Help $MyInvocation.MyCommand.Path -Detailed
    exit 0
}

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$SkillsSrc = Join-Path $ScriptDir "skills"

$Dests = @()
if ($Dir) {
    $Dests += $Dir
} else {
    $BaseDir = if ($Project) { $Project } else { $env:USERPROFILE }
    if (-not $BaseDir) {
        $BaseDir = $HOME
    }
    switch ($Target) {
        "all" {
            $Dests += (Join-Path $BaseDir ".claude\skills")
            $Dests += (Join-Path $BaseDir ".codex\skills")
            $Dests += (Join-Path $BaseDir ".agents\skills")
        }
        "claude" { $Dests += (Join-Path $BaseDir ".claude\skills") }
        "codex"  { $Dests += (Join-Path $BaseDir ".codex\skills") }
        "agents" { $Dests += (Join-Path $BaseDir ".agents\skills") }
    }
}

$Skills = @()
if ($Skill) {
    $Candidate = Join-Path $SkillsSrc $Skill
    if (-not (Test-Path (Join-Path $Candidate "SKILL.md"))) {
        throw "Skill not found: $Skill"
    }
    if ($Skill -ne "dre" -and -not $NoDeps -and -not $Uninstall) {
        Write-Host "note: '$Skill' depends on sibling skill 'dre' for scripts/dre.py; installing 'dre' as well (use -NoDeps to skip)."
        $Skills += "dre"
    }
    $Skills += $Skill
} else {
    Get-ChildItem -Path $SkillsSrc -Directory | Sort-Object Name | ForEach-Object {
        if (Test-Path (Join-Path $_.FullName "SKILL.md")) {
            $Skills += $_.Name
        }
    }
}

if ($Skills.Count -eq 0) {
    throw "No skills found under $SkillsSrc"
}

foreach ($Dest in $Dests) {
    if ($Uninstall) {
        foreach ($S in $Skills) {
            $TargetPath = Join-Path $Dest $S
            if (Test-Path $TargetPath) {
                $Item = Get-Item -LiteralPath $TargetPath -Force
                $IsLink = ($Item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0
                if ($IsLink -or $Force) {
                    if ($DryRun) {
                        Write-Host "[dry-run] Remove-Item -Recurse -Force '$TargetPath'"
                    } else {
                        Remove-Item -LiteralPath $TargetPath -Recurse -Force
                        Write-Host "removed: $TargetPath"
                    }
                } else {
                    Write-Warning "skip non-symlink dir (use -Force to remove): $TargetPath"
                }
            } else {
                Write-Host "absent: $TargetPath"
            }
        }
        continue
    }

    if ($DryRun) {
        Write-Host "[dry-run] New-Item -ItemType Directory -Force '$Dest'"
    } else {
        New-Item -ItemType Directory -Path $Dest -Force | Out-Null
    }

    foreach ($S in $Skills) {
        $SrcPath = Join-Path $SkillsSrc $S
        $TargetPath = Join-Path $Dest $S
        if (Test-Path $TargetPath) {
            $Item = Get-Item -LiteralPath $TargetPath -Force
            $IsLink = ($Item.Attributes -band [System.IO.FileAttributes]::ReparsePoint) -ne 0
            if ($IsLink -or $Force) {
                if ($DryRun) {
                    Write-Host "[dry-run] Remove-Item -Recurse -Force '$TargetPath'"
                } else {
                    Remove-Item -LiteralPath $TargetPath -Recurse -Force
                }
            } else {
                throw "$TargetPath already exists (use -Force to replace)"
            }
        }

        if ($Symlink) {
            if ($DryRun) {
                Write-Host "[dry-run] New-Item -ItemType SymbolicLink -Path '$TargetPath' -Target '$SrcPath'"
                continue
            }
            try {
                New-Item -ItemType SymbolicLink -Path $TargetPath -Target $SrcPath | Out-Null
                Write-Host "linked: $TargetPath -> $SrcPath"
                continue
            } catch {
                Write-Warning "symlink creation failed (Developer Mode or Admin required); falling back to copy."
            }
        }

        if ($DryRun) {
            Write-Host "[dry-run] Copy-Item -Recurse '$SrcPath' '$TargetPath'"
        } else {
            Copy-Item -Path $SrcPath -Destination $TargetPath -Recurse
            Write-Host "copied: $TargetPath"
        }
    }
}

if (-not $Uninstall) {
    $PyCmd = Get-Command python -ErrorAction SilentlyContinue
    if (-not $PyCmd) {
        $PyCmd = Get-Command py -ErrorAction SilentlyContinue
    }
    if ($PyCmd) {
        $PyExe = $PyCmd.Name
        Write-Host "python detected: $PyExe (helper CLI requires Python 3.10+, stdlib only)"
    } else {
        $PyExe = "python"
        Write-Warning "Python not found; SKILL.md files work, helper script dre.py needs Python 3.10+."
    }
    Write-Host ""
    Write-Host "60-second first win (scan + starter .dre/ scaffold on any messy module):"
    Write-Host "  $PyExe `"$SkillsSrc\dre\scripts\dre.py`" quickstart .\path\to\messy-module"
    Write-Host "Or run the full before/after demo:"
    Write-Host "  $PyExe `"$ScriptDir\demo\run_demo.py`""
}
