# Contributing

**English** · [简体中文](CONTRIBUTING.zh-CN.md)

Use a Windows x64 checkout with full Python and the .NET Framework compiler. Run `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\setup.ps1 -Action test` from the repository root. The offline suite runs without Kiree and isolates profile writes in temporary directories.

Add a regression test for each fix. Use synthetic fixtures and mock the local agent. Keep custom routing intact, honor manual disconnects, and avoid logging credentials. Run live checks only on your own test machine. Never attach raw logs or profiles.

Update English and Chinese documentation together. In your pull request, describe the change, tests, and remaining limitations. Use a GitHub noreply email for commits. Contributions are distributed under the [MIT License](LICENSE).
