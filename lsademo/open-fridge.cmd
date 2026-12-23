@echo off
rem Open the fridge website over an SSH tunnel (network cable between Pi and laptop).
rem Close the minimized "Fridge tunnel" window to stop the tunnel.
start "Fridge tunnel" /min ssh -N -o ExitOnForwardFailure=yes -o ServerAliveInterval=15 -o HostKeyAlias=192.168.1.110 -L 127.0.0.1:8443:192.168.1.110:8443 pi@169.254.253.35
timeout /t 4 /nobreak >nul
start "" "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe" --user-data-dir="D:\dev-data\lsademo\edge-profile" --no-first-run --host-resolver-rules="MAP carrotlsa.duckdns.org 127.0.0.1" https://carrotlsa.duckdns.org:8443
