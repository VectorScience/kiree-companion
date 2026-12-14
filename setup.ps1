param(
    [ValidateSet('install','uninstall','test')] [string]$Action='install',
    [string]$KireePath, [string]$Python
)
$ErrorActionPreference='Stop'
$dir=Join-Path $env:LOCALAPPDATA 'KireeCompanion'
$link=Join-Path ([Environment]::GetFolderPath('Programs')) 'Kiree Companion.lnk'
$compiler=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
$src=Join-Path $PSScriptRoot 'src'
$marker=Join-Path $dir 'companion.installed'
$target=Join-Path $dir 'KireeTray.exe'
function Check-Exit {
    if ($LASTEXITCODE -ne 0) { throw "Command failed ($LASTEXITCODE)" }
}
function Compile-Tray([string]$output,[switch]$TestMode) {
    $flags=@('/nologo','/utf8output','/codepage:65001','/r:System.Web.Extensions.dll',"/out:$output",(Join-Path $src 'KireeTray.cs'))
    if ($TestMode) { $flags+=@('/main:Test',(Join-Path $PSScriptRoot 'tests\TrayTests.cs')) }
    else { $flags=@("/target:winexe")+$flags }
    & $compiler @flags
    Check-Exit
}
function Invoke-InstallTransaction([string]$folder, [string[]]$paths, [scriptblock]$install) {
    $existing = Test-Path -LiteralPath $folder
    $saved = @{}
    foreach ($path in $paths) {
        if (Test-Path -LiteralPath $path -PathType Leaf) {
            $saved[$path] = [IO.File]::ReadAllBytes($path)
        }
    }
    try { & $install }
    catch {
        $failure = $_
        foreach ($path in $paths) {
            if ($saved.ContainsKey($path)) {
                [IO.File]::WriteAllBytes($path,$saved[$path])
            } elseif (Test-Path -LiteralPath $path -PathType Leaf) {
                Remove-Item -LiteralPath $path
            }
        }
        if (!$existing -and (Test-Path -LiteralPath $folder) -and !(Get-ChildItem -LiteralPath $folder -Force)) {
            [IO.Directory]::Delete($folder)
        }
        throw $failure
    }
}
if ($Action -ne 'test') {
    if (Get-Process -Name kiree,KireeTray,kiree-xray -ErrorAction SilentlyContinue) {
        throw 'Disconnect and exit Kiree and any old tray helper first.'
    }
    if ((Test-Path $dir) -and !(Test-Path $marker)) { throw "Unmanaged directory: $dir" }
    $shell=New-Object -ComObject WScript.Shell
    if ((Test-Path $link) -and $shell.CreateShortcut($link).TargetPath -ne $target) {throw 'Shortcut already in use.'}
}
if ($Action -eq 'uninstall') {
    if (!(Test-Path $marker)) {return}
    if ((Test-Path "$dir\dns-managed") -or (Test-Path "$dir\pool-managed") -or (Test-Path "$dir\route-managed")) {
        $pyw=Get-Content "$dir\python.path" -Encoding UTF8 -Raw
        $py=Join-Path (Split-Path $pyw.Trim()) 'python.exe'
        & $py -I "$dir\kiree_doh.py" undo
        Check-Exit
    }
    if (Test-Path $link) {Remove-Item -LiteralPath $link}
    foreach ($file in 'KireeTray.exe','Kiree-Direct.cmd','kiree_doh.py','python.path','kiree.path','DoH.log','DoH.previous.log','dns-managed','pool-managed','route-managed','companion.installed') {
        $path=Join-Path $dir $file
        if (Test-Path -LiteralPath $path -PathType Leaf) { Remove-Item -LiteralPath $path }
    }
    if (!(Get-ChildItem -Force $dir)) {Remove-Item -LiteralPath $dir}
    Write-Host 'Removed. Start the original Kiree to regenerate its runtime config.'
    return
}
if (!$Python) {
    if (Get-Command py.exe -ErrorAction SilentlyContinue) {
        $Python=& py.exe -3 -I -c 'import sys;print(sys.executable)'
    } else { $Python=(Get-Command python.exe).Source }
}
$pyw=& $Python -I -c "import sys,pathlib;p=pathlib.Path(sys.executable).with_name('pythonw.exe');sys.exit(1) if sys.version_info<(3,9) or sys.maxsize<=2**32 else print(p if p.is_file() else pathlib.Path(sys.prefix,'pythonw.exe'))"
Check-Exit
if (!$pyw -or !(Test-Path -LiteralPath $pyw)) {throw 'Install 64-bit Python 3.9+ with pythonw.exe.'}
if ($Action -eq 'test') {
    . "$PSScriptRoot\tests\InstallTests.ps1"
    $file=Join-Path $env:TEMP ("KireeTests-"+[guid]::NewGuid()+'.exe')
    try {
        Compile-Tray $file -TestMode
        & $file
        Check-Exit
        & $Python -I -m unittest discover -s "$PSScriptRoot\tests"
        Check-Exit
    } finally {if(Test-Path $file){Remove-Item -LiteralPath $file}}
    return
}
if (!$KireePath) {
    $KireePath=@("$env:ProgramFiles\Kiree\kiree.exe","$env:LOCALAPPDATA\Programs\Kiree\kiree.exe","$env:LOCALAPPDATA\Kiree\kiree.exe") |
        Where-Object {Test-Path -LiteralPath $_} | Select-Object -First 1
}
if (!$KireePath -or !(Test-Path -LiteralPath $KireePath -PathType Leaf) -or (Split-Path $KireePath -Leaf) -ne 'kiree.exe') {
    throw 'Install Kiree first or pass -KireePath "D:\Apps\Kiree\kiree.exe".'
}
$files = @($marker,$target,"$dir\Kiree-Direct.cmd","$dir\kiree_doh.py","$dir\python.path","$dir\kiree.path",$link)
Invoke-InstallTransaction $dir $files {
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    Set-Content $marker '1' -Encoding ASCII
    Compile-Tray $target
    Copy-Item "$src\Kiree-Direct.cmd","$src\kiree_doh.py" -Destination $dir -Force
    Set-Content "$dir\python.path" $pyw -Encoding UTF8
    Set-Content "$dir\kiree.path" (Get-Item -LiteralPath $KireePath).FullName -Encoding UTF8
    $shortcut=$shell.CreateShortcut($link)
    $shortcut.TargetPath=$target
    $shortcut.WorkingDirectory=$dir
    $shortcut.IconLocation="$KireePath,0"
    $shortcut.Save()
    if ($shell.CreateShortcut($link).TargetPath -ne $target) {throw 'Shortcut verification failed'}
}
Write-Host 'Installed. Search for Kiree Companion in Start.'
