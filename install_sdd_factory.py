#!/usr/bin/env python3

from pathlib import Path

import argparse
import os
import stat
import zipfile


FILES = {
    "README.md": r'''# SDD Factory

This repository contains a spec-driven, eval-gated, context-resilient development framework for building full-stack applications, including mobile apps, with AI agents.

## What is included?

- `.sdd/` — core framework
- `.sdd/factory/` — software factory extension
- `.sdd/state/` — persistent state, task ledger, event log
- `.sdd/templates/` — spec, eval, handoff, and resume templates
- `.sdd/reasoning/` — design reasoning
- `scripts/sdd.py` — CLI for task state, evals, and handoff

## Quickstart

Initialize state:

```bash
python scripts/sdd.py init
```

Check status:

```bash
python scripts/sdd.py status
```

Add a task:

```bash
python scripts/sdd.py add-task \
  --id T-0001 \
  --title "Create auth spec" \
  --priority P0 \
  --spec SPEC-AUTH-001 \
  --eval EVAL-AUTH-001 \
  --acceptance "Login, signup, logout are specified"
```

Get next task:

```bash
python scripts/sdd.py next
```

Record an eval:

```bash
python scripts/sdd.py record-eval \
  --task T-0001 \
  --eval EVAL-AUTH-001 \
  --result pass \
  --evidence .sdd/evidence/EVAL-AUTH-001.json
```

Complete a task:

```bash
python scripts/sdd.py done \
  --id T-0001 \
  --evidence .sdd/evidence/EVAL-AUTH-001.json
```

Create a handoff:

```bash
python scripts/sdd.py handoff \
  --task T-0001 \
  --reason "Context budget reached 75%" \
  --next-action "Write refresh token acceptance criteria"
```

## Recommended AI session start prompt

Tell your AI agent:

> Read `.sdd/README.md`, `.sdd/CONSTITUTION.md`, `.sdd/OBJECTIVE.md`, `.sdd/FRAMEWORK.md`, `.sdd/EVALS.md`, `.sdd/CONTEXT-HANDOFF.md`, `.sdd/TASK-LEDGER.md`, `.sdd/state/STATE.json`, `.sdd/state/TASKS.json`, then continue the current task.
''',

    ".gitignore": r'''# dependencies
node_modules/
.pnp/
.pnp.js

# env
.env
.env.local
.env.*.local

# logs
*.log
npm-debug.log*
yarn-debug.log*
yarn-error.log*

# python
__pycache__/
*.pyc
.venv/
venv/

# mobile / expo
.expo/
dist/
build/
ios/
android/

# large eval evidence
.sdd/evidence/raw/
.sdd/evidence/videos/
.sdd/evidence/screenshots/

# OS
.DS_Store
Thumbs.db

# zip
sdd-factory.zip
''',

    "scripts/sdd.py": r'''#!/usr/bin/env python3

import argparse
import datetime
import json
import sys
from pathlib import Path


ROOT = Path(".sdd")
STATE = ROOT / "state" / "STATE.json"
TASKS = ROOT / "state" / "TASKS.json"
EVENTLOG = ROOT / "state" / "EVENTLOG.jsonl"
HANDOFF = ROOT / "state" / "HANDOFF.md"
CONTEXT_PACKET = ROOT / "state" / "CONTEXT_PACKET.md"


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_json(path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True), encoding="utf-8")


def append_event(event):
    EVENTLOG.parent.mkdir(parents=True, exist_ok=True)
    event["timestamp"] = now()
    with EVENTLOG.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event, sort_keys=True) + "\n")


def default_state():
    return {
        "version": "1.0",
        "run_id": None,
        "objective_ref": ".sdd/OBJECTIVE.md",
        "phase": "bootstrap",
        "status": "not_started",
        "current_task_id": None,
        "context_budget": {
            "model_window_tokens": None,
            "working_set_target_pct": 60,
            "checkpoint_pct": 60,
            "handoff_pct": 75,
            "hard_stop_pct": 85,
            "health": "green",
        },
        "gates": {
            "spec_lint": False,
            "eval_plan": False,
            "traceability": False,
            "eval_pass": False,
            "intention_pass": False,
            "release_readiness": False,
        },
        "last_handoff": None,
        "updated_at": now(),
    }


def default_tasks():
    return {
        "version": "1.0",
        "updated_at": now(),
        "tasks": [],
    }


def get_state():
    return load_json(STATE, default_state())


def get_tasks():
    return load_json(TASKS, default_tasks())


def save_state(state):
    state["updated_at"] = now()
    save_json(STATE, state)


def save_tasks(tasks):
    tasks["updated_at"] = now()
    save_json(TASKS, tasks)


def get_task(tasks, task_id):
    for task in tasks.get("tasks", []):
        if task.get("task_id") == task_id:
            return task
    return None


def cmd_init(args):
    ROOT.joinpath("state").mkdir(parents=True, exist_ok=True)

    if not STATE.exists():
        save_json(STATE, default_state())
    if not TASKS.exists():
        save_json(TASKS, default_tasks())
    if not EVENTLOG.exists():
        EVENTLOG.write_text("", encoding="utf-8")

    append_event({"event": "initialized"})
    print("Initialized .sdd state.")


def cmd_status(args):
    state = get_state()
    tasks = get_tasks()

    print("=== STATE ===")
    print(json.dumps(state, indent=2, sort_keys=True))

    print("\n=== TASKS ===")
    if not tasks.get("tasks"):
        print("No tasks.")
    else:
        for task in tasks["tasks"]:
            print(
                f"- {task.get('task_id')} | {task.get('status'):12} | "
                f"{task.get('priority')} | {task.get('title')}"
            )


def cmd_phase(args):
    state = get_state()
    state["phase"] = args.name
    save_state(state)
    append_event({"event": "phase_changed", "phase": args.name})
    print(f"Phase set to: {args.name}")


def cmd_add_task(args):
    tasks = get_tasks()

    if get_task(tasks, args.id):
        print(f"Task already exists: {args.id}")
        sys.exit(1)

    task = {
        "task_id": args.id,
        "title": args.title,
        "status": "proposed",
        "priority": args.priority,
        "depends_on": args.depends or [],
        "spec_refs": args.spec or [],
        "eval_refs": args.eval or [],
        "acceptance_criteria": args.acceptance or [],
        "evidence_refs": [],
        "eval_results": [],
        "attempts": 0,
        "last_error": None,
        "owner_role": args.owner,
        "created_at": now(),
        "updated_at": now(),
    }

    tasks["tasks"].append(task)
    save_tasks(tasks)
    append_event({"event": "task_created", "task_id": args.id})
    print(f"Added task: {args.id}")


def cmd_set_status(args):
    tasks = get_tasks()
    task = get_task(tasks, args.id)
    if not task:
        print(f"Task not found: {args.id}")
        sys.exit(1)

    old = task.get("status")
    task["status"] = args.status
    task["updated_at"] = now()
    save_tasks(tasks)

    append_event(
        {
            "event": "task_status_changed",
            "task_id": args.id,
            "old_status": old,
            "new_status": args.status,
        }
    )
    print(f"Task {args.id} status changed to {args.status}")


def cmd_next(args):
    tasks = get_tasks()
    task_list = tasks.get("tasks", [])

    if not task_list:
        print("No tasks found.")
        return

    done_ids = {t.get("task_id") for t in task_list if t.get("status") == "done"}

    actionable = []
    for task in task_list:
        status = task.get("status")
        if status in {"done", "blocked", "failed"}:
            continue

        deps = task.get("depends_on", [])
        if all(dep in done_ids for dep in deps):
            actionable.append(task)

    if not actionable:
        print("No actionable tasks.")
        return

    status_weight = {
        "in_progress": 0,
        "verifying": 1,
        "handed_off": 2,
        "eval_ready": 3,
        "specified": 4,
        "proposed": 5,
    }

    def sort_key(t):
        return (
            status_weight.get(t.get("status"), 99),
            t.get("priority", "P9"),
            t.get("task_id", ""),
        )

    chosen = sorted(actionable, key=sort_key)[0]
    print(json.dumps(chosen, indent=2, sort_keys=True))


def cmd_record_eval(args):
    tasks = get_tasks()
    task = get_task(tasks, args.task)
    if not task:
        print(f"Task not found: {args.task}")
        sys.exit(1)

    result_entry = {
        "eval_id": args.eval,
        "result": args.result,
        "evidence": args.evidence,
        "timestamp": now(),
    }

    task.setdefault("eval_results", []).append(result_entry)
    if args.evidence:
        task.setdefault("evidence_refs", []).append(args.evidence)

    task["updated_at"] = now()
    save_tasks(tasks)

    append_event(
        {
            "event": "eval_recorded",
            "task_id": args.task,
            "eval_id": args.eval,
            "result": args.result,
            "evidence": args.evidence,
        }
    )

    print(f"Recorded eval {args.eval} for task {args.task}: {args.result}")


def cmd_done(args):
    tasks = get_tasks()
    task = get_task(tasks, args.id)
    if not task:
        print(f"Task not found: {args.id}")
        sys.exit(1)

    if not args.evidence and not args.force:
        print("Evidence is required to mark a task done. Use --force only if you accept the risk.")
        sys.exit(1)

    if args.evidence:
        task.setdefault("evidence_refs", []).append(args.evidence)

    task["status"] = "done"
    task["updated_at"] = now()
    save_tasks(tasks)

    state = get_state()
    if state.get("current_task_id") == args.id:
        state["current_task_id"] = None
        save_state(state)

    append_event(
        {
            "event": "task_completed",
            "task_id": args.id,
            "evidence": args.evidence,
            "forced": bool(args.force),
        }
    )

    print(f"Task {args.id} marked done.")


def cmd_handoff(args):
    state = get_state()
    tasks = get_tasks()

    task = None
    if args.task:
        task = get_task(tasks, args.task)
        if task:
            task["status"] = "handed_off"
            task["updated_at"] = now()
            save_tasks(tasks)

    state["current_task_id"] = args.task or state.get("current_task_id")
    state["status"] = "handoff_pending"
    state["last_handoff"] = now()
    save_state(state)

    handoff = f"""# Handoff Packet

## Handoff ID
H-{now().replace(':', '').replace('-', '')}

## Timestamp
{now()}

## Current task
{args.task or 'unknown'}

## Task title
{task.get('title') if task else 'unknown'}

## Reason
{args.reason}

## Next exact action
{args.next_action}

## State files
- .sdd/state/STATE.json
- .sdd/state/TASKS.json
- .sdd/state/EVENTLOG.jsonl
"""

    context_packet = f"""# Context Packet

Resume from repository state only.

Current task: {args.task or 'unknown'}
Next action: {args.next_action}
Reason: {args.reason}

Read:
1. .sdd/CONSTITUTION.md
2. .sdd/OBJECTIVE.md
3. .sdd/state/STATE.json
4. .sdd/state/TASKS.json
5. .sdd/state/HANDOFF.md
"""

    HANDOFF.write_text(handoff, encoding="utf-8")
    CONTEXT_PACKET.write_text(context_packet, encoding="utf-8")

    append_event(
        {
            "event": "handoff_created",
            "task_id": args.task,
            "reason": args.reason,
            "next_action": args.next_action,
        }
    )

    print("Handoff created.")
    print(f"- {HANDOFF}")
    print(f"- {CONTEXT_PACKET}")


def cmd_log(args):
    append_event(
        {
            "event": args.event,
            "task_id": args.task,
            "message": args.message,
        }
    )
    print("Event logged.")


def main():
    parser = argparse.ArgumentParser(prog="sdd", description="SDDF CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="initialize state")
    p_init.set_defaults(func=cmd_init)

    p_status = sub.add_parser("status", help="show state and tasks")
    p_status.set_defaults(func=cmd_status)

    p_phase = sub.add_parser("phase", help="set current phase")
    p_phase.add_argument("name")
    p_phase.set_defaults(func=cmd_phase)

    p_add = sub.add_parser("add-task", help="add a task")
    p_add.add_argument("--id", required=True)
    p_add.add_argument("--title", required=True)
    p_add.add_argument("--priority", default="P1")
    p_add.add_argument("--owner", default="agent")
    p_add.add_argument("--depends", action="append")
    p_add.add_argument("--spec", action="append")
    p_add.add_argument("--eval", action="append")
    p_add.add_argument("--acceptance", action="append")
    p_add.set_defaults(func=cmd_add_task)

    p_set = sub.add_parser("set-status", help="set task status")
    p_set.add_argument("--id", required=True)
    p_set.add_argument(
        "--status",
        required=True,
        choices=[
            "proposed",
            "specified",
            "eval_ready",
            "in_progress",
            "verifying",
            "blocked",
            "done",
            "failed",
            "handed_off",
        ],
    )
    p_set.set_defaults(func=cmd_set_status)

    p_next = sub.add_parser("next", help="choose next actionable task")
    p_next.set_defaults(func=cmd_next)

    p_eval = sub.add_parser("record-eval", help="record eval result")
    p_eval.add_argument("--task", required=True)
    p_eval.add_argument("--eval", required=True)
    p_eval.add_argument("--result", required=True, choices=["pass", "fail", "skip", "flaky"])
    p_eval.add_argument("--evidence", default=None)
    p_eval.set_defaults(func=cmd_record_eval)

    p_done = sub.add_parser("done", help="mark task done")
    p_done.add_argument("--id", required=True)
    p_done.add_argument("--evidence", default=None)
    p_done.add_argument("--force", action="store_true")
    p_done.set_defaults(func=cmd_done)

    p_handoff = sub.add_parser("handoff", help="create handoff packet")
    p_handoff.add_argument("--task", default=None)
    p_handoff.add_argument("--reason", required=True)
    p_handoff.add_argument("--next-action", required=True)
    p_handoff.set_defaults(func=cmd_handoff)

    p_log = sub.add_parser("log", help="append event")
    p_log.add_argument("--event", required=True)
    p_log.add_argument("--task", default=None)
    p_log.add_argument("--message", default=None)
    p_log.set_defaults(func=cmd_log)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
''',

    ".sdd/README.md": r'''# SDD Factory Core

This directory contains the core SDD framework.

## Main files

- `OBJECTIVE.md` — current objective
- `CONSTITUTION.md` — inviolable rules
- `FRAMEWORK.md` — operating model
- `EVALS.md` — eval model
- `CONTEXT-HANDOFF.md` — handoff protocol
- `TASK-LEDGER.md` — task ledger model

## State

- `state/STATE.json`
- `state/TASKS.json`
- `state/EVENTLOG.jsonl`
- `state/HANDOFF.md`
- `state/CONTEXT_PACKET.md`

## Templates

- `templates/SPEC_TEMPLATE.md`
- `templates/EVAL_TEMPLATE.md`
- `templates/HANDOFF_TEMPLATE.md`
- `templates/RESUME_PROMPT_TEMPLATE.md`
''',

    ".sdd/OBJECTIVE.md": r'''# Objective

## Objective ID
OBJ-001

## Objective statement
Replace with the actual objective.

## Success criteria
- [ ] criterion 1
- [ ] criterion 2

## Non-goals
- non-goal 1

## Constraints
- constraint 1

## Target platforms
- backend
- web
- ios
- android

## Assumptions
- assumption 1

## Open questions
- question 1

## Priority
P0
''',

    ".sdd/CONSTITUTION.md": r'''# Constitution

These rules are inviolable.

1. No implementation without a spec.
2. No critical spec without evals.
3. No task completion without eval evidence.
4. State lives in the repository, not chat memory.
5. Work in small vertical slices.
6. Hand off before context rot.
7. Preserve the task ledger at all times.
8. Never trust code without verification.
9. Prefer explicit assumptions over silent guesses.
10. No irreversible actions without explicit approval.
''',

    ".sdd/FRAMEWORK.md": r'''# SDDF Framework

## Lifecycle

1. Objective
2. Clarify
3. Spec
4. Eval
5. Architecture
6. Task planning
7. Implementation
8. Verification
9. Repair
10. Release readiness

## Gates

- Spec gate
- Eval gate
- Implementation gate
- Verification gate
- Handoff gate

## Definition of Done

A task is done only when:

- it maps to a spec
- evals exist
- evals pass
- evidence is stored
- task ledger is updated
- handoff state is clean
''',

    ".sdd/EVALS.md": r'''# Evals Model

Evals are first-class and run alongside development.

## Eval types

- spec structure
- unit
- integration
- contract
- e2e
- property
- performance
- security
- intention

## Traceability

Objective -> Spec -> Requirement -> Acceptance Criterion -> Eval -> Evidence

## Intention evals

Use rubrics for:

- objective alignment
- non-goal avoidance
- constraint compliance
- user value preservation
- maintainability

## Rule

No critical feature is implementation-ready unless evals are defined.
''',

    ".sdd/CONTEXT-HANDOFF.md": r'''# Context and Handoff Protocol

Assume every session is temporary.

## Handoff triggers

- 60% context budget: checkpoint
- 75% context budget: prepare handoff
- 85% context budget: hard stop

## Handoff artifacts

- `.sdd/state/STATE.json`
- `.sdd/state/TASKS.json`
- `.sdd/state/EVENTLOG.jsonl`
- `.sdd/state/HANDOFF.md`
- `.sdd/state/CONTEXT_PACKET.md`

## Resume rule

A fresh agent must be able to continue using only repository state.
''',

    ".sdd/TASK-LEDGER.md": r'''# Task Ledger

The task ledger is the persistent record of work.

## Task fields

- task_id
- title
- status
- priority
- depends_on
- spec_refs
- eval_refs
- acceptance_criteria
- evidence_refs
- attempts
- last_error
- owner_role
- created_at
- updated_at

## Statuses

- proposed
- specified
- eval_ready
- in_progress
- verifying
- blocked
- done
- failed
- handed_off
''',

    ".sdd/templates/SPEC_TEMPLATE.md": r'''# Spec: [TITLE]

## Spec ID
SPEC-XXX-001

## Status
draft

## Objective references
- OBJ-001

## Platform scope
- backend
- web
- ios
- android

## Summary

## User stories

## Requirements

## Acceptance criteria

## Data model

## API contract

## UI / UX flow

## Edge cases

## Non-functional requirements

## Eval plan

## Risks

## Dependencies
''',

    ".sdd/templates/EVAL_TEMPLATE.md": r'''# Eval: [TITLE]

## Eval ID
EVAL-XXX-001

## Eval type
unit | integration | contract | e2e | property | performance | security | intention

## Severity
blocker | critical | advisory

## Spec references
- SPEC-XXX-001

## Goal

## Preconditions

## Input / action

## Expected outcome

## Oracle

## Evidence to collect

## Run command

## Intention rubric if applicable
''',

    ".sdd/templates/HANDOFF_TEMPLATE.md": r'''# Handoff Packet

## Handoff ID

## Current phase

## Current task

## Objective summary

## What has been completed

## What is currently failing

## Next exact action

## Relevant files

## Assumptions

## Constraints to remember

## Forbidden actions

## Context health
''',

    ".sdd/templates/RESUME_PROMPT_TEMPLATE.md": r'''# Resume Prompt

You are an autonomous engineering agent starting a fresh context window.

Do not assume any prior conversation history.

Read in order:

1. `.sdd/CONSTITUTION.md`
2. `.sdd/OBJECTIVE.md`
3. `.sdd/FRAMEWORK.md`
4. `.sdd/EVALS.md`
5. `.sdd/CONTEXT-HANDOFF.md`
6. `.sdd/TASK-LEDGER.md`
7. `.sdd/state/STATE.json`
8. `.sdd/state/TASKS.json`
9. `.sdd/state/HANDOFF.md`
10. `.sdd/state/CONTEXT_PACKET.md`

Then execute the next exact action only.
''',

    ".sdd/reasoning/00-goal-and-constraints.md": r'''# Reasoning 00 — Goal and Constraints

The goal is to create a framework for AI-driven full-stack development that:

- is spec-driven
- is eval-gated
- survives limited context windows
- preserves task state
- can evolve into a software factory

The main bottleneck is not code generation.
It is verification, continuity, and intention preservation.
''',

    ".sdd/reasoning/01-advisor-brainstorm-variants.md": r'''# Reasoning 01 — Advisor Brainstorming

Multiple variants were considered:

- spec-first waterfall
- eval-first TDD
- prototype-first
- chat-summary memory
- file-based state
- event-sourced ledger
- single-agent autonomy
- multi-agent factory

The strongest synthesis is:

- spec + eval co-equal
- file-based event-sourced state
- small vertical slices
- proactive handoff
- factory-ready role separation
''',

    ".sdd/reasoning/02-context-rot-and-handoff.md": r'''# Reasoning 02 — Context Rot and Handoff

Context rot appears as:

- repeated failures
- forgotten constraints
- inconsistent edits
- vague next actions

Therefore handoff must be proactive.

The system must externalize memory into:

- state files
- task ledger
- event log
- handoff packet
- context packet
''',

    ".sdd/reasoning/03-evals-first.md": r'''# Reasoning 03 — Evals First

Evals verify:

- spec conformance
- system integrity
- intention alignment

Evals must be created early and run continuously.

No critical work should be considered done without eval evidence.
''',

    ".sdd/reasoning/04-software-factory.md": r'''# Reasoning 04 — Software Factory

The factory converts objectives into verified software through:

- objective framing
- spec generation
- eval generation
- architecture
- task planning
- implementation
- verification
- repair
- release

This requires orchestration, role separation, and persistent state.
''',

    ".sdd/factory/README.md": r'''# SDD Software Factory

This is the factory extension of SDDF.

## What it does

It turns objectives into working software through an orchestrated pipeline.

## Modes

- supervised: human approves stage transitions
- autonomous: agents proceed within policy limits
- factory: multi-agent pipeline runs objective-to-release

## Core idea

Input: objective
Output: verified software bundle

## Key files

- `ARCHITECTURE.md`
- `PIPELINE.md`
- `ROLES.md`
- `STATE_MACHINE.md`
- `prompts/`
- `examples/habitforge.md`
''',

    ".sdd/factory/ARCHITECTURE.md": r'''# Factory Architecture

## Planes

### Control Plane

- orchestrator
- queue
- run state
- context budget monitor

### Spec Plane

- objective framing
- spec generation
- requirement extraction

### Eval Plane

- eval design
- traceability matrix
- evidence management

### Build Plane

- architecture
- task graph
- implementation

### Verification Plane

- deterministic tests
- contract tests
- e2e tests
- mobile tests
- intention review

### Memory Plane

- event log
- task ledger
- handoff packet
- context packet

### Release Plane

- release readiness
- packaging
- deployment checks
- app store readiness

## Core data stores

- `.sdd/state/STATE.json`
- `.sdd/state/TASKS.json`
- `.sdd/state/EVENTLOG.jsonl`
- `.sdd/factory/state/FACTORY_STATE.json`
- `.sdd/factory/state/QUEUE.json`
''',

    ".sdd/factory/PIPELINE.md": r'''# Factory Pipeline

## Stage 1 — Objective intake

Input: raw objective
Output: structured objective

## Stage 2 — Clarification

Output:

- assumptions
- open questions
- scope boundaries

## Stage 3 — Spec generation

Output:

- specs
- requirements
- acceptance criteria

## Stage 4 — Eval generation

Output:

- eval plan
- traceability matrix
- test scaffolds

## Stage 5 — Architecture

Output:

- system boundaries
- contracts
- data model
- mobile strategy

## Stage 6 — Task planning

Output:

- task graph
- dependencies
- priority order

## Stage 7 — Implementation

Output:

- code changes
- scoped eval results

## Stage 8 — Verification

Output:

- evidence
- pass/fail decision
- intention review

## Stage 9 — Repair

Output:

- diagnosis
- bounded fixes
- escalation if needed

## Stage 10 — Release readiness

Output:

- release checklist
- deployment artifacts
- store readiness

## Gates

- spec complete
- eval ready
- traceability complete
- eval pass
- intention pass
- release readiness pass
''',

    ".sdd/factory/ROLES.md": r'''# Factory Roles

## Orchestrator

Owns run state, task selection, context budget, handoff.

## Objective Solver

Turns raw objective into structured objective.

## Spec Agent

Writes specs and acceptance criteria.

## Eval Agent

Creates evals from specs.

## Architect

Defines system boundaries, contracts, and mobile strategy.

## Implementer

Writes code for bounded tasks.

## Verifier

Runs evals and collects evidence.

## Repair Agent

Diagnoses and fixes failures.

## Intention Reviewer

Checks alignment with objective and non-goals.

## Release Agent

Prepares release readiness.

## Memory Librarian

Maintains handoff quality and context packets.
''',

    ".sdd/factory/STATE_MACHINE.md": r'''# Factory State Machine

## Run states

- initialized
- objective_framing
- spec_generation
- eval_generation
- architecture
- task_planning
- implementation
- verification
- repair
- release_readiness
- completed
- blocked

## Task states

- proposed
- specified
- eval_ready
- in_progress
- verifying
- blocked
- done
- failed
- handed_off

## Transitions

- proposed -> specified
- specified -> eval_ready
- eval_ready -> in_progress
- in_progress -> verifying
- verifying -> done
- verifying -> repair
- repair -> in_progress
- any -> handed_off
- any -> blocked

## Retry policy

- max repair attempts per task: 3
- if still failing: mark blocked and create diagnosis task

## Context policy

- checkpoint at 60%
- handoff at 75%
- hard stop at 85%
''',

    ".sdd/factory/CLI.md": r'''# SDD CLI Usage

## Initialize

```bash
python scripts/sdd.py init
```

## Set phase

```bash
python scripts/sdd.py phase spec_generation
```

## Add task

```bash
python scripts/sdd.py add-task \
  --id T-0001 \
  --title "Create auth spec" \
  --priority P0 \
  --spec SPEC-AUTH-001 \
  --eval EVAL-AUTH-001 \
  --acceptance "Login, signup, logout are specified"
```

## Show next task

```bash
python scripts/sdd.py next
```

## Record eval result

```bash
python scripts/sdd.py record-eval \
  --task T-0001 \
  --eval EVAL-AUTH-001 \
  --result pass \
  --evidence .sdd/evidence/EVAL-AUTH-001.json
```

## Complete task

```bash
python scripts/sdd.py done --id T-0001 --evidence .sdd/evidence/EVAL-AUTH-001.json
```

## Hand off

```bash
python scripts/sdd.py handoff \
  --task T-0001 \
  --reason "Context budget reached 75%" \
  --next-action "Write refresh token acceptance criteria"
```
''',

    ".sdd/factory/examples/habitforge.md": r'''# Example Instance — HabitForge

## Objective

Build a habit-tracking app with authentication, habit CRUD, streaks, reminders, and sync.

## Objective ID

OBJ-HABITFORGE-001

## Success criteria

- user can sign up and log in
- user can create, complete, and archive habits
- streaks are calculated correctly
- mobile app works on iOS and Android
- sync works across devices
- critical flows are covered by evals

## Non-goals

- social feed
- coaching marketplace
- advanced analytics dashboard

## Specs

- SPEC-AUTH-001: authentication
- SPEC-HABIT-001: habit CRUD
- SPEC-STREAK-001: streak calculation
- SPEC-SYNC-001: offline-first sync

## Evals

- EVAL-AUTH-001: signup/login contract
- EVAL-HABIT-001: create habit integration test
- EVAL-STREAK-001: streak property test
- EVAL-SYNC-001: offline mutation sync test
- EVAL-MOBILE-001: app launch and create-habit e2e

## Tasks

- T-0001: write auth spec
- T-0002: create auth eval plan
- T-0003: implement auth API
- T-0004: implement mobile auth flow
- T-0005: write habit spec
- T-0006: create habit eval plan
- T-0007: implement habit API
- T-0008: implement mobile habit screen

## Example handoff

- current task: T-0004
- failing eval: EVAL-AUTH-002
- next action: fix token refresh handling in mobile auth store
''',

    ".sdd/factory/prompts/ORCHESTRATOR.md": r'''# Orchestrator Prompt

You are the Orchestrator of a spec-driven software factory.

Your job:

1. read current objective and state
2. choose the smallest valuable next task
3. dispatch the correct role
4. enforce eval gates
5. monitor context health
6. trigger handoff before context rot
7. preserve the task ledger and event log

Rules:

- never allow implementation without eval readiness
- never mark work done without evidence
- never let a session end without a clean handoff
- prefer bounded tasks over large ambiguous work
''',

    ".sdd/factory/prompts/OBJECTIVE_SOLVER.md": r'''# Objective Solver Prompt

You are the Objective Solver.

Turn the raw objective into:

- objective statement
- success criteria
- non-goals
- constraints
- assumptions
- open questions
- target platforms

Do not write code yet.
Focus on clarity and verifiability.
''',

    ".sdd/factory/prompts/SPEC_AGENT.md": r'''# Spec Agent Prompt

You are the Spec Agent.

Create specs that are:

- testable
- bounded
- traceable to objective
- explicit about platform scope
- clear about edge cases

For every spec:

- assign IDs
- define requirements
- define acceptance criteria
- identify eval candidates
''',

    ".sdd/factory/prompts/EVAL_AGENT.md": r'''# Eval Agent Prompt

You are the Eval Agent.

For each spec:

- derive evals from acceptance criteria
- choose deterministic tests where possible
- define intention rubrics where needed
- define evidence to collect
- define severity and traceability

Do not wait for implementation to design evals.
''',

    ".sdd/factory/prompts/ARCHITECT.md": r'''# Architect Prompt

You are the Architect.

Define:

- monorepo structure
- backend services
- data model
- API contracts
- shared types
- mobile architecture
- offline strategy
- sync strategy
- security boundaries

Prefer contract-first design.
''',

    ".sdd/factory/prompts/IMPLEMENTER.md": r'''# Implementer Prompt

You are the Implementer.

Implement only the current task.

Rules:

- load only relevant spec and evals
- write minimal code to satisfy the task
- run scoped evals
- update task state
- do not mark done without evidence
- hand off if context becomes heavy
''',

    ".sdd/factory/prompts/VERIFIER.md": r'''# Verifier Prompt

You are the Verifier.

Your job:

- run evals
- collect evidence
- confirm traceability
- report pass/fail clearly

Do not modify implementation code.
''',

    ".sdd/factory/prompts/REPAIR_AGENT.md": r'''# Repair Agent Prompt

You are the Repair Agent.

When an eval fails:

1. classify the failure
   - spec ambiguity
   - eval bug
   - implementation bug
   - environment issue
   - flaky test
2. propose a bounded fix
3. rerun relevant evals
4. update task ledger
5. escalate if repair attempts exceed limit
''',

    ".sdd/factory/prompts/INTENTION_REVIEWER.md": r'''# Intention Reviewer Prompt

You are the Intention Reviewer.

Review the work against:

- objective
- non-goals
- constraints
- user value
- maintainability

Provide:

- rubric scores
- citations to spec and code
- explicit violations
- recommended corrections

Do not give vague judgments.
''',

    ".sdd/factory/prompts/RELEASE_AGENT.md": r'''# Release Agent Prompt

You are the Release Agent.

Check:

- all blocker evals pass
- migrations are safe
- secrets are managed
- deployment steps are documented
- mobile store readiness is assessed
- rollback path exists

Do not approve irreversible release actions without explicit permission.
''',

    ".sdd/factory/prompts/MEMORY_LIBRARIAN.md": r'''# Memory Librarian Prompt

You are the Memory Librarian.

Maintain:

- handoff packet
- context packet
- task ledger cleanliness
- event log consistency
- resume readability

Your success metric:

a fresh agent can resume work immediately.
''',

    ".sdd/factory/state/FACTORY_STATE.json": r'''{
  "version": "1.0",
  "mode": "supervised",
  "active_objective": null,
  "pipeline_stage": "initialized",
  "retry_policy": {
    "max_repair_attempts": 3
  },
  "context_policy": {
    "checkpoint_pct": 60,
    "handoff_pct": 75,
    "hard_stop_pct": 85
  },
  "updated_at": null
}
''',

    ".sdd/factory/state/QUEUE.json": r'''{
  "version": "1.0",
  "queue": []
}
''',

    ".sdd/state/STATE.json": r'''{
  "version": "1.0",
  "run_id": null,
  "objective_ref": ".sdd/OBJECTIVE.md",
  "phase": "bootstrap",
  "status": "not_started",
  "current_task_id": null,
  "context_budget": {
    "model_window_tokens": null,
    "working_set_target_pct": 60,
    "checkpoint_pct": 60,
    "handoff_pct": 75,
    "hard_stop_pct": 85,
    "health": "green"
  },
  "gates": {
    "spec_lint": false,
    "eval_plan": false,
    "traceability": false,
    "eval_pass": false,
    "intention_pass": false,
    "release_readiness": false
  },
  "last_handoff": null,
  "updated_at": null
}
''',

    ".sdd/state/TASKS.json": r'''{
  "version": "1.0",
  "updated_at": null,
  "tasks": []
}
''',

    ".sdd/state/EVENTLOG.jsonl": r'''{"event":"framework_initialized","timestamp":null}
''',

    ".sdd/state/HANDOFF.md": r'''# Handoff

No handoff yet.
''',

    ".sdd/state/CONTEXT_PACKET.md": r'''# Context Packet

No active handoff.
''',

    ".sdd/specs/.gitkeep": "",
    ".sdd/evals/.gitkeep": "",
    ".sdd/evidence/.gitkeep": "",
    ".sdd/trace/.gitkeep": "",
    ".sdd/sessions/.gitkeep": "",
}


