import {test, expect, type Page} from "@playwright/test";
const csv = "n\n1\n2\n3\n";
async function fixture(page: Page, oidc = false, awsOnly = false) {
  const state = {starts: 0, uploaded: false, status: "ready_to_compare", task: undefined as any, projectReads: [] as string[]};
  const executable = {image: "registry.example/worker@sha256:" + "a".repeat(64), command: ["python", "-m", "program"], resources: {cpu_cores: 1, memory_gb: 2, timeout_seconds: 900}};
  const nodes = [{id: "prepare", label: "Prepare dataset", task_type: "preparation", inputs: {dataset: {asset_id: "asset", node_id: null}}, outputs: {data: {format: "csv", maximum_bytes: 1000}}, depends_on: [], estimated_seconds: 30, executable}, {id: "integrate", label: "Create final report", task_type: "integration", inputs: {data: {node_id: "prepare", output: "data"}}, outputs: {result: {format: "json", maximum_bytes: 1000}}, depends_on: [], estimated_seconds: 30, executable}];
  const plan = {id: "plan", snapshot: {recommended: true, peak_parallel_workers: 1, compute_footprint: {vcpu_seconds: 120, gib_seconds: 240, basis: "Isolated declared fixture"}, placement_summary: "2 clouds; 2 executable parts; 1 peak concurrent worker", recommendation_reason: "Lowest estimated CPU/RAM cost among generated alternatives", title: "Configured workflow", comparison_id: "comparison", assignments: nodes.map((node, i) => ({node_id: node.id, provider: i ? "gcp" : "aws", region: "region", candidate_id: (i ? "gcp" : "aws") + ":region", compute_usd: .001, execution_ready: true, evidence: {source: "public_price_api", observed_at: "2026-11-12T00:00:00Z", executor: "configured_definition_matches", source_url: null}})), compute_usd: .002, estimated_seconds_excluding_transfer: 120, expires_at: "2099-01-01T00:00:00Z", graph_sha256: "test-only", allocatable: true, allocation_blockers: [] as string[], unknown_costs: ["Transfer and storage"], cost_scope: "CPU and memory only", budget_status: "not_set", deadline_status: "not_set", timing_source: "Operator estimates", method: "Bounded list scheduling", baselines: [{provider: "aws", compute_usd: .003, estimated_seconds_excluding_transfer: 120, global_parallelism: 2}], transfers: []}};
  if (awsOnly) {
    plan.snapshot.allocatable = false;
    plan.snapshot.allocation_blockers = ["Compatible cloud execution configuration is not verified"];
    plan.snapshot.assignments[1].execution_ready = false;
  }
  const task = () => ({...state.task, status: state.status, approved_plan_id: state.starts ? "plan" : null, plans: state.status === "planned" || state.starts ? [plan] : [], parts: state.starts ? nodes.map((node, i) => ({id: "part-" + i, position: i + 1, node_key: node.id, status: state.status === "succeeded" ? "succeeded" : "running", attempts: []})) : [], completed_parts: state.status === "succeeded" ? 2 : 0, result_available: state.status === "succeeded"});
  await page.route("https://objects.example/**", route => route.fulfill({status: 200, headers: {"access-control-allow-origin": "*", "access-control-allow-headers": "*", "content-disposition": 'attachment; filename="result.json"'}, contentType: "application/json", body: '{"sum":6}'}));
  await page.route("**/api/v1/**", async route => {
    const request = route.request(), path = new URL(request.url()).pathname.replace("/api/v1", "");
    if (path === "/auth/config") return route.fulfill({json: {mode: oidc ? "oidc" : "local_key", login_url: "/api/v1/auth/login"}});
    if (path === "/auth/me") return route.fulfill({json: {csrf_token: "csrf", projects: [{id: "a", role: "administrator"}, {id: "b", role: "administrator"}]}});
    if (oidc) {expect(request.headers()["x-project-id"]).toMatch(/^[ab]$/); expect(request.headers()["x-api-key"]).toBeUndefined(); state.projectReads.push(request.headers()["x-project-id"]);}
    if (path === "/connections") return route.fulfill({json: {mode: "disabled", templates: [], connections: [], worker_callback_configured: false}});
    if (path === "/programs") return route.fulfill({json: [{id: "company-program", name: "Company batch processor", family: "batch", input_format: "csv"}]});
    if (path === "/assets" && request.method() === "POST") {expect(request.postDataJSON().sha256).toMatch(/^[a-f0-9]{64}$/); return route.fulfill({status: 201, json: {id: "asset", upload_url: "https://objects.example/upload", headers: {"Content-Type": "application/octet-stream"}}});}
    if (path === "/assets/asset/finalize") {state.uploaded = true; return route.fulfill({json: {id: "asset", status: "verified"}});}
    if (path === "/tasks" && request.method() === "POST") {
      const specification = request.postDataJSON();
      if (specification.asset_ids.length) expect(state.uploaded).toBe(true);
      state.status = specification.program_id || specification.container || specification.workflow ? "ready_to_compare" : "needs_information";
      state.task = {id: "task", name: specification.name, specification, created_at: "2026-11-12T00:00:00Z", analysis: {status: state.status, classification: specification.container ? {family:"container"} : specification.program_id ? {family: "batch"} : undefined, graph: specification.workflow ? specification.workflow : specification.container?.independent_items?.length ? {nodes: specification.container.independent_items.map((item: string, i: number) => ({...nodes[0], id: `item-${i+1}`, label: `Work item ${i+1}: ${item}`, inputs: {}, outputs: {}, executable: {...specification.container, command: specification.container.command.map((arg: string) => arg === "{item}" ? item : arg)}}))} : specification.program_id || specification.container ? {nodes} : null, questions: specification.program_id || specification.container ? [] : [{field: "program_id", message: "Select an approved program containing your actual model or processing code."}], facts: []}};
      return route.fulfill({status: 201, json: task()});
    }
    if (path === "/tasks") return route.fulfill({json: state.task ? [{...task(), family: state.task.analysis.classification?.family || null, kind: "workflow"}] : []});
    if (path === "/tasks/task") return route.fulfill({json: task()});
    if (path === "/tasks/task/compare") {state.status = "planned"; return route.fulfill({json: {task: task(), message: "No cloud jobs started."}});}
    if (path === "/tasks/task/approve") {expect(request.postDataJSON()).toEqual({plan_id: "plan", review_acknowledged: true}); state.starts++; state.status = "running"; return route.fulfill({json: task()});}
    if (path === "/tasks/task/outputs/result") return route.fulfill({json: {url: "https://objects.example/result"}});
    return route.fulfill({status: 404, json: {error: {message: "Unexpected isolated test request: " + path}}});
  });
  return state;
}
async function fill(page: Page) {
  await page.goto("/?view=new");
  await page.getByLabel("Task source", {exact:true}).click();
  await page.getByRole("option", {name:"Registered program and dataset",exact:true}).click();
  await page.getByLabel("Task name", {exact: true}).fill("Quarterly processing");
  await page.getByLabel("Desired outcome", {exact: true}).fill("Process each input and return the combined report");
}

