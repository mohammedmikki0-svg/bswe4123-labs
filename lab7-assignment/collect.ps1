# Runs the Lab 7 experiments and appends the real outputs to README.md.
# Usage (PowerShell, inside lab7-assignment):  powershell -ExecutionPolicy Bypass -File .\collect.ps1
# Warning: it deletes this project's containers and data volume first.
$ErrorActionPreference = "Continue"

function Log($text) { Add-Content -Path README.md -Value $text -Encoding utf8 }
function Step($title, [scriptblock]$cmd) {
    Write-Host "== $title"
    Log "`n### $title`n"
    Log '```text'
    Log ((& $cmd 2>&1 | ForEach-Object { "$_" }) -join "`n")
    Log '```'
}

docker compose down -v
Log "`n## Measured results ($(Get-Date -Format 'yyyy-MM-dd HH:mm'))"
docker compose up --build -d --wait
if ($LASTEXITCODE -ne 0) { Write-Host "Startup failed. Run: docker compose logs"; exit 1 }

Step "Step 2 - docker compose ps" { docker compose ps }
Step "Step 1 - image size" { docker images exam-system }
Step "Step 1 - user inside the container" { docker compose exec -T scheduler whoami }

Copy-Item exam_scheduler.py exam_scheduler.py.bak
Add-Content exam_scheduler.py "# rebuild test"
Step "Step 1 - rebuild after changing one .py file" {
    $t = Measure-Command { $script:out = docker compose build --progress=plain 2>&1 }
    $script:out | ForEach-Object { "$_" } | Select-String "CACHED|pip install|COPY"
    "Rebuild time: $([math]::Round($t.TotalSeconds, 1)) s"
}
Move-Item -Force exam_scheduler.py.bak exam_scheduler.py

docker compose up -d --wait --scale notifier=3
Start-Sleep 10
Step "Step 4 - 30 exams" { docker compose exec -T scheduler python exams.py schedule-batch exams.csv }
Start-Sleep 10
Step "Step 4 - emails per notifier copy" {
    docker compose exec -T timetable python -c "import sqlite3; c=sqlite3.connect('/data/worker_state.sqlite3'); print(c.execute('select worker_id,count(*),count(distinct message_id) from outbox group by worker_id').fetchall())"
}
Step "Step 4 - notifier log lines" { docker compose logs notifier }

docker compose stop rooms
Start-Sleep 30
Step "Step 3 - ps with rooms stopped" { docker compose ps -a }
Step "Step 3 - scheduler live and ready" {
    curl.exe -s -w " HTTP %{http_code}" http://localhost:8002/health/live
    ""
    curl.exe -s -w " HTTP %{http_code}" http://localhost:8002/health/ready
}
Step "Step 3 - schedule an exam with rooms stopped" { docker compose exec -T scheduler python exams.py schedule EXAM-0901 BSWE4123 2027-06-01 8 10 20 }
Step "Step 3 - scheduler log lines" { docker compose logs --tail 25 scheduler }
docker compose start rooms
Start-Sleep 30
Step "Step 3 - ps after rooms started again" { docker compose ps }
Step "Step 3 - same exam after recovery" { docker compose exec -T scheduler python exams.py schedule EXAM-0901 BSWE4123 2027-06-01 8 10 20 }
Step "Step 3 - an exam booked before the stop" { docker compose exec -T scheduler python exams.py show EXAM-0101 }

docker compose stop notifier rabbitmq
docker compose up -d --no-deps --scale notifier=1 notifier
Start-Sleep 12
docker compose start rabbitmq
Start-Sleep 45
Step "Step 3 - consumer waiting with backoff" { docker compose logs --tail 15 notifier }

docker compose up -d --wait --scale rooms=3
Step "Step 4 - three copies of Room Booking" { docker compose exec -T scheduler python scale_rooms.py }
docker compose up -d --wait --scale rooms=1
Write-Host "Done. Read the results at the end of README.md and check them against the explanations."
