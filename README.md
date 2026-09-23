# Phoenix DTN

Phoenix is a disruption-tolerant networking system developed for the Advanced Computer Networks project.

The system is designed to deliver messages when a continuous end-to-end network path may not exist. Nodes temporarily store messages, carry them while disconnected, and forward them when suitable contacts become available.

## Quick Start

```bash
uv sync --locked
uv run pytest -v
uv run ruff check .
uv run ruff format --check .
```

Run the deterministic routing-policy comparison:

```bash
uv run python -m phoenix.simulator.runner \
  --trace scenarios/three_node_chain.csv \
  --policy all
```

Run the live TCP A-to-B-to-C vertical slice:

```bash
uv run python -m phoenix.simulator.tcp_demo
```

These are intentionally separate execution paths today. The simulator evaluates routing policies
and contact capacity deterministically in memory. The TCP demo proves framing, persistent SQLite
storage, disconnection, later forwarding, and a one-hop delivery receipt, but its two forwarding
choices are scripted. See [the interface contract](docs/interfaces.md) for the exact boundary and
known limit. The document-to-code findings and deferred items are recorded in
[the Milestone 1 audit](docs/milestone-1-audit.md).

## Milestone 1 Objective

The objective of Milestone 1 is to build and demonstrate:

- A common transport interface
- Length-prefixed message framing
- Unique message and node identifiers
- Time-to-live expiry
- Persistent message buffering
- Duplicate suppression
- Delivery receipts
- Contact-trace emulation
- Multi-hop store-carry-forward delivery
- Direct Delivery
- Epidemic Routing
- Spray-and-Wait
- PRoPHET
- Functional correctness tests
- Baseline-routing correctness tests

The final demonstration should show a message moving from Node A to Node C through Node B, even though A and C are never directly connected.

## Technology Stack

- Python 3.14
- `uv` for Python and dependency management
- `asyncio` for asynchronous networking
- TCP sockets for process-based communication
- SQLite for persistent message storage
- JSON for wire-message representation
- `pytest` and `pytest-asyncio` for testing
- Ruff for linting and formatting
- Pandas and Matplotlib for later experiment analysis

Milestone 1 does not require Docker, a virtual machine, cloud deployment, BLE, ESP32, or Android development.

## Requirements

Install the following before setting up the project:

