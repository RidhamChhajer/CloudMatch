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
    review_acknowledged: bool = False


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
        if self.estimated_seconds > self.executable.resources.timeout_seconds:
            raise ValueError(f"Node {self.id}: estimated work exceeds its runtime timeout")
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


class DataTariff(Contract):
    outbound_usd_per_gib: float = Field(ge=0, le=1000)
    return_usd_per_gib: float = Field(ge=0, le=1000)
    source_url: str = Field(min_length=8, max_length=2048)
    observed_at: str

    @model_validator(mode="after")
    def evidence(self):
        from urllib.parse import urlsplit
        from datetime import datetime, timezone
        url=urlsplit(self.source_url)
        if url.scheme != "https" or not url.hostname or url.username or url.password:
            raise ValueError("Tariff evidence needs an HTTPS URL without credentials; it is not fetched automatically")
        observed=datetime.fromisoformat(self.observed_at.replace("Z","+00:00"))
        if observed.tzinfo is None or (datetime.now(timezone.utc)-observed).total_seconds() < 0:
            raise ValueError("Tariff observations need a timezone and must not be in the future")
        return self


class ExternalData(Contract):
    id: str = Field(pattern=r"^[a-z][a-z0-9_-]{0,63}$")
    provider: Literal["aws","gcp","azure","ibm"]
    region: str = Field(pattern=r"^[a-z0-9-]{1,64}$")
    country_code: str | None = Field(None,pattern=r"^[A-Z]{2}$")
    node_ids: list[str] = Field(default_factory=list,max_length=100)
    read_gib_per_part: float = Field(ge=0,le=1000000)
    write_gib_per_part: float = Field(0,ge=0,le=1000000)
    tariffs: dict[str,DataTariff] = Field(default_factory=dict,max_length=32)
    storage_request_usd_per_run: float | None = Field(None,ge=0,le=1000000)

    @model_validator(mode="after")
    def bindings(self):
        import re
        if len(set(self.node_ids))!=len(self.node_ids) or any(not re.fullmatch(r"[a-z][a-z0-9_-]{0,63}",node) for node in self.node_ids):
            raise ValueError("Data node bindings must be unique workflow identifiers")
        if any(not re.fullmatch(r"(?:aws|gcp|azure|ibm):[a-z0-9-]{1,64}",target) for target in self.tariffs):
            raise ValueError("Tariff destinations must use provider:region identifiers")
        return self



class TaskSubmission(Contract):
    name: str = Field(min_length=1, max_length=120)
    objective: str = Field(min_length=10, max_length=4000)
    asset_ids: list[str] = Field(default_factory=list, max_length=16)
    container: ContainerJob | None = None
    workflow: WorkflowGraph | None = None
    intact_alternative: ContainerJob | None = None
    equivalent_work_confirmed: bool = False
    program_id: str | None = Field(None, pattern=r"^[a-z][a-z0-9_-]{0,63}$")
    parameters: dict = Field(default_factory=dict)
    allowed_countries: list[str] = Field(default_factory=list, max_length=20)
    profile_attempt_ids: list[str] = Field(default_factory=list,max_length=32)
    external_data: list[ExternalData] = Field(default_factory=list,max_length=32)
    maximum_compute_usd: float | None = Field(None,gt=0)
    optimization: Literal["cost", "time", "balanced"] = "cost"
    time_value_usd_per_hour: float | None = Field(None, gt=0, le=100000)
    maximum_total_usd: float | None = Field(None, gt=0)
    deadline_seconds: int | None = Field(None, ge=60, le=604800)

    @model_validator(mode="after")
    def bounded(self):
        if len(set(self.profile_attempt_ids)) != len(self.profile_attempt_ids) or any(not value or len(value)>36 for value in self.profile_attempt_ids):
            raise ValueError("Profile attempt IDs must be unique bounded identifiers")
        if len({d.id for d in self.external_data}) != len(self.external_data):
            raise ValueError("External data IDs must be unique")
        if self.intact_alternative and any(d.node_ids for d in self.external_data):
            raise ValueError("Equivalent variants require data declarations applicable to every part, not variant-specific node IDs")
        if self.intact_alternative:
            if not self.equivalent_work_confirmed or not (self.container and self.container.independent_items or self.workflow):
                raise ValueError("An intact alternative requires independent items or a workflow and explicit same-work confirmation")
            if self.intact_alternative.independent_items:
                raise ValueError("The intact alternative must be one finite invocation")
        elif self.equivalent_work_confirmed:
            raise ValueError("Same-work confirmation needs an executable intact alternative")
        if self.optimization == "balanced" and self.time_value_usd_per_hour is None:
            raise ValueError("Balanced planning requires an explicit value for an hour of saved time")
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




class ResponseContract(BaseModel):
    model_config = ConfigDict(extra="allow")


class ErrorDetail(ResponseContract):
    code: str | None = None
    message: str


class ErrorResponse(ResponseContract):
    error: ErrorDetail


class AssignmentResponse(ResponseContract):
    node_id: str
    candidate_id: str
    provider: str
    region: str
    compute_usd: float
    execution_ready: bool
    evidence: dict


class PlanSnapshotResponse(ResponseContract):
    title: str | None = None
    assignments: list[AssignmentResponse] | None = None
    compute_usd: float | None = None
    estimated_seconds_excluding_transfer: float | None = None
    allocatable: bool | None = None
    allocation_blockers: list[str] | None = None
    comparison_id: str | None = None
    expires_at: str | None = None
    variant: str | None = None
    optimization: str | None = None
    unknown_costs: list[str] | None = None


class PlanResponse(ResponseContract):
    id: str
    snapshot: PlanSnapshotResponse


class AnalysisResponse(ResponseContract):
    status: str
    graph: WorkflowGraph | dict | None = None
    questions: list[dict] = Field(default_factory=list)
    requirements_review: dict | None = None


class TaskResponse(ResponseContract):
    id: str
    name: str
    status: str
    specification: TaskSubmission | dict | None = None
    analysis: AnalysisResponse | None = None
    plans: list[PlanResponse] = Field(default_factory=list)
    parts: list[dict] = Field(default_factory=list)
    current_comparison_id: str | None = None
    approved_plan_id: str | None = None


class ExclusionResponse(ResponseContract):
    candidate_id: str
    reason: str
    node_ids: list[str]
    affected_parts: int


class CompareResponse(ResponseContract):
    task: TaskResponse
    rejected: list[dict]
    exclusion_summary: list[ExclusionResponse] = Field(default_factory=list)
    message: str


class TaskSummaryResponse(ResponseContract):
    id: str
    name: str
    status: str
    created_at: str
    family: str | None = None
    kind: Literal["workflow","historical"]
