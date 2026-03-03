# Start TSGFixer — launches backend and frontend concurrently
Write-Host "Starting TSGFixer..." -ForegroundColor Cyan

# Backend
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$PSScriptRoot'; uvicorn api:app --reload --port 8001" -WindowStyle Normal

Start-Sleep -Seconds 2

# Frontend
Start-Process powershell -ArgumentList "-NoExit", "-Command", "cd '$PSScriptRoot\frontend'; npm run dev -- --port 5174" -WindowStyle Normal

Start-Sleep -Seconds 3

# Open browser
Start-Process "http://localhost:5174"

Write-Host "Backend : http://localhost:8001" -ForegroundColor Green
Write-Host "Frontend: http://localhost:5174" -ForegroundColor Green
Write-Host "API docs: http://localhost:8001/docs" -ForegroundColor Green