test("real file intake, generated dependency view, explicit approval and final download", async ({page}) => {
  const errors: string[] = []; page.on("pageerror", error => errors.push(error.message));
  const state = await fixture(page);
  await fill(page);
  await page.getByLabel("Approved program or model", {exact: true}).click();
  await page.getByRole("option", {name: "Company batch processor · batch", exact: true}).click();
  await page.getByLabel("Task dataset", {exact: true}).setInputFiles({name: "input.csv", mimeType: "text/csv", buffer: Buffer.from(csv)});
  await expect(page.getByLabel("Number of parts", {exact: true})).toHaveCount(0);
  await page.getByRole("button", {name: "Analyze task", exact: true}).click();
  await expect(page.getByRole("heading", {name: "Generated workflow", exact: true})).toBeVisible();
  await expect(page.getByText("After: prepare", {exact: true})).toBeVisible();
  expect(state.starts).toBe(0);
  await page.getByRole("button", {name: "Compare plans", exact: true}).click();
  await expect(page.getByText("No parallel overlap in this plan.", {exact: true})).toBeVisible();
  await expect(page.getByText("Requested compute footprint:", {exact: false})).toBeVisible();
  await page.getByRole("button", {name: "Review plan", exact: true}).click();
  await page.getByRole("button", {name: "Allocate workflow", exact: true}).click();
  await expect(page.getByRole("dialog")).toContainText("not an invoice cap");
  await expect(page.getByRole("button", {name: "Go back", exact: true})).toBeFocused();
  await page.keyboard.press("Escape"); expect(state.starts).toBe(0);
  await page.getByRole("button", {name: "Allocate workflow", exact: true}).click();
  await page.getByRole("dialog").getByRole("button", {name: "Allocate workflow", exact: true}).click();
  await expect(page.getByRole("heading", {name: "Approved allocation", exact: true})).toBeVisible();
  expect(state.starts).toBe(1);
  state.status = "succeeded"; await page.reload();
  await expect(page.getByRole("heading", {name: "Your combined result is ready", exact: true})).toBeVisible();
  const waiting = page.waitForEvent("download"); await page.getByRole("button", {name: "Download result", exact: true}).click();
  expect((await waiting).suggestedFilename()).toBe("result.json");
  expect(errors).toEqual([]);
});

