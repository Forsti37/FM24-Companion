# Adds "FM24 Companion" (start + open the app window) and "FM24 Companion - stop" (stop the background server)
# to the current user's Start menu. Run once:  powershell -ExecutionPolicy Bypass -File scripts\install_app.ps1
# Remove with -Uninstall.
param([switch]$Uninstall)
$root = Split-Path -Parent $PSScriptRoot
$menu = Join-Path ([Environment]::GetFolderPath('Programs')) 'FM24 Companion'
if ($Uninstall) {
    Remove-Item -Recurse -Force $menu -ErrorAction SilentlyContinue
    Write-Output "removed $menu"
    exit 0
}
$pyw = Join-Path $root 'python\pythonw.exe'                 # the release ZIP brings its own Python
if (-not (Test-Path $pyw)) { $pyw = (Get-Command pythonw -ErrorAction SilentlyContinue).Source }
if (-not $pyw) {
    $py = (Get-Command python -ErrorAction Stop).Source
    $pyw = Join-Path (Split-Path $py) 'pythonw.exe'
}
if (-not (Test-Path $pyw)) { throw "pythonw.exe not found next to python.exe" }
New-Item -ItemType Directory -Force $menu | Out-Null
$icon = Join-Path $root 'fmcompanion\web\app.ico'
$sh = New-Object -ComObject WScript.Shell
foreach ($s in @(@{ Name = 'FM24 Companion'; Args = '-m fmcompanion.app'; Desc = 'Start the FM24 Companion' },
                 @{ Name = 'FM24 Companion - stop'; Args = '-m fmcompanion.app --stop'; Desc = 'Stop the FM24 Companion server' })) {
    $lnk = $sh.CreateShortcut((Join-Path $menu ($s.Name + '.lnk')))
    $lnk.TargetPath = $pyw
    $lnk.Arguments = $s.Args
    $lnk.WorkingDirectory = $root
    $lnk.IconLocation = "$icon,0"
    $lnk.Description = $s.Desc
    $lnk.Save()
}
Write-Output "Start menu: $menu (python: $pyw)"
