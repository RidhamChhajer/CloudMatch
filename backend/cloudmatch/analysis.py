"""Evidence-led analysis: missing executables never become invented runnable work."""
import yaml
from pydantic import TypeAdapter
from .decomposition import Program, decompose


def load_programs(directory):
    path = directory / "programs.yaml"
    programs = TypeAdapter(list[Program]).validate_python(yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else [])
    if len({program.id for program in programs}) != len(programs):
        raise ValueError("Approved program identifiers must be unique")
    return {program.id: program for program in programs}


def analyze(submission, assets, programs):
    facts = [{"source": "inspected_asset", "asset_id": asset.id, "sha256": asset.sha256, "version_id": asset.version_id, "inspection": asset.inspection,
        "country_code": getattr(asset, "country_code", None)} for asset in assets]
    if submission.container or submission.workflow:
        from .schemas import WorkflowGraph, WorkflowNode, Executable
        if submission.workflow:
            graph = submission.workflow
        else:
            container = submission.container
            executable = Executable(**container.model_dump(exclude={"estimated_seconds", "independent_items", "independence_confirmed"}))
            if container.independent_items:
                nodes = [WorkflowNode(id=f"item-{index + 1}", label=f"Work item {index + 1}: {item}"[:120], task_type="job",
                    executable=executable.model_copy(update={"command": [item if arg == "{item}" else arg for arg in executable.command]}),
                    estimated_seconds=container.estimated_seconds) for index, item in enumerate(container.independent_items)]
                graph = WorkflowGraph(strategy="native-independent-items/1", nodes=nodes)
            else:
                graph = WorkflowGraph(strategy="native-container/1", nodes=[WorkflowNode(id="job", label=submission.name, task_type="job", executable=executable, estimated_seconds=container.estimated_seconds)])
        return {"version": 1, "status": "ready_to_compare", "classification": {"family": "container", "source": "submitted_executable_contract"},
            "facts": facts, "questions": [], "graph": graph.model_dump(mode="json"), "graph_sha256": graph.fingerprint(),
            "decomposition_reason": "Generated one executable part per supplied independent item; independence is developer-declared, not inferred from code" if graph.strategy == "native-independent-items/1" else "Using the submitted workflow contract" if submission.workflow else "Kept intact: no safe decomposition contract was supplied",
            "limitations": ["Native containers run intact unless a supported workflow declares valid stages; no arbitrary semantic splitting.", "Native jobs manage external inputs/outputs themselves; completion is provider-confirmed, not a verified CloudMatch artifact."]}
    questions = []
    program = programs.get(submission.program_id)
    if not program:
        questions.append({"field": "program_id", "message": "Select an operator-approved program containing your actual processing/model code. A written objective alone cannot supply executable semantics."})
    if len(assets) != 1:
        questions.append({"field": "asset_ids", "message": "This release needs one inspected dataset. Put model/supporting files in the approved program image."})
    elif assets[0].status != "verified" or not assets[0].version_id:
        questions.append({"field": "asset_ids", "message": "Wait for dataset inspection or replace the rejected/quarantined asset."})
    elif program and (assets[0].inspection or {}).get("format") != program.input_format:
        questions.append({"field": "asset_ids", "message": f"This program requires an inspected {program.input_format.upper()} dataset."})
    if questions:
        return {"version": 1, "status": "needs_information", "facts": facts, "questions": questions, "graph": None}
    try:
        graph = decompose(program, assets[0], {**program.default_parameters, **submission.parameters})
    except ValueError as error:
        return {"version": 1, "status": "needs_information", "facts": facts, "questions": [{"field": "parameters", "message": str(error)}], "graph": None}
    return {"version": 1, "status": "ready_to_compare", "classification": {"family": program.family, "source": "operator_approved_program", "program_id": program.id},
        "facts": facts, "questions": [], "graph": graph.model_dump(mode="json"), "graph_sha256": graph.fingerprint(),
        "limitations": ["Registered program stages define semantics; arbitrary programs are not split automatically.", "Stage timings are operator estimates until measured profiles are available."]}
