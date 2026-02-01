# Thesis Experiment Execution Plan (Manual)

**Total Runs:** 6

- **Control Group (Runs C1–C3):** Uses `standard` correlation. Represents the status quo (fragmented observability).

- **Experimental Group (Runs E1–E3):** Uses `deterministic` correlation. Represents the thesis contribution (unified observability).

---

## Phase 1: Control Group Execution

### Control Configuration

- **Strategy:** Standard (Random Trace IDs)
- **Environment Variable:** `CORRELATION_STRATEGY=standard`
- **Goal:** Demonstrate that without deterministic correlation, traces are disconnected and DORA metrics cannot be calculated.

### Control Run Schedule

| Run ID | Jira Key | Branch Name          | Expected Result   |
| ------ | -------- | -------------------- | ----------------- |
| C1     | TE-78    | `TE-72-C1ControlRun` | Fragmented Traces |
| C2     | TE-79    | `TE-73-C2ControlRun` | Fragmented Traces |
| C3     | TE-80    | `TE-74-C3ControlRun` | Fragmented Traces |

### Control Setup Instructions

- 1. Stop the current stack:

```bash
docker compose -f docker-compose.full.yaml down
```

- Start the stack:

```bash
docker-compose -f docker-compose.full.yaml up --build
```

- Execute Script:

```bash
./switch_experiment.sh standard
```

---

## Phase 2: Experimental Group Execution

### Experimental Configuration

- **Strategy:** Deterministic (Hash-based Trace IDs)
- **Environment Variable:** `CORRELATION_STRATEGY=deterministic`
- **Goal:** Demonstrate that deterministic correlation unifies traces and enables accurate Lead Time calculation.

### Experimental Run Schedule

| Run ID | Jira Key | Branch Name | Expected Result |
| --- | --- | --- | --- |
| E1 | TE-81 | `TE-80-E1ExperimentalRun` | Unified Trace (1 continuous trace) |
| E2 | TE-82 | `TE-81-E2ExperimentalRun` | Unified Trace (1 continuous trace) |
| E3 | TE-83 | `TE-82-E3ExperimentalRun` | Unified Trace (1 continuous trace) |

### Experimental Setup Instructions

- **Critical:** Stop the current stack to clear memory state:

```bash
docker compose -f docker-compose.full.yaml  down
```

- Start the stack:

```bash
docker-compose -f docker-compose.full.yaml up --build
```

- Execute Script:

```bash
./switch_experiment.sh deterministic

```