test("missing programs produce actionable questions and mobile intake stays readable", async ({page}) => {
  const state = await fixture(page);
  await page.setViewportSize({width: 390, height: 844});
  await page.goto("/?view=new");
  await page.getByLabel("Task source", {exact:true}).click();
  await page.getByRole("option", {name:"Registered program and dataset",exact:true}).click();
  await page.getByRole("button", {name: "Analyze task", exact: true}).click();
  await expect(page.getByLabel("Task name", {exact: true})).toBeFocused();
  await page.getByLabel("Task name", {exact: true}).fill("Model campaign");
  await page.getByLabel("Desired outcome", {exact: true}).fill("Train our model with independent configurations");
  await page.screenshot({path: "outputs/workflow-intake-mobile.png", fullPage: true});
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await page.getByRole("button", {name: "Analyze task", exact: true}).click();
  await expect(page.getByRole("heading", {name: "What this task still needs", exact: true})).toBeVisible();
  await expect(page.getByText("Select an approved program containing your actual model or processing code.", {exact: true})).toBeVisible();
  expect(state.starts).toBe(0); expect(state.uploaded).toBe(false);
  await page.getByRole("button", {name: "Revise task", exact: true}).click();
  await expect(page.getByLabel("Task name", {exact: true})).toHaveValue("Model campaign");
});

test("project changes require discarding a draft and never send it to another project", async ({page}) => {
  const state = await fixture(page, true);
  await page.goto("/");
  await page.getByLabel("Project", {exact: true}).click(); await page.getByRole("option", {name: "a", exact: true}).click();
  await page.getByRole("navigation", {name: "Workspace navigation"}).getByRole("link", {name: "New task", exact: true}).click();
  await page.getByLabel("Task name", {exact: true}).fill("Project A private draft");
  await page.getByLabel("Project", {exact: true}).click(); await page.getByRole("option", {name: "b", exact: true}).click();
  await expect(page.getByRole("dialog")).toBeVisible(); await page.keyboard.press("Escape");
  await expect(page.getByLabel("Task name", {exact: true})).toHaveValue("Project A private draft");
  expect(state.projectReads.every(value => value === "a")).toBe(true);
  await page.getByLabel("Project", {exact: true}).click(); await page.getByRole("option", {name: "b", exact: true}).click();
  await page.getByRole("dialog").getByRole("button", {name: "Change project", exact: true}).click();
  await page.getByRole("navigation", {name: "Workspace navigation"}).getByRole("link", {name: "New task", exact: true}).click();
  await expect(page.getByLabel("Task name", {exact: true})).toHaveValue("");
  expect(state.task).toBeUndefined(); expect(state.starts).toBe(0);
});


