from typing import Literal
from graphlib import TopologicalSorter, CycleError
import hashlib
import json
from pydantic import BaseModel, ConfigDict, Field, model_validator


class WorkloadInput(BaseModel):
    """Internal resource contract retained by the provider and price clients."""
    name: str
    container_image: str
    cpu_cores: float = Field(1, gt=0, le=64)
    memory_gb: float = Field(2, gt=0, le=512)
    estimated_minutes: int = Field(1, ge=1)
    command: list[str] = Field(default_factory=list)
    protocol: Literal["artifact-v1", "native-v1"] = "artifact-v1"
    estimated_seconds: int = Field(60, ge=1, le=86400)
    timeout_seconds: int = Field(900, ge=1, le=86400)


class ApproveInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    plan_id: str = Field(min_length=1, max_length=36)


class ReconcileInput(BaseModel):
    provider_job_id: str = Field(min_length=1, max_length=1024)


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class OutputDigest(Contract):
    size_bytes: int = Field(gt=0, le=100 * 1024 * 1024)
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class WorkerLogs(Contract):
    text: str = Field(max_length=32768)
    truncated: bool = False


class Resources(Contract):
    cpu_cores: float = Field(1, gt=0, le=64)
    memory_gb: float = Field(2, gt=0, le=512)
    timeout_seconds: int = Field(900, ge=1, le=86400)
    gpu_count: int = Field(0, ge=0, le=8)


class Executable(Contract):
    # A mutable image tag is never sufficient for an approved execution.
    image: str = Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._:/-]*@sha256:[a-f0-9]{64}$", max_length=512)
    command: list[str] = Field(min_length=1, max_length=32)
    protocol: Literal["artifact-v1", "native-v1"] = "artifact-v1"
    resources: Resources = Field(default_factory=Resources)

    @model_validator(mode="after")
    def safe_command(self):
        if any(not part or len(part) > 2048 or "\x00" in part for part in self.command):
            raise ValueError("Executable commands need bounded nonempty argument strings")
        return self


class ArtifactContract(Contract):
    format: Literal["json", "jsonl", "csv", "binary"]
    maximum_bytes: int = Field(gt=0, le=1024 * 1024 * 1024)


class InputBinding(ArtifactContract):
    asset_id: str | None = Field(None, min_length=1, max_length=36)
    node_id: str | None = Field(None, pattern=r"^[a-z][a-z0-9_-]{0,63}$")
    output: str | None = Field(None, pattern=r"^[a-z][a-z0-9_-]{0,63}$")

    @model_validator(mode="after")
    def exactly_one_source(self):
        if (self.asset_id is not None) == (self.node_id is not None) or (self.node_id is not None) != (self.output is not None):
            raise ValueError("An input needs either one asset or one node/output reference")
        return self


class WorkflowNode(Contract):
    id: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,63}$")
    label: str = Field(min_length=1, max_length=120)
    task_type: Literal["job", "preparation", "batch", "training", "evaluation", "integration"]
    executable: Executable
    inputs: dict[str, InputBinding] = Field(default_factory=dict, max_length=32)
    outputs: dict[str, ArtifactContract] = Field(default_factory=dict, max_length=32)
    depends_on: list[str] = Field(default_factory=list, max_length=100)
    parameters: dict = Field(default_factory=dict)
    estimated_seconds: int = Field(ge=1, le=86400)
    timing_source: Literal["operator_estimate", "measured_profile"] = "operator_estimate"

    @model_validator(mode="after")
    def port_names(self):
        import re
        if self.executable.protocol == "artifact-v1" and not self.outputs:
            raise ValueError("Artifact workers must declare verified outputs")
        if self.executable.protocol == "native-v1" and self.parameters:
            raise ValueError("Native configuration must be explicit in command arguments or the cloud runtime profile; artifact parameters are not consumed")
        if self.executable.protocol == "native-v1" and (self.inputs or self.outputs):
            raise ValueError("Native jobs use their own external storage; artifact ports need artifact-v1")
        if any(not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}", name) for name in (*self.inputs, *self.outputs)):
            raise ValueError("Artifact ports need simple bounded identifiers")
        # Reuse the same parameter bounds as intake, including nested values.
        TaskSubmission(name="Node", objective="Validate node parameters", parameters=self.parameters)
        return self


