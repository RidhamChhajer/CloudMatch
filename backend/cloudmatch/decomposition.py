"""Deterministic strategies for operator-approved, artifact-protocol programs."""
from math import ceil
from typing import Literal
from pydantic import Field, model_validator
from .schemas import Contract, Executable, ArtifactContract, WorkflowNode, WorkflowGraph, InputBinding


class Stage(Contract):
    executable: Executable
    estimated_seconds: int = Field(ge=1, le=86400)

    @model_validator(mode="after")
    def fits_runtime(self):
        if self.estimated_seconds > self.executable.resources.timeout_seconds:
            raise ValueError("Stage estimate exceeds the declared runtime limit")
        return self


class Program(Contract):
    id: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,63}$")
    name: str = Field(min_length=1, max_length=120)
    family: Literal["batch", "experiments"]
    input_format: Literal["csv", "json"]
    prepared: ArtifactContract
    result: ArtifactContract
    model: ArtifactContract | None = None
    stages: dict[str, Stage]
    records_per_batch: int = Field(5000, ge=1, le=50000)
    maximum_parallelism: int = Field(8, ge=1, le=32)
    default_parameters: dict = Field(default_factory=dict)

    @model_validator(mode="after")
    def complete(self):
        from .schemas import TaskSubmission
        TaskSubmission(name="Program", objective="Validate approved program defaults", parameters=self.default_parameters)
        required = {"prepare", "process", "integrate"} if self.family == "batch" else {"prepare", "train", "evaluate", "integrate"}
        if set(self.stages) != required:
            raise ValueError("Program must declare exactly the stages for its supported family")
        if self.family == "experiments" and self.result.format != "json":
            raise ValueError("Experiment comparison results must use JSON")
        if self.family == "experiments" and (not self.model or self.model.format != "binary"):
            raise ValueError("Experiment programs must declare the bounded binary model output")
        return self


def decompose(program, asset, parameters):
    """The registered program owns business semantics; the broker owns the DAG."""
    nodes = []
    def bind(node, output, contract):
        return InputBinding(node_id=node, output=output, **contract.model_dump())
    def add(identifier, role, task_type, inputs, outputs, params=None):
        stage = program.stages[role]
        nodes.append(WorkflowNode(id=identifier, label=identifier.replace("-", " ").title(), task_type=task_type,
            executable=stage.executable, estimated_seconds=stage.estimated_seconds, inputs=inputs, outputs=outputs,
            parameters={"role": role, "configuration": parameters.get("configuration", {}), **(params or {})}))
    source = InputBinding(asset_id=asset.id, format=program.input_format, maximum_bytes=asset.size_bytes)
    if program.family == "batch":
        if set(parameters) - {"configuration"}:
            raise ValueError("Batch tasks accept configuration only; partitioning is automatic")
        inspection = asset.inspection or {}
        count = inspection.get("records") if program.input_format == "csv" else inspection.get("entries")
        if not isinstance(count, int) or count < 1 or inspection.get("container", "list") != "list":
            raise ValueError("Batch input must be a nonempty inspected record collection")
        count = min(program.maximum_parallelism, ceil(count / program.records_per_batch))
        outputs = {f"batch_{index}": program.prepared for index in range(count)}
        add("prepare", "prepare", "preparation", {"dataset": source}, outputs, {"batches": count})
        results = {}
        for index in range(count):
            identifier = f"batch-{index + 1}"
            add(identifier, "process", "batch", {"data": bind("prepare", f"batch_{index}", program.prepared)}, {"result": program.result})
            results[f"result_{index}"] = bind(identifier, "result", program.result)
    else:
        if set(parameters) - {"configuration", "trials"}:
            raise ValueError("Experiment tasks accept configuration and independent trial settings")
        trials = parameters.get("trials", [])
        if not isinstance(trials, list) or not 1 <= len(trials) <= min(24, program.maximum_parallelism) or any(not isinstance(trial, dict) for trial in trials):
            raise ValueError("Provide bounded independent trial configuration objects")
        add("prepare", "prepare", "preparation", {"dataset": source}, {"dataset": program.prepared})
        results = {}
        model = program.model
        for index, trial in enumerate(trials):
            identifier = f"trial-{index + 1}"
            data = bind("prepare", "dataset", program.prepared)
            add(identifier, "train", "training", {"dataset": data}, {"model": model}, {"trial": trial})
            evaluation = f"evaluate-{index + 1}"
            add(evaluation, "evaluate", "evaluation", {"dataset": data, "model": bind(identifier, "model", model)}, {"metrics": program.result}, {"trial": trial})
            results[f"trial_{index}"] = bind(evaluation, "metrics", program.result)
    add("integrate", "integrate", "integration", results, {"result": program.result})
    return WorkflowGraph(strategy=f"{program.family}/1", nodes=nodes, final_outputs={"result": bind("integrate", "result", program.result)})