test("developer container intake needs no dataset and protects an unfinished command", async ({page}) => {
  const state=await fixture(page);
  await page.goto("/?view=new");
  await page.getByLabel("Task name",{exact:true}).fill("Existing Python job");
  await page.getByLabel("Desired outcome",{exact:true}).fill("Run our finite processing program against its own storage");
  await page.getByRole("button",{name:"Analyze task",exact:true}).click();
  await expect(page.getByLabel("Container image digest",{exact:true})).toBeFocused();
  await page.getByLabel("Container image digest",{exact:true}).fill("registry.example/company/app@sha256:"+"b".repeat(64));
  await page.getByLabel("Run command — one argument per line",{exact:true}).fill("python\nmain.py");
  await expect(page.getByLabel("Task dataset",{exact:true})).toHaveCount(0);
  await page.getByRole("navigation",{name:"Workspace navigation"}).getByRole("link",{name:"Tasks",exact:true}).click();
  await expect(page.getByRole("dialog")).toBeVisible();await page.keyboard.press("Escape");
  await expect(page.getByLabel("Run command — one argument per line",{exact:true})).toHaveValue("python\nmain.py");
  await page.getByRole("button",{name:"Analyze task",exact:true}).click();
  await expect(page.getByRole("heading",{name:"Generated workflow",exact:true})).toBeVisible();
  expect(state.task.specification.asset_ids).toEqual([]); expect(state.task.specification.container.command).toEqual(["python","main.py"]);
  expect(state.starts).toBe(0);expect(state.uploaded).toBe(false);
});

test("workspace connection secrets are masked and disconnect requires confirmation", async ({page}) => {
  await fixture(page,true);
  let saved:any;let disconnects=0;
  await page.route("**/api/v1/auth/config",route=>route.fulfill({json:{mode:"oidc",workspace_clouds:true,login_url:"/api/v1/auth/login"}}));
  await page.route("**/api/v1/accounts",route=>{if(route.request().method()==="POST"){saved=route.request().postDataJSON();return route.fulfill({status:201,json:{id:"account"}});}return route.fulfill({json:saved?[{id:"account",name:"My AWS",provider:"aws",region:"ap-south-1",enabled:true,state:"check_required",configuration:{deployment:{},artifact_bucket:""}}]:[]});});
  await page.route("**/api/v1/accounts/account/disconnect",route=>{disconnects++;return route.fulfill({json:{}});});
  await page.goto("/");await page.getByLabel("Project",{exact:true}).click();await page.getByRole("option",{name:"a",exact:true}).click();
  await page.getByRole("navigation",{name:"Workspace navigation"}).getByRole("link",{name:"Cloud connections",exact:true}).click();
  for(const [label,value] of Object.entries({"Connection name":"My AWS","Region":"ap-south-1","ECS cluster":"owned","Base task definition":"base","Container name":"worker","Subnet IDs (comma separated)":"subnet-owned","Security group IDs (comma separated)":"sg-owned","Access key ID":"owned-key","Secret access key":"private-value"}))await page.getByLabel(label,{exact:true}).fill(value);
  await expect(page.getByLabel("Secret access key",{exact:true})).toHaveAttribute("type","password");
  await page.getByRole("button",{name:"Save connection",exact:true}).click();await expect(page.getByText("My AWS",{exact:true})).toBeVisible();
  expect(saved.credentials.secret_access_key).toBe("private-value");await expect(page.getByLabel("Secret access key",{exact:true})).toHaveValue("");
  await page.getByRole("button",{name:"Disconnect",exact:true}).click();await page.keyboard.press("Escape");expect(disconnects).toBe(0);
  await page.setViewportSize({width:390,height:844});
  await page.screenshot({path:"outputs/cloud-connections-mobile.png",fullPage:true});
  const overflow = await page.evaluate(()=>Array.from(document.querySelectorAll("main input, main button, main article, main section")).filter(node=>node.getBoundingClientRect().right>innerWidth).map(node=>({tag:node.tagName,id:node.id,class:node.className,right:node.getBoundingClientRect().right})));
  expect(overflow).toEqual([]);
});


