"""The ComputeCarbon 200-task benchmark as an Inspect AI evaluation.

Uses the same tasks (benchmarks/tasks_200.jsonl) and the same deterministic graders as
run_benchmark.py, so Inspect runs and harness runs are comparable. Two-step "agent"
tasks run both steps, feeding the first answer into the second.

Examples (needs the provider's key in the environment; each run is billed by the provider):
    inspect eval benchmarks/inspect_task.py --model openai/gpt-4.1-mini
    inspect eval benchmarks/inspect_task.py --model anthropic/claude-haiku-4-5 -T category=finance
    inspect eval benchmarks/inspect_task.py --model mockllm/model --limit 5     # free smoke test
Token usage and latency are in Inspect's log; energy is added afterwards with EcoLogits
(modeled) by scripts/import_inspect_log.py.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from inspect_ai import Task, task
from inspect_ai.dataset import Sample
from inspect_ai.model import ChatMessageUser
from inspect_ai.scorer import Score, Target, accuracy, scorer, stderr
from inspect_ai.solver import Generate, TaskState, solver, system_message

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from run_benchmark import SYSTEM, grade  # noqa: E402


def _samples(category: str | None):
    for line in (HERE / "tasks_200.jsonl").read_text().splitlines():
        if not line.strip():
            continue
        t = json.loads(line)
        if category and t["category"] != category:
            continue
        steps = t.get("steps") or [t["prompt"]]
        yield Sample(id=t["id"], input=steps[0], target=json.dumps(t["answer"]),
                     metadata={"task": t, "category": t["category"]})


@solver
def multi_step():
    async def solve(state: TaskState, generate: Generate) -> TaskState:
        steps = state.metadata["task"].get("steps") or [state.metadata["task"]["prompt"]]
        state = await generate(state)
        for step in steps[1:]:
            state.messages.append(ChatMessageUser(content=step.replace("{prev}", state.output.completion)))
            state = await generate(state)
        return state
    return solve


@scorer(metrics=[accuracy(), stderr()])
def deterministic_grader():
    async def score(state: TaskState, target: Target) -> Score:
        q = grade(state.metadata["task"], state.output.completion or "")
        return Score(value=1.0 if q >= 1.0 else 0.0, answer=(state.output.completion or "")[:400],
                     metadata={"quality": q, "category": state.metadata["category"]})
    return score


@task
def computecarbon_200(category: str | None = None):
    return Task(dataset=list(_samples(category)), solver=[system_message(SYSTEM), multi_step()],
                scorer=deterministic_grader())