class WorkflowGraph(Contract):
    version: Literal[1] = 1
    strategy: str = Field(min_length=1, max_length=100)
    nodes: list[WorkflowNode] = Field(min_length=1, max_length=100)
    final_outputs: dict[str, InputBinding] = Field(default_factory=dict, max_length=16)

    def predecessors(self):
        return {node.id: set(node.depends_on) | {binding.node_id for binding in node.inputs.values() if binding.node_id} for node in self.nodes}

    @model_validator(mode="after")
    def valid_graph(self):
        nodes = {node.id: node for node in self.nodes}
        if len(nodes) != len(self.nodes):
            raise ValueError("Workflow node identifiers must be unique")
        parents = self.predecessors()
        for identifier, dependencies in parents.items():
            if not dependencies.issubset(nodes):
                raise ValueError(f"Node {identifier} depends on an unknown node")
        try:
            tuple(TopologicalSorter(parents).static_order())
        except CycleError as error:
            raise ValueError("Workflow dependencies contain a cycle") from error
        for binding in [binding for node in self.nodes for binding in node.inputs.values()] + list(self.final_outputs.values()):
            if binding.node_id:
                source = nodes.get(binding.node_id)
                output = source.outputs.get(binding.output) if source else None
                if not output or output.format != binding.format or output.maximum_bytes > binding.maximum_bytes:
                    raise ValueError("Artifact reference is missing or its format/size contract is incompatible")
        if any(binding.asset_id is not None for binding in self.final_outputs.values()):
            raise ValueError("Final outputs must be produced by executable nodes")
        required = {binding.node_id for binding in self.final_outputs.values()}
        if not self.final_outputs:
            if any(node.executable.protocol != "native-v1" for node in self.nodes):
                raise ValueError("Artifact workflows require final outputs")
            required = set(nodes)
        pending = list(required)
        while pending:
            for parent in parents[pending.pop()]:
                if parent not in required:
                    required.add(parent); pending.append(parent)
        if required != set(nodes):
            raise ValueError("Every executable node must contribute to a final output")
        return self

    def fingerprint(self):
        raw = json.dumps(self.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), allow_nan=False)
        return hashlib.sha256(raw.encode()).hexdigest()


class ContainerJob(Executable):
    protocol: Literal["native-v1"] = "native-v1"
    estimated_seconds: int = Field(60, ge=1, le=86400)
    independent_items: list[str] = Field(default_factory=list, max_length=32)
    independence_confirmed: bool = False

    @model_validator(mode="after")
    def independent_contract(self):
        if self.independent_items:
            if not self.independence_confirmed or self.command.count("{item}") != 1 or self.command[0] == "{item}":
                raise ValueError("Independent items require confirmed independence and one complete {item} argument after the executable")
            if any(not item.strip() or len(item) > 2048 or "\x00" in item for item in self.independent_items):
                raise ValueError("Work items must be bounded nonempty literal identifiers")
            if len(set(self.independent_items)) != len(self.independent_items):
                raise ValueError("Duplicate work items would execute twice; supply unique identifiers")
        elif "{item}" in self.command or self.independence_confirmed:
            raise ValueError("Supply independent items or remove the independent-item contract")
        return self

    @model_validator(mode="after")
    def timing(self):
        if self.estimated_seconds > self.resources.timeout_seconds:
            raise ValueError("Estimated work cannot exceed the configured timeout")
        return self


class TaskSubmission(Contract):
    name: str = Field(min_length=1, max_length=120)
    objective: str = Field(min_length=10, max_length=4000)
    asset_ids: list[str] = Field(default_factory=list, max_length=16)
    container: ContainerJob | None = None
    workflow: WorkflowGraph | None = None
    program_id: str | None = Field(None, pattern=r"^[a-z][a-z0-9_-]{0,63}$")
    parameters: dict = Field(default_factory=dict)
    allowed_countries: list[str] = Field(default_factory=list, max_length=20)
    maximum_total_usd: float | None = Field(None, gt=0)
    deadline_seconds: int | None = Field(None, ge=60, le=604800)

    @model_validator(mode="after")
    def bounded(self):
        if sum(value is not None for value in (self.container, self.workflow, self.program_id)) > 1:
            raise ValueError("Choose a container, workflow or registered program")
        if (self.container or self.workflow) and self.parameters:
            raise ValueError("Program parameters apply to registered programs; native jobs use explicit command arguments and cloud runtime configuration")
        if self.workflow and any(node.executable.protocol != "native-v1" for node in self.workflow.nodes):
            raise ValueError("Submitted developer workflows currently support native nodes; verified artifacts require a registered program")
        if (self.container or self.workflow) and self.asset_ids:
            raise ValueError("Developer jobs currently use external storage references in their run settings; uploaded datasets use registered programs")
        if not self.name.strip() or not self.objective.strip():
            raise ValueError("Task name and objective cannot be blank")
        self.name, self.objective = self.name.strip(), self.objective.strip()
        if len(set(self.asset_ids)) != len(self.asset_ids):
            raise ValueError("An asset may only be attached once")
        if any(len(code) != 2 or not code.isalpha() or not code.isupper() for code in self.allowed_countries):
            raise ValueError("Use uppercase two-letter country codes")
        try:
            raw = json.dumps(self.parameters, allow_nan=False)
        except (ValueError, TypeError, RecursionError) as error:
            raise ValueError("Parameters must be finite JSON values") from error
        if len(raw.encode()) > 16384:
            raise ValueError("Parameters exceed 16 KiB; attach a versioned asset for large inputs")
        pending = [(self.parameters, 0)]
        while pending:
            value, depth = pending.pop()
            if depth > 16:
                raise ValueError("Parameters exceed the nesting limit")
            children = value.values() if isinstance(value, dict) else value if isinstance(value, list) else ()
            pending.extend((child, depth + 1) for child in children)
        return self