test("repository builds require a separate paid confirmation before an image can be used", async ({page}) => {
  await fixture(page,true);
  let build:any;let starts=0;
  await page.route("**/api/v1/accounts",route=>route.fulfill({json:[{id:"build-account",name:"My Google project",provider:"gcp",enabled:true,configuration:{build_repository:"asia-south1-docker.pkg.dev/owned/programs"}}]}));
  await page.route("**/api/v1/builds",route=>{if(route.request().method()==="POST"){const specification=route.request().postDataJSON();build={id:"build",status:"review",specification,result_image:null,error:null};return route.fulfill({status:201,json:build});}return route.fulfill({json:build?[build]:[]});});
  await page.route("**/api/v1/builds/build/approve",route=>{starts++;build.status="queued";return route.fulfill({json:build});});
  await page.goto("/");await page.getByLabel("Project",{exact:true}).click();await page.getByRole("option",{name:"a",exact:true}).click();
  await page.getByRole("navigation",{name:"Workspace navigation"}).getByRole("link",{name:"New task",exact:true}).click();
  await page.getByLabel("Task source",{exact:true}).click();await page.getByRole("option",{name:"Git repository",exact:true}).click();
  await page.getByLabel("Your Google Cloud build account",{exact:true}).click();await page.getByRole("option",{name:"My Google project",exact:true}).click();
  await page.getByLabel("GitHub repository URL",{exact:true}).fill("https://github.com/company/application");await page.getByLabel("Commit SHA",{exact:true}).fill("a".repeat(40));
  await page.getByRole("button",{name:"Prepare build review",exact:true}).click();await expect(page.getByRole("button",{name:"Review build charges",exact:true})).toBeVisible();expect(starts).toBe(0);
  await page.getByRole("button",{name:"Review build charges",exact:true}).click();await expect(page.getByRole("dialog")).toContainText("not allocate");await page.keyboard.press("Escape");expect(starts).toBe(0);
  await page.getByRole("button",{name:"Review build charges",exact:true}).click();await page.getByRole("dialog").getByRole("button",{name:"Start cloud build",exact:true}).click();expect(starts).toBe(1);
  build.status="succeeded";build.result_image="asia-south1-docker.pkg.dev/owned/programs/cloudmatch@sha256:"+"b".repeat(64);
  await page.getByRole("button",{name:"Refresh builds",exact:true}).click();await page.getByRole("button",{name:"Use built image",exact:true}).click();await expect(page.getByLabel("Container image digest",{exact:true})).toHaveValue(build.result_image);
});


