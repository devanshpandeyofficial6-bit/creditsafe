# AI Usage Disclosure

## AI Tools Used

The project was developed with assistance from **Claude and Google Antigravity (Gemini)**.
These tools were used during development for generating code, debugging errors and preparing documentation.

## My Involvement
### Environment & DevOps Setup
- Set up and ran the application stack on Windows using Docker Desktop and Docker Compose.
- Worked with the project environment and service configurations to get the application running.
- Identified and troubleshot a port conflict involving port 8000.
- Investigated and resolved an invalid alerts.yml configuration issue with AI assistance.
- Started and stopped application services and workers during testing.
- Investigated a worker shutdown issue where workers_alive remained above zero.
- Configured a Cloudflare domain for external testing.
- Set up a Discord webhook to receive monitoring alerts.
- Verified that Discord received both FIRING and RESOLVED alert notifications.
- Ran the available smoke-test script and checked its five passing results.
- Queried the ledger and checked records with settled and refunded statuses.
- Collected screenshots of terminal output and test results as project evidence.

### Debugging & Troubleshooting
- Modified codes to fit and align with the objective needed to be achieved.
- Worked through errors encountered while setting up and running the stack.
- Investigated the port 8000 conflict and invalid `alerts.yml` configuration.
- Encountered and investigated the worker shutdown issue where `workers_alive` remained above zero.
- Used Claude and Antigravity to help understand errors and explore fixes, then checked the affected services after changes.

### Testing & Verification
- Ran the application smoke test and observed all five PASS results.
- Queried the database ledger and checked the settled and refunded job records.
- Tested worker shutdown behaviour.
- Configured the Discord webhook and verified receipt of FIRING and RESOLVED notifications.
- Ran the available test scripts and reviewed their outputs.

### Documentation & Evidence
- Reviewed the documentation generated during development.
- Collected screenshots of terminal outputs, test results, database records and monitoring alerts.
- Added supporting evidence to the project repository.

### Hands-on Execution & Evidence Collection:
- Personally executed the project commands and scripts through Windows PowerShell.
- Ran the Docker commands to build, start, stop, and inspect the application services.
- Captured screenshots directly from my PowerShell terminal while executing commands and testing the application.
- Personally collected screenshots of application startup, service status, test execution, and command outputs.
- Captured evidence of the smoke-test results, including the five passing checks.
- Ran ledger queries and captured the output showing settled and refunded job records.
- Captured the worker shutdown test output while investigating the workers_alive issue.
- Captured screenshots of Discord webhook notifications showing both FIRING and RESOLVED alerts.
- Organized and added the screenshots to the project documentation as evidence of actual execution and testing.
- Personally accessed and verified the Prometheus monitoring dashboard during project execution.
- Checked the Prometheus targets page to verify whether the application services and monitoring endpoints were being scraped successfully.
- Executed and inspected Prometheus queries to monitor application and worker metrics.
- Verified metric availability and monitored service health through the Prometheus interface.

## AI Contribution

| Tool | Usage |
|---|---|
| Claude | implementation suggestions, debugging assistance and documentation. |
| Google Antigravity (Gemini) | Code generation , frontend development, configuration assistance, debugging. |

I did not independently write the entire codebase i majorly had my role in debugging the site and Devops part of the bargain.
