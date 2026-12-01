# Opens everything needed for the live demo (no AI tools required).
# Run from PowerShell:  & "D:\repository-history-assistant-v2-merged final\repository-history-assistant-v2\scripts\demo_open.ps1"
$project = Split-Path -Parent $PSScriptRoot
$chrome = "C:\Program Files\Google\Chrome\Application\chrome.exe"
$live = "https://repo-history-assistant.indiasouthcentral.cloudapp.azure.com/app"
$repo = "https://github.com/shruti230844/code-guard-ai"

# 1. Browser tabs: live app, source code, CI runs, the indexed repository (for the webhook demo)
& $chrome --new-window $live "$repo" "$repo/actions"

# 2. The code in VS Code
code $project

# 3. A terminal showing the Podman containers on the live server
Start-Process powershell -ArgumentList "-NoExit", "-Command", "ssh -i `$env:USERPROFILE\.ssh\rha-key.pem azureuser@172.128.32.175 'podman ps'"

Write-Host "Opened: live app, GitHub repo, Actions, target repo, VS Code, Podman terminal."
