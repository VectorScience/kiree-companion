function Test-InstallRollback {
    $folder = Join-Path $env:TEMP ("Companion-" + [guid]::NewGuid())
    $old = Join-Path $folder "old.txt"
    $new = Join-Path $folder "new.txt"
    foreach ($upgrade in @($false,$true)) {
        if ($upgrade) {
            [IO.Directory]::CreateDirectory($folder) | Out-Null
            [IO.File]::WriteAllText($old,"original")
        }
        try {
            Invoke-InstallTransaction $folder @($old,$new) {
                [IO.Directory]::CreateDirectory($folder) | Out-Null
                [IO.File]::WriteAllText($old,"modified")
                [IO.File]::WriteAllText($new,"created")
                throw "simulated failure"
            }
            throw "Expected rollback"
        } catch {
            if ($_.Exception.Message -ne "simulated failure") { throw }
        }
        if ((Test-Path -LiteralPath $new) -or ((Test-Path -LiteralPath $folder) -ne $upgrade)) {
            throw "Unexpected installation residue"
        }
        if ($upgrade) {
            if ([IO.File]::ReadAllText($old) -ne "original") { throw "Upgrade rollback failed" }
            Remove-Item -LiteralPath $old
            [IO.Directory]::Delete($folder)
        }
    }
    Write-Host "Fresh install and upgrade rollback OK"
}
Test-InstallRollback