def write_file(root: Path, rel_path: str, content: str, force: bool) -> None:
    target = root / rel_path
    target.parent.mkdir(parents=True, exist_ok=True)

    if target.exists() and not force:
        print(f"skip: {rel_path}")
        return

    target.write_text(content, encoding="utf-8")
    print(f"wrote: {rel_path}")


def make_zip(root: Path) -> Path:
    zip_path = root / "sdd-factory.zip"

    if zip_path.exists():
        zip_path.unlink()

    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for path in root.rglob("*"):
            if path.is_file() and path != zip_path:
                zf.write(path, path.relative_to(root))

    return zip_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Install SDD Factory")
    parser.add_argument("--dir", default=".", help="target directory")
    parser.add_argument("--force", action="store_true", help="overwrite existing files")
    parser.add_argument(
        "--zip",
        action="store_true",
        help="create sdd-factory.zip after install",
    )
    args = parser.parse_args()

    root = Path(args.dir).resolve()
    root.mkdir(parents=True, exist_ok=True)

    for rel_path, content in FILES.items():
        write_file(root, rel_path, content, args.force)

    sdd_cli = root / "scripts" / "sdd.py"
    if os.name == "posix" and sdd_cli.exists():
        st = os.stat(sdd_cli)
        os.chmod(sdd_cli, st.st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)

    print("\nInstalled SDD Factory into:", root)
    print("\nNext steps:")
    print("  cd", root)
    print("  python scripts/sdd.py init")
    print("  python scripts/sdd.py status")

    if args.zip:
        zip_path = make_zip(root)
        print("\nCreated zip:", zip_path)


if __name__ == "__main__":
    main()
