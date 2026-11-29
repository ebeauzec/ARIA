<#
.SYNOPSIS
    AutoTAM - Active IQ Risk Intelligence Advisor launcher (PowerShell)
.DESCRIPTION
    Runs start_dashboard.bat, which uses the Python that ships in runtime\win-x64 (nothing to install),
    or a Python on this PC (installed with winget when there is none), stops an older server on the port,
    starts server.py and opens the dashboard in the default browser.
.NOTES
    Usage:  .\Start-Dashboard.ps1
    Stop:   Press Ctrl+C or close this window
#>
Set-Location $PSScriptRoot
cmd /c "start_dashboard.bat"
