@echo off
REM Lets your phone reach Aljoker Downloader through Windows Firewall.
REM Double-click it once. If you changed the port:  fix-phone-access.bat 8080
REM To undo:  netsh advfirewall firewall delete rule name="Aljoker Downloader"
setlocal
set "PORT=%~1"
if "%PORT%"=="" set "PORT=5000"

REM Changing firewall rules needs administrator rights: re-launch elevated if necessary.
net session >nul 2>&1
if not errorlevel 1 goto :admin
echo Asking for administrator permission...
powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -ArgumentList '%PORT%' -Verb RunAs"
exit /b

:admin
echo.
echo  Aljoker Downloader - phone access fix
echo  =====================================
echo.
echo [1/3] Removing firewall rules that block Python...
echo       (Windows creates these if its "Allow access?" popup was closed or cancelled.)
powershell -NoProfile -ExecutionPolicy Bypass -Command "$n = 0; Get-NetFirewallRule -Direction Inbound -Action Block -ErrorAction SilentlyContinue | ForEach-Object { $app = ($_ | Get-NetFirewallApplicationFilter).Program; if ($app -match 'python') { Write-Host ('      removed: ' + $_.DisplayName + '  ' + $app); Remove-NetFirewallRule -Name $_.Name; $n++ } }; if ($n -eq 0) { Write-Host '      none found' }"

echo.
echo [2/3] Allowing devices on your local network to open port %PORT%...
netsh advfirewall firewall delete rule name="Aljoker Downloader" >nul 2>&1
netsh advfirewall firewall add rule name="Aljoker Downloader" dir=in action=allow protocol=TCP localport=%PORT% remoteip=localsubnet profile=any >nul
if errorlevel 1 (echo       FAILED to add the firewall rule.) else (echo       done)

echo.
echo [3/3] Your network connections:
powershell -NoProfile -Command "Get-NetConnectionProfile | ForEach-Object { Write-Host ('      ' + $_.InterfaceAlias + ': ' + $_.Name + '  [' + $_.NetworkCategory + ']') }"

echo.
echo Start the server with start.bat, then open one of these addresses on your phone:
powershell -NoProfile -Command "Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' } | ForEach-Object { Write-Host ('      http://' + $_.IPAddress + ':%PORT%      ' + $_.InterfaceAlias) }"
echo       Use the one next to "Wi-Fi" or "Ethernet", not "vEthernet" or a VPN.

echo.
echo If the phone still can't connect:
echo   - Put the phone on the same Wi-Fi as this computer, not a "Guest" network and not mobile data.
echo   - Turn off any VPN on the phone and on this computer.
echo   - Type the address with http:// and not https://
echo.
pause