test("IBM connection can be saved with a masked key without launching jobs", async ({page}) => {
  const state = await fixture(page, true);
  let saved: any;
  await page.route("**/api/v1/auth/config", route => route.fulfill({json: {mode: "oidc", workspace_clouds: true, login_url: "/api/v1/auth/login"}}));
  await page.route("**/api/v1/accounts", route => {
    if (route.request().method() === "POST") {
      saved = route.request().postDataJSON();
      return route.fulfill({status: 201, json: {id: "ibm-account"}});
    }
    return route.fulfill({json: saved ? [{id: "ibm-account", name: saved.name, provider: "ibm", region: "us-south", enabled: true, state: "check_required", configuration: {deployment: saved.deployment}}] : []});
  });
  await page.goto("/");
  await page.getByLabel("Project", {exact: true}).click();
  await page.getByRole("option", {name: "a", exact: true}).click();
  await page.getByRole("navigation").getByRole("link", {name: "Cloud connections", exact: true}).click();
  await expect(page.getByText("Cloud connections are optional for recommendations.", {exact: false})).toBeVisible();
  await page.getByLabel("Cloud provider", {exact: true}).click();
  await page.getByRole("option", {name: "IBM Cloud", exact: true}).click();
  for (const [label, value] of Object.entries({"Connection name": "My IBM", "Region": "us-south", "Code Engine project ID": "12345678-1234-1234-1234-123456789abc", "Base Code Engine job name": "base", "IBM Cloud API key": "private-ibm-test-key"})) await page.getByLabel(label, {exact: true}).fill(value);
  await expect(page.getByLabel("IBM Cloud API key", {exact: true})).toHaveAttribute("type", "password");
  await page.getByRole("button", {name: "Save connection", exact: true}).click();
  await expect(page.getByText("My IBM", {exact: true})).toBeVisible();
  expect(saved.provider).toBe("ibm");
  expect(saved.credentials).toEqual({api_key: "private-ibm-test-key"});
  await expect(page.getByLabel("IBM Cloud API key", {exact: true})).toHaveValue("");
  expect(state.starts).toBe(0);
  await page.setViewportSize({width: 390, height: 844});
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
});


test("independent item intake validates the contract and generates reviewable parts", async ({page}) => {
  const state = await fixture(page);
  await page.goto("/?view=new");
  await page.getByLabel("Task name", {exact: true}).fill("Process independent batches");
  await page.getByLabel("Desired outcome", {exact: true}).fill("Allocate independent processing batches at lower cost");
  await page.getByLabel("Container image digest", {exact: true}).fill("registry.example/program@sha256:"+"a".repeat(64));
  await page.getByLabel("Run command — one argument per line", {exact: true}).fill("python\nprocess.py\n{item}");
  await page.getByLabel("Independent work items (optional)", {exact: true}).fill("batch-a\nbatch-b");
  await page.getByRole("button", {name: "Analyze task", exact: true}).click();
  await expect(page.getByText("Confirm independence and include {item} as one complete argument after the executable.", {exact: true})).toBeVisible();
  expect(state.task).toBeUndefined();
  await page.getByLabel("These items can run independently", {exact: true}).check();
  await page.getByRole("button", {name: "Analyze task", exact: true}).click();
  await expect(page.getByRole("heading", {name: "Work item 1: batch-a", exact: true})).toBeVisible();
  await expect(page.getByRole("heading", {name: "Work item 2: batch-b", exact: true})).toBeVisible();
  expect(state.task.specification.container.independent_items).toEqual(["batch-a", "batch-b"]);
  expect(state.starts).toBe(0);
});


test("workload manifest import preserves workflow and explicit planning preferences", async ({page}) => {
  const state=await fixture(page);
  await page.goto("/?view=new");
  await page.getByLabel("Task source",{exact:true}).click();
  await page.getByRole("option",{name:"Workload manifest (JSON)",exact:true}).click();
  const image="registry.example/app@sha256:"+"a".repeat(64);
  const manifest={name:"Manifest workload",objective:"Allocate two declared business stages",optimization:"balanced",time_value_usd_per_hour:25,parameters:{},asset_ids:[],allowed_countries:[],maximum_total_usd:null,deadline_seconds:null,workflow:{version:1,strategy:"company-workflow/1",nodes:[{id:"prepare",label:"Prepare contracts",task_type:"job",inputs:{},outputs:{},depends_on:[],estimated_seconds:60,executable:{image,command:["prepare"],protocol:"native-v1",resources:{cpu_cores:1,memory_gb:2,timeout_seconds:600}}}],final_outputs:{}}};
  await page.getByLabel("Workload manifest",{exact:true}).setInputFiles({name:"workload.json",mimeType:"application/json",buffer:Buffer.from(JSON.stringify(manifest))});
  await expect(page.getByLabel("Task name",{exact:true})).toHaveValue("Manifest workload");
  await expect(page.getByLabel("Value of one hour saved (USD)",{exact:true})).toHaveValue("25");
  await page.getByRole("button",{name:"Analyze task",exact:true}).click();
  await expect(page.getByRole("heading",{name:"Prepare contracts",exact:true})).toBeVisible();
  expect(state.task.specification.workflow.nodes[0].executable.command).toEqual(["prepare"]);
  expect(state.task.specification.optimization).toBe("balanced");
  expect(state.starts).toBe(0);
});