- Git
- [uv](https://docs.astral.sh/uv/getting-started/installation/)

Python does not need to be installed separately. `uv` can install the Python version required by the project.

## Installing uv

### macOS with Homebrew

```bash
brew install uv
```

Alternatively, use the official installer:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Restart the terminal and verify:

```bash
uv --version
```

### Windows with WinGet

```powershell
winget install --id=astral-sh.uv -e
```

Restart PowerShell and verify:

```powershell
uv --version
```

### Linux

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

Restart the terminal and verify:

```bash
uv --version
```

## First-Time Project Setup

### 1. Clone the repository

Using SSH:

```bash
git clone git@github.com:Jrap-bit/phoenix-dtn.git
cd phoenix-dtn
```

Alternatively, using HTTPS:

```bash
git clone https://github.com/Jrap-bit/phoenix-dtn.git
cd phoenix-dtn
```

### 2. Install the required Python version

```bash
uv python install 3.14
```

The project’s `.python-version` file instructs `uv` to use Python 3.14.

Verify the selected interpreter:

```bash
uv run python --version
```

Expected output:

```text
Python 3.14.x
```

### 3. Install the project and its dependencies

```bash
uv sync --locked
```

This command creates a local `.venv` directory and installs the exact dependency versions recorded in `uv.lock`.

Do not commit the `.venv` directory.

### 4. Verify the package installation

```bash
uv run python -c "import phoenix; print('Phoenix import successful')"
```

Expected output:

```text
Phoenix import successful
```

### 5. Run the tests

```bash
uv run pytest -v
```

### 6. Run the code-quality checks

```bash
uv run ruff check .
uv run ruff format --check .
```

If all commands complete successfully, the local development environment is ready.

## Virtual Environment

`uv` automatically creates and manages the project environment inside `.venv`.

Commands can be executed without manually activating it:

```bash
uv run python
uv run pytest
uv run ruff check .
```

Manual activation is optional.

### macOS and Linux

```bash
source .venv/bin/activate
```

### Windows PowerShell

```powershell
.venv\Scripts\Activate.ps1
```

Even after activation, the recommended project commands use `uv run`.

## Running Tests

Run the complete test suite:

```bash
uv run pytest -v
```

Run only the core tests:

```bash
uv run pytest tests/core -v
```

Run only the simulator integration tests:

```bash
uv run pytest tests/simulator -v
```

Run a specific test file:

```bash
uv run pytest tests/core/test_message.py -v
```

Stop after the first failure:

```bash
uv run pytest -x -v
```

## Linting and Formatting

Check the code with Ruff:

```bash
uv run ruff check .
```

Automatically fix safe linting problems:

```bash
uv run ruff check . --fix
```

Format the code:

```bash
uv run ruff format .
```

Check formatting without modifying files:

```bash
uv run ruff format --check .
```

Before opening a pull request, run:

```bash
uv run pytest -v
uv run ruff check .
uv run ruff format --check .
```

## Daily Development Workflow

### 1. Update the local `main` branch

```bash
git switch main
git pull --ff-only
uv sync --locked
```

### 2. Create a branch for the task

```bash
git switch -c feat/short-description
```

Example branch names:

```text
feat/message-model
feat/wire-framing
feat/sqlite-storage
feat/tcp-transport
feat/direct-delivery
feat/epidemic-routing
feat/contact-emulator
test/core-integration
docs/update-readme
fix/duplicate-detection
```

### 3. Implement and test the change

```bash
uv run pytest -v
uv run ruff check .
uv run ruff format --check .
```

### 4. Review the changed files

```bash
git status
git diff
```

### 5. Commit the change

```bash
git add path/to/changed-file
git commit -m "feat: describe the implemented feature"
```

Examples of commit messages:

```text
feat: add message and receipt models
feat: implement length-prefixed JSON framing
feat: add persistent SQLite message store
test: cover message TTL expiry
fix: reject duplicate message IDs
docs: document the transport interface
```

### 6. Push the branch

```bash
git push -u origin feat/short-description
```

Open a pull request into `main` on GitHub.

### 7. After the pull request is merged

```bash
git switch main
git pull --ff-only
git branch -d feat/short-description
```

## Dependency Management

Dependencies must be managed with `uv`.

Do not use `pip install` directly and do not manually edit `uv.lock`.

### Add a runtime dependency

```bash
uv add PACKAGE_NAME
```

Example:

```bash
uv add pandas matplotlib
```

### Add a development dependency

```bash
uv add --dev PACKAGE_NAME
```

Example:

```bash
uv add --dev pytest pytest-asyncio ruff
```

### Remove a dependency

```bash
uv remove PACKAGE_NAME
```

### Display installed dependencies

```bash
uv tree
```

### Update the lockfile

```bash
uv lock
```

After adding, removing, or changing a dependency, commit both files:

```bash
git add pyproject.toml uv.lock
git commit -m "build: update project dependencies"
```

## Repository Structure

```text
phoenix-dtn/
├── src/
│   └── phoenix/
│       ├── __init__.py
│       ├── core/
│       │   ├── __init__.py
│       │   ├── message.py
│       │   ├── framing.py
│       │   ├── storage.py
│       │   ├── transport.py
│       │   └── node.py
│       ├── routing/
│       │   ├── __init__.py
│       │   ├── base.py
│       │   ├── direct.py
│       │   ├── epidemic.py
│       │   ├── spray_wait.py
│       │   └── prophet.py
│       ├── simulator/
│       │   ├── __init__.py
│       │   ├── contacts.py
│       │   └── runner.py
│       └── experiments/
│           ├── __init__.py
│           ├── metrics.py
│           └── plots.py
├── tests/
│   ├── __init__.py
│   ├── core/
│   ├── routing/
│   ├── simulator/
│   └── experiments/
├── scenarios/
├── docs/
│   └── interfaces.md
├── .python-version
├── .gitignore
├── pyproject.toml
├── uv.lock
└── README.md
```

## Module Responsibilities

### `src/phoenix/core`

Contains the DTN foundation:

- Message and receipt models
- Wire framing
- Persistent storage
- Transport interface
- TCP transport
- Node lifecycle
- TTL handling
- Duplicate suppression
- Delivery receipt processing

### `src/phoenix/routing`

Contains routing decisions:

- Direct Delivery
- Epidemic Routing
- Spray-and-Wait
- PRoPHET
- Phoenix routing policy

Routing policies decide which messages should be forwarded. They must not directly control SQLite or TCP sockets.

### `src/phoenix/simulator`

Contains:

- Contact-trace loading
- Simulated node contacts
- Contact start and end events
- Scenario execution
- Emulator transport integration

### `src/phoenix/experiments`

Contains:

- Delivery metrics
- Latency calculations
- Routing-overhead calculations
- Buffer and resource measurements
- Experiment result processing
- Plot generation

### `tests`

Contains unit and integration tests for all system components.

### `scenarios`

Contains contact traces, workloads, and demonstration scenarios.

### `docs`

Contains interface contracts and technical documentation shared by the team.

## Common Interface Rules

The shared interfaces are documented in:

```text
docs/interfaces.md
```

All team members must follow the frozen interfaces.

Changes to shared message fields, framing, storage operations, transport operations, or routing-policy methods require team discussion and a pull request.

## Message Model

A message contains:

- `version`
- `message_id`
- `source_id`
- `destination_id`
- `created_at`
- `expires_at`
- `priority`
- `payload`
- `payload_size`
- `copy_tokens`
- `hop_count`

Message identifiers use UUID strings.

All timestamps use UTC Unix time in seconds.

A message is expired when:

```text
current_time >= expires_at
```

Priority values are:

```text
0 = Low
1 = Normal
2 = High
```

## Receipt Model

A delivery receipt contains:

- `receipt_id`
- `message_id`
- `destination_id`
- `delivered_at`
- `reporting_node_id`

A destination creates a receipt when it receives a message addressed to it.

Receipts are propagated so that nodes can remove unnecessary delivered-message copies.

## Wire Framing

Network communication uses:

```text
4-byte unsigned big-endian payload length
+
UTF-8 encoded JSON payload
```

Supported frame types are:

- `HELLO`
- `INVENTORY`
- `MESSAGE`
- `RECEIPT`
- `ERROR`

General frame structure:

```json
{
  "protocol_version": 1,
  "frame_type": "MESSAGE",
  "sender_id": "node-A",
  "body": {}
}
```

The maximum JSON frame size is 1 MiB.

## Team Responsibilities

### Person 1: DTN Core and Transport

Responsible for:

- Message and receipt models
- Length-prefixed framing
- Persistent SQLite storage
- TTL and expiry
- Duplicate suppression
- Buffer management
- TCP transport
- Node contact lifecycle
- Receipt creation and processing
- Multi-hop store-carry-forward integration

### Person 2: Routing Baselines

Responsible for:

- Common routing-policy interface
- Direct Delivery
- Epidemic Routing
- Spray-and-Wait
- PRoPHET
- Baseline behavior documentation

### Person 3: Testing and Phoenix Integration

Responsible for:

- Functional correctness tests
- Baseline-correctness tests
- Integration tests
- Negative and restart tests
- Initial Phoenix routing-policy integration
- Demo verification

### Person 4: Emulator and Experiments

Responsible for:

- Contact-trace emulator
- Workload generation
- Multi-node scenario execution
- Metrics collection
- Experiment output
- Initial plots

## Git Rules

All contributors must follow these rules:

- Do not push directly to `main`.
- Create a separate branch for every task.
- Open a pull request for every change.
- Request at least one teammate review.
- Run tests and Ruff before requesting review.
- Resolve review comments before merging.
- Keep pull requests small and focused.
- Do not force-push shared branches.
- Do not commit passwords, tokens, or secrets.
- Do not commit `.venv`.
- Do not commit runtime SQLite databases.
- Do not commit temporary logs or cache directories.
- Commit `pyproject.toml` and `uv.lock` together after dependency changes.

## Day 8 Demonstration

The core demonstration uses three nodes:

```text
Node A → Node B → Node C
```

Required sequence:

1. Node A creates a message addressed to Node C.
2. Node C is initially unavailable.
3. Node A contacts Node B.
4. Node A transfers the message to Node B.
5. Node A and Node B disconnect.
6. Node B stores the message persistently.
7. Node B is stopped and restarted.
8. Node B still contains the message after restart.
9. Node B later contacts Node C.
10. Node B forwards the message to Node C.
11. Node C records the delivery.
12. Node C creates a delivery receipt.
13. The receipt propagates to remove obsolete copies.
14. Replaying the message does not cause duplicate delivery.

## Milestone 1 Acceptance Checklist

The system is demo-ready when:

- [ ] A fresh clone can be set up using `uv sync --locked`
- [ ] Python 3.14 is used consistently
- [ ] The Phoenix package imports successfully
- [ ] All automated tests pass
- [ ] Ruff checks pass
- [ ] Message IDs are unique
- [ ] TTL expiry works
- [ ] Messages persist after process restart
- [ ] Duplicate messages are suppressed
- [ ] Buffer limits are enforced
- [ ] Length-prefixed framing handles fragmented TCP reads
- [ ] TCP communication works between separate processes
- [ ] Delivery receipts are generated and persisted
- [ ] Contact traces can control simulated contacts
- [ ] Multi-hop store-carry-forward delivery works
- [ ] Direct Delivery behaves correctly
- [ ] Epidemic Routing behaves correctly
- [ ] Spray-and-Wait behaves correctly
- [ ] PRoPHET behaves correctly
- [ ] The Node A → Node B → Node C demonstration works

## Out of Scope for Milestone 1

Do not spend sprint time on:

- BLE
- ESP32
- Android applications
- iOS applications
- Machine learning
- Neural-network routing
- Fancy dashboards
- Cloud deployment
- Docker infrastructure
- Full BPv7 implementation
- Complex group messaging
- Encryption infrastructure
- User authentication
- Production-grade discovery protocols
- Large-scale user interfaces

The priority is a correct, testable and demonstrable DTN core with baseline routing protocols.

## Current Scope Boundary

Implemented and tested in Milestone 1:

- Immutable messages and receipts, length-prefixed frames, SQLite persistence, TTL, duplicate
  history, buffer limits, and asyncio TCP transport
- Deterministic contact traces, workloads, byte-capacity accounting, metrics, and scenario tests
- Direct Delivery, Epidemic, binary Spray-and-Wait, and basic PRoPHET policy modules
- A scripted live TCP store-carry-forward demo and an in-memory policy-comparison CLI

Not yet integrated or claimed as complete:

- Automatic routing-policy decisions inside the live TCP `Node` path
- A second transport adapter implementing the `Transport` protocol
- The adaptive Phoenix policy, experiment matrix, failure injection, sensitivity analysis, and
  ablations described for Milestone 2
