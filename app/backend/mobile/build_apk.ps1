param(
    [Parameter(Mandatory=$true)][string]$AndroidSdk,
    [Parameter(Mandatory=$true)][string]$JavaHome,
    [Parameter(Mandatory=$true)][string]$KeyStore,
    [Parameter(Mandatory=$true)][string]$KeyAlias,
    [Parameter(Mandatory=$true)][string]$OutputApk,
    [string]$TrustedCaFile = '',
    [string]$TrustedDomain = '',
    [string]$CertSha256 = '',
    [string]$ServerBase = 'https://10.96.175.252:8000',
    [ValidateSet('stable', 'beta')][string]$UpdateChannel = 'stable',
    [string]$UpdateServiceBase = 'https://123.207.16.185',
    [ValidateRange(0, 2000000000)][int]$VersionCode = 0,
    [string]$VersionName = '',
    [switch]$Debuggable
)
$ErrorActionPreference = 'Stop'
if (($VersionCode -gt 0) -ne [bool]$VersionName) { throw 'Provide both VersionCode and VersionName, or neither.' }
if ($VersionName -and $VersionName -notmatch '^[0-9A-Za-z][0-9A-Za-z._+-]{0,63}$') { throw 'Invalid VersionName.' }
if (-not $env:SOMNIA_APK_STORE_PASSWORD -or -not $env:SOMNIA_APK_KEY_PASSWORD) { throw 'Set signing passwords in the process environment.' }
if ([bool]$TrustedCaFile -ne [bool]$TrustedDomain) { throw 'Provide both TrustedCaFile and TrustedDomain, or neither.' }
if ($TrustedDomain -and $TrustedDomain -notmatch '^[A-Za-z0-9.-]+$') { throw 'Invalid trusted domain.' }
if ($CertSha256 -and $CertSha256 -notmatch '^[0-9a-f]{64}$') { throw 'CertSha256 must be 64 hex characters.' }
$serverUri = $null
if (-not [Uri]::TryCreate($ServerBase, [UriKind]::Absolute, [ref]$serverUri) -or $serverUri.Scheme -ne 'https' -or $serverUri.UserInfo -or $serverUri.AbsolutePath -ne '/' -or $serverUri.Query -or $serverUri.Fragment) { throw 'ServerBase must be a trusted HTTPS origin.' }
$updateUri = $null
if (-not [Uri]::TryCreate($UpdateServiceBase, [UriKind]::Absolute, [ref]$updateUri) -or $updateUri.Scheme -ne 'https' -or $updateUri.UserInfo -or $updateUri.AbsolutePath -ne '/' -or $updateUri.Query -or $updateUri.Fragment) { throw 'UpdateServiceBase must be a trusted HTTPS origin.' }
$source = Join-Path $PSScriptRoot 'app'
$buildTools = Join-Path $AndroidSdk 'build-tools/34.0.0'
$androidJar = Join-Path $AndroidSdk 'platforms/android-34/android.jar'
$java = Join-Path $JavaHome 'bin/java.exe'
$javac = Join-Path $JavaHome 'bin/javac.exe'
$tmp = Join-Path ([IO.Path]::GetTempPath()) ('somnia-apk-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Force -Path "$tmp/res", "$tmp/gen", "$tmp/classes", "$tmp/dex" | Out-Null
Copy-Item -Path "$source/res/*" -Destination "$tmp/res" -Recurse -Force
$serverXml = '<?xml version="1.0" encoding="utf-8"?><resources><string name="default_server_base">' + [Security.SecurityElement]::Escape($ServerBase.TrimEnd('/')) + '</string><string name="default_server_cert_sha256">' + [Security.SecurityElement]::Escape($CertSha256.ToLowerInvariant()) + '</string><string name="update_service_base">' + [Security.SecurityElement]::Escape($UpdateServiceBase.TrimEnd('/')) + '</string><string name="update_channel">' + $UpdateChannel + '</string></resources>'
[IO.File]::WriteAllText("$tmp/res/values/strings.xml", $serverXml, [Text.UTF8Encoding]::new($false))
$manifest = Get-Content -LiteralPath "$source/AndroidManifest.xml" -Raw -Encoding UTF8
if ($VersionCode -gt 0) {
    $manifest = [regex]::Replace($manifest, 'android:versionCode="\d+"', 'android:versionCode="' + $VersionCode + '"')
    $manifest = [regex]::Replace($manifest, 'android:versionName="[^"]*"', 'android:versionName="' + $VersionName + '"')
}
if ($Debuggable) { $manifest = $manifest.Replace('<application', '<application android:debuggable="true"') }
if ($TrustedCaFile) {
    New-Item -ItemType Directory -Force -Path "$tmp/res/raw", "$tmp/res/xml" | Out-Null
    Copy-Item -LiteralPath $TrustedCaFile -Destination "$tmp/res/raw/local_ca.pem"
    $xml = '<network-security-config><domain-config><domain>' + $TrustedDomain + '</domain><trust-anchors><certificates src="@raw/local_ca"/><certificates src="system"/></trust-anchors></domain-config></network-security-config>'
    [IO.File]::WriteAllText("$tmp/res/xml/network_security_config.xml", $xml, [Text.UTF8Encoding]::new($false))
    $manifest = $manifest.Replace('<application', '<application android:networkSecurityConfig="@xml/network_security_config"')
}
[IO.File]::WriteAllText("$tmp/AndroidManifest.xml", $manifest, [Text.UTF8Encoding]::new($false))
& "$buildTools/aapt2.exe" compile --dir "$tmp/res" -o "$tmp/res.zip"
if ($LASTEXITCODE -ne 0) { throw 'Android resource compilation failed.' }
& "$buildTools/aapt2.exe" link -o "$tmp/base.apk" -I $androidJar --manifest "$tmp/AndroidManifest.xml" -R "$tmp/res.zip" --java "$tmp/gen" --min-sdk-version 23 --target-sdk-version 34 --auto-add-overlay
if ($LASTEXITCODE -ne 0) { throw 'Android resource linking failed.' }
$sources = @(Get-ChildItem "$source/src", "$tmp/gen" -Filter '*.java' -Recurse | ForEach-Object FullName)
& $javac -encoding UTF-8 -source 8 -target 8 -bootclasspath $androidJar -d "$tmp/classes" $sources
if ($LASTEXITCODE -ne 0) { throw 'Java compilation failed.' }
$classes = @(Get-ChildItem "$tmp/classes" -Filter '*.class' -Recurse | ForEach-Object FullName)
& $java -cp "$buildTools/lib/d8.jar" com.android.tools.r8.D8 --lib $androidJar --min-api 23 --output "$tmp/dex" $classes
if ($LASTEXITCODE -ne 0) { throw 'DEX compilation failed.' }
Copy-Item -LiteralPath "$tmp/base.apk" -Destination "$tmp/unsigned.apk"
Add-Type -AssemblyName System.IO.Compression
Add-Type -AssemblyName System.IO.Compression.FileSystem
$zip = [IO.Compression.ZipFile]::Open("$tmp/unsigned.apk", [IO.Compression.ZipArchiveMode]::Update)
try { [IO.Compression.ZipFileExtensions]::CreateEntryFromFile($zip, "$tmp/dex/classes.dex", 'classes.dex') | Out-Null } finally { $zip.Dispose() }
& "$buildTools/zipalign.exe" -f 4 "$tmp/unsigned.apk" "$tmp/aligned.apk"
if ($LASTEXITCODE -ne 0) { throw 'APK alignment failed.' }
& "$buildTools/apksigner.bat" sign --ks $KeyStore --ks-key-alias $KeyAlias --ks-pass env:SOMNIA_APK_STORE_PASSWORD --key-pass env:SOMNIA_APK_KEY_PASSWORD --out $OutputApk "$tmp/aligned.apk"
if ($LASTEXITCODE -ne 0) { throw 'APK signing failed.' }
& "$buildTools/apksigner.bat" verify $OutputApk
if ($LASTEXITCODE -ne 0) { throw 'APK verification failed.' }
Write-Output "APK built: $OutputApk"
