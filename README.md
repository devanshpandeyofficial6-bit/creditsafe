# CreditSafe Studio
## Run
    cp .env.example .env      # then set your own values
    docker compose up --build -d
    docker compose ps
    docker compose exec api python tests/smoke.py   # takes a few minutes
Alerts: http://localhost:9090/alerts  |  Logs: docker compose logs -f api worker sweeper

## Chaos test
Create a job, run `docker compose kill worker`, wait 30s, then `docker compose up -d worker`.
The sweeper re-queues it after about 150s. Capture the logs and balance.

## Credit rules
reserve (-1) when the job is created, then exactly one of settle (0) or release (+1).

## Alert test
`docker compose stop worker` should fire NoWorkers (stale registrations can delay it by several minutes).

## Reset
`docker compose down -v` deletes all data. Needed after changing db/init.sh or .env passwords.

## Known limitations
No Grafana dashboard, rate limits, CI scans or load test yet. Demo tokens stand in for real login. The Playwright canary replays one fixed idempotency key, so it tests the page and Generate request, not queue or worker processing.
