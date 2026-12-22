# 3티어를 각각 별도 프로세스로 실행: DB(4000) -> App(3000) -> Web(8080)
$root = $PSScriptRoot
Start-Process node -ArgumentList 'server.js' -WorkingDirectory "$root\db"  -WindowStyle Minimized
Start-Sleep 1
Start-Process node -ArgumentList 'server.js' -WorkingDirectory "$root\app" -WindowStyle Minimized
Start-Process node -ArgumentList 'server.js' -WorkingDirectory "$root\web" -WindowStyle Minimized
Start-Sleep 1
Start-Process 'http://localhost:8080'