test("a late manifest read cannot populate another project's draft", async ({page}) => {
  await page.addInitScript(()=>{
    const original=Blob.prototype.text;
    Blob.prototype.text=function(){const read=original.call(this);return new Promise<string>(resolve=>{(window as any).finishManifest=()=>read.then(resolve);});};
  });
  await fixture(page,true);
  await page.goto("/");
  await page.getByLabel("Project",{exact:true}).click();await page.getByRole("option",{name:"a",exact:true}).click();
  await page.getByRole("navigation").getByRole("link",{name:"New task",exact:true}).click();
  await page.getByLabel("Task source",{exact:true}).click();await page.getByRole("option",{name:"Workload manifest (JSON)",exact:true}).click();
  await page.getByLabel("Workload manifest",{exact:true}).setInputFiles({name:"private-a.json",mimeType:"application/json",buffer:Buffer.from(JSON.stringify({name:"Private project A",objective:"Must stay in the original project"}))});
  await page.getByLabel("Project",{exact:true}).click();await page.getByRole("option",{name:"b",exact:true}).click();
  await page.getByRole("dialog").getByRole("button",{name:"Change project",exact:true}).click();
  await page.evaluate(()=>{(window as any).finishManifest();});
  await page.getByRole("navigation").getByRole("link",{name:"New task",exact:true}).click();
  await expect(page.getByLabel("Task name",{exact:true})).toHaveValue("");
  await expect(page.getByLabel("Desired outcome",{exact:true})).toHaveValue("");
});


test("unconnected plan opens setup without authorizing execution", async ({page}) => {
  const state = await fixture(page, false, true);
  await fill(page);
  await page.getByLabel("Approved program or model", {exact: true}).click();
  await page.getByRole("option", {name: /^Company batch processor/}).click();
  await page.getByRole("button", {name: "Analyze task", exact: true}).click();
  await page.getByRole("button", {name: "Compare plans", exact: true}).click();
  await page.getByRole("button", {name: "Review plan", exact: true}).click();
  await page.getByRole("button", {name: "Set up clouds to run", exact: true}).click();
  await expect(page.getByRole("dialog")).toContainText("Google Cloud / region");
  await expect(page.getByRole("dialog")).not.toContainText("AWS / region");
  await page.getByRole("button", {name: "Open cloud connections", exact: true}).click();
  await expect(page.getByRole("heading", {name: "Connect your execution destinations.", exact: true})).toBeVisible();
  expect(state.starts).toBe(0);
});


test("empty comparison error preserves the saved task and explains recovery", async ({page}) => {
  const state = await fixture(page);
  await fill(page);
  await page.getByLabel("Approved program or model", {exact: true}).click();
  await page.getByRole("option", {name: /^Company batch processor/}).click();
  await page.getByRole("button", {name: "Analyze task", exact: true}).click();
  await page.route("**/api/v1/tasks/task/compare", route => route.fulfill({status: 503, body: ""}));
  await page.getByRole("button", {name: "Compare plans", exact: true}).click();
  await expect(page.getByRole("alert").filter({hasText: "Server request failed (503)"})).toContainText("Your saved task is preserved.");
  await expect(page.getByRole("heading", {name: "Generated workflow", exact: true})).toBeVisible();
  expect(state.starts).toBe(0);
});
