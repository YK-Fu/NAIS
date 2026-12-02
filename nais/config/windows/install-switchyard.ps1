param(
    [Parameter(Mandatory=$true)][string]$SwitchyardVersion,
    [Parameter(Mandatory=$true)][string]$RustVersion
)

$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12

function Invoke-Native([string]$Executable, [string[]]$CommandArguments) {
    & $Executable @CommandArguments
    if ($LASTEXITCODE -ne 0) {
        throw "$Executable failed with exit code $LASTEXITCODE."
    }
}

function Get-VisualCpp([string]$LibraryArchitecture) {
    $vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
    if (-not (Test-Path -LiteralPath $vswhere)) { return $null }
    $component = 'Microsoft.VisualStudio.Component.VC.Tools.x86.x64'
    if ($LibraryArchitecture -eq 'arm64') { $component = 'Microsoft.VisualStudio.Component.VC.Tools.ARM64' }
    $installation = & $vswhere -latest -products '*' -requires $component -property installationPath
    $sdkRoot = Get-ItemPropertyValue 'HKLM:\SOFTWARE\Microsoft\Windows Kits\Installed Roots' -Name KitsRoot10 -ErrorAction SilentlyContinue
    if (-not $installation -or -not $sdkRoot) { return $null }
    $libraries = Get-ChildItem (Join-Path $sdkRoot 'Lib') -Directory -ErrorAction SilentlyContinue
    foreach ($library in $libraries) {
        if ((Test-Path (Join-Path $library.FullName "um\$LibraryArchitecture\kernel32.lib")) -and
            (Test-Path (Join-Path $library.FullName "ucrt\$LibraryArchitecture\ucrt.lib"))) {
            return $installation
        }
    }
    return $null
}

function Install-Switchyard([string]$SwitchyardVersion, [string]$RustVersion) {
    $architecture = [Runtime.InteropServices.RuntimeInformation]::OSArchitecture.ToString()
    switch ($architecture) {
        'X64' { $targetTriple = 'x86_64-pc-windows-msvc'; $libraryArchitecture = 'x64' }
        'Arm64' { $targetTriple = 'aarch64-pc-windows-msvc'; $libraryArchitecture = 'arm64' }
        default { throw "Automatic Switchyard setup does not support Windows architecture $architecture." }
    }
    $workDirectory = Join-Path ([IO.Path]::GetTempPath()) ('nais-switchyard-' + [guid]::NewGuid().ToString('N'))
    New-Item -ItemType Directory -Path $workDirectory | Out-Null
    try {
        if (-not (Get-VisualCpp $libraryArchitecture)) {
            Write-Host 'Installing Microsoft C++ Build Tools and Windows SDK. Windows may request administrator approval.'
            $vswhere = Join-Path ${env:ProgramFiles(x86)} 'Microsoft Visual Studio\Installer\vswhere.exe'
            $existing = $null
            if (Test-Path -LiteralPath $vswhere) {
                $existing = & $vswhere -latest -products Microsoft.VisualStudio.Product.BuildTools -property installationPath
            }
            $arguments = @('--passive', '--norestart', '--add', 'Microsoft.VisualStudio.Workload.VCTools', '--includeRecommended')
            if ($libraryArchitecture -eq 'arm64') {
                $arguments += @('--add', 'Microsoft.VisualStudio.Component.VC.Tools.ARM64')
            }
            if ($existing) {
                $installer = Join-Path (Split-Path $vswhere) 'setup.exe'
                $arguments = @('modify', '--installPath', ('"' + $existing + '"')) + $arguments
            } else {
                $installer = Join-Path $workDirectory 'vs_BuildTools.exe'
                Invoke-WebRequest 'https://aka.ms/vs/17/release/vs_BuildTools.exe' -UserAgent 'NAIS/0.1' -UseBasicParsing -OutFile $installer
                $arguments += '--wait'
            }
            $signature = Get-AuthenticodeSignature -FilePath $installer
            if ($signature.Status -ne 'Valid' -or $signature.SignerCertificate.Subject -notmatch 'O=Microsoft Corporation') {
                throw 'Microsoft Build Tools installer signature verification failed.'
            }
            $installation = Start-Process -FilePath $installer -ArgumentList $arguments -Verb RunAs -PassThru -Wait
            if ($installation.ExitCode -notin @(0, 3010)) {
                throw "Microsoft Build Tools installation failed or was cancelled (exit $($installation.ExitCode))."
            }
            if (-not (Get-VisualCpp $libraryArchitecture)) {
                throw 'C++ Build Tools/Windows SDK are not ready. If Windows requested a restart, restart and rerun NAIS.'
            }
        } else {
            Write-Host 'Using existing Microsoft C++ Build Tools and Windows SDK.'
        }
    
        $cargoDirectory = if ($env:CARGO_HOME) { $env:CARGO_HOME } else { Join-Path $env:USERPROFILE '.cargo' }
        $rustup = Join-Path $cargoDirectory 'bin\rustup.exe'
        if (-not (Test-Path -LiteralPath $rustup)) {
            $found = Get-Command rustup.exe -CommandType Application -ErrorAction SilentlyContinue
            if ($found) { $rustup = $found.Source }
        }
        $toolchain = "$RustVersion-$targetTriple"
        if (-not (Test-Path -LiteralPath $rustup)) {
            Write-Host "Installing Rust $RustVersion and Cargo for Switchyard."
            $bootstrapper = Join-Path $workDirectory 'rustup-init.exe'
            $url = "https://static.rust-lang.org/rustup/dist/$targetTriple/rustup-init.exe"
            Invoke-WebRequest $url -UserAgent 'NAIS/0.1' -UseBasicParsing -OutFile $bootstrapper
            $checksumFile = $bootstrapper + '.sha256'
            Invoke-WebRequest "$url.sha256" -UserAgent 'NAIS/0.1' -UseBasicParsing -OutFile $checksumFile
            $checksum = ((Get-Content -LiteralPath $checksumFile -Raw).Trim() -split '\s+')[0]
            if ((Get-FileHash -LiteralPath $bootstrapper -Algorithm SHA256).Hash -ne $checksum) {
                throw 'Rust installer checksum verification failed.'
            }
            Invoke-Native -Executable $bootstrapper -CommandArguments @('-y', '--profile', 'minimal', '--default-toolchain', $toolchain, '--no-modify-path')
            $rustup = Join-Path $cargoDirectory 'bin\rustup.exe'
        } else {
            Write-Host "Preparing Rust $RustVersion for Switchyard; the existing default toolchain is preserved."
            Invoke-Native -Executable $rustup -CommandArguments @('toolchain', 'install', $toolchain, '--profile', 'minimal', '--no-self-update')
        }
        $env:PATH = (Join-Path $cargoDirectory 'bin') + ';' + $env:PATH
        Invoke-Native -Executable $rustup -CommandArguments @('run', $toolchain, 'cargo', 'install', '--locked', 'switchyard-server', '--version', $SwitchyardVersion)
        Invoke-Native -Executable (Join-Path $cargoDirectory 'bin\switchyard-server.exe') -CommandArguments @('--version')
    } finally {
        Remove-Item -LiteralPath $workDirectory -Recurse -Force
    }
}

if ($MyInvocation.InvocationName -ne '.') {
    Install-Switchyard -SwitchyardVersion $SwitchyardVersion -RustVersion $RustVersion
}
