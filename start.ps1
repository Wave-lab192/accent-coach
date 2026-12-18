# Starts the backend (port 8000) in a new window and the frontend dev server here (port 5173).
$root = $PSScriptRoot
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$root\backend'; .venv\Scripts\python -m uvicorn app:app --port 8000"
Set-Location "$root\frontend"
npm run dev
