export type Template = {id: string; provider: string; region: string; name: string; image: string; cpu_cores: number; memory_gb: number; protocol: string | null; revision: string};
export type Connection = {provider: string; state: string; configured: boolean; execution_enabled: boolean; regions: string[]; message: string};
export type Connections = {mode: string; connections: Connection[]; templates: Template[]; worker_callback_configured: boolean; broker_country: string};
export type Program = {id: string; name: string; family: string; input_format: string};
export type Submission = {profile_attempt_ids?: string[]; external_data?: unknown[]; maximum_compute_usd?: number | null; optimization?: "cost" | "time" | "balanced"; time_value_usd_per_hour?: number | null; name: string; objective: string; asset_ids: string[]; program_id: string | null; parameters: Record<string, unknown>; allowed_countries: string[]; maximum_total_usd: number | null; deadline_seconds: number | null; container?: {independent_items?: string[]; independence_confirmed?: boolean; image: string; command: string[]; protocol: "native-v1"; resources: {cpu_cores: number; memory_gb: number; timeout_seconds: number; gpu_count: number}; estimated_seconds: number}; intact_alternative?: Submission["container"]; equivalent_work_confirmed?: boolean; workflow?: unknown};
export type Artifact = {id: string; name: string; size_bytes: number; reserved_bytes: number; status: string; created_at: string};
export type Attempt = {id: string; number: number; status: string; candidate_id: string; provider_job_id: string | null; error: string | null; created_at: string; started_at: string | null; finished_at: string | null};
export type Part = {id: string; position: number; node_key: string; status: string; attempts: Attempt[]};
export type WorkflowNode = {id: string; label: string; task_type: string; inputs: Record<string, {asset_id: string | null; node_id: string | null; output: string | null}>; outputs: Record<string, {format: string; maximum_bytes: number}>; depends_on: string[]; estimated_seconds: number; executable: {image: string; command: string[]; resources: {cpu_cores: number; memory_gb: number; timeout_seconds: number}}};
export type Assignment = {profile_evidence?: {attempt_ids: string[]; median_seconds: number; minimum_seconds: number; maximum_seconds: number; basis: string} | null; requested_resources?: {cpu_cores: number; memory_gb: number} | null; allocated_resources?: {cpu_cores: number; memory_gb: number} | null; node_id: string; candidate_id: string; provider: string; region: string; compute_usd: number; estimated_start_seconds: number; estimated_finish_seconds: number; execution_ready: boolean; placement_reason?: string; evidence: {provider_timeout_seconds?: number | null; source: string; observed_at: string; source_url: string | null; executor: string}};
export type Plan = {id: string; snapshot: {allocated_compute_footprint?: {vcpu_seconds: number; gib_seconds: number}; maximum_total_usd?: number | null; image_verification?: string; ranking_basis?: string; known_modeled_usd?: number; maximum_compute_usd?: number | null; compute_cap_status?: string; data_economics?: {edges?: {data_id:string;node_id:string;source:string;destination:string;read_gib:number;write_gib:number;modeled_usd:number|null;source_url:string|null;observed_at:string|null;evidence:string}[]; modeled_data_usd: number; coverage: string; missing: string[]; scope: string}; source_local_comparison?: {compute_saving_usd: number; moved_gib: number; break_even_usd_per_gib: number | null; basis: string} | null; variant?: string; execution_graph?: {nodes: WorkflowNode[]}; decomposition_comparison_limit?: string; same_work_comparison?: {basis: string; intact_compute_usd: number; compute_delta_usd: number; elapsed_delta_seconds: number; vcpu_seconds_delta: number} | null; optimization?: string; requires_review_acknowledgement?: boolean; planning_assumptions?: {startup_seconds_per_part: number; concurrency_limit: number; timing_basis: string}; exclusion_summary?: {candidate_id: string; reason: string; affected_parts: number; node_ids: string[]}[]; recommended?: boolean; placement_summary?: string; recommendation_reason?: string; peak_parallel_workers?: number; compute_footprint?: {vcpu_seconds: number; gib_seconds: number; basis: string}; title: string; comparison_id: string; estimated_savings?: {baseline_provider: string; compute_usd: number; percent: number | null; scope: string} | null; assignments: Assignment[]; compute_usd: number; estimated_seconds_excluding_transfer: number; expires_at: string; graph_sha256: string; allocatable: boolean; allocation_blockers: string[]; unknown_costs: string[]; cost_scope: string; budget_status: string; deadline_status: string; deadline_seconds?: number | null; deadline_slack_seconds?: number | null; timing_source: string; method: string; baselines: {execution_ready?: boolean; provider: string; compute_usd: number; estimated_seconds_excluding_transfer: number; global_parallelism: number}[]; transfers: {from_node: string; to_node: string; maximum_bytes: number}[]}};
export type Task = {current_comparison_id?: string | null; id: string; name: string; specification: Submission | null; analysis: {requirements_review?: {optimization: string; maximum_total_usd: number | null; deadline_seconds: number | null; allowed_countries: string[]; broker_country: string | null; description_evaluation: string}; decomposition_reason?: string; status: string; classification?: {family: string}; questions: {field: string; message: string}[]; facts: {asset_id: string; inspection: Record<string, unknown>}[]; graph: {nodes: WorkflowNode[]} | null; limitations?: string[]} | null; status: string; approved_plan_id: string | null; created_at: string; finished_at: string | null; parts?: Part[]; plans?: Plan[]; completed_parts?: number; result_available?: boolean};
export type Historical = {id: string; name: string; created_at: string; status: string; outputs: {name: string; media_type: string}[]};
export type TaskSummary = Pick<Task, "id" | "name" | "status" | "created_at"> & {family: string | null; kind: "workflow" | "historical"};
export type AuthState = {workspace_clouds?: boolean; mode: string; login_url: string | null; signed_in: boolean; projects: {id: string; role: string}[]};
let authState: AuthState | undefined;
let authLoad: Promise<AuthState> | undefined;
let csrf = "", project = "";

export function initializeSession(): Promise<AuthState> {
  if (!authLoad) authLoad = (async () => {
    const configuration = await read<{mode: string; login_url: string | null}>(await fetch("/api/v1/auth/config", {signal: AbortSignal.timeout(10000)}));
    authState = {...configuration, signed_in: false, projects: []};
    if (configuration.mode === "oidc") {
      const response = await fetch("/api/v1/auth/me", {signal: AbortSignal.timeout(10000)});
      if (response.ok) {
        const me = await response.json(); csrf = me.csrf_token;
        authState = {...authState, signed_in: true, projects: me.projects};
        if (me.projects.length === 1) project = me.projects[0].id;
      }
    }
    return authState;
  })().catch(error => {authLoad = undefined; throw error;});
  return authLoad;
}

export function selectProject(identifier: string) {
  if (!authState?.projects.some(p => p.id === identifier)) throw new Error("Project access is not assigned");
  project = identifier;
}

async function accessHeaders(key: string): Promise<Record<string, string>> {
  const state = await initializeSession();
  if (state.mode === "oidc") {
    if (!state.signed_in) throw new Error("Sign in to access your workspace");
    if (!project) throw new Error("Choose a project to load its workspace");
    return {"X-Project-ID": project, "X-CSRF-Token": csrf};
  }
  return key ? {"X-API-Key": key} : {};
}

export async function logoutSession() {
  const response = await fetch("/api/v1/auth/logout", {method: "POST", headers: {"X-CSRF-Token": csrf}});
  if (!response.ok) throw new Error("Sign-out failed; reload the session and retry");
  authLoad = undefined; authState = undefined; csrf = ""; project = "";
  window.location.assign("/");
}

async function read<T>(response: Response): Promise<T> {
  const data = await response.json().catch(() => null);
  if (response.status === 401 && authState?.mode === "oidc") {
    authLoad = undefined; authState = undefined; csrf = ""; project = "";
    window.dispatchEvent(new Event("cloudmatch-session-expired"));
  }
  if (!response.ok) throw new Error(data?.error?.message || `Server request failed (${response.status}). Your saved task is preserved. Retry when the service is available.`);
  if (data === null) throw new Error("The server returned an incomplete response. Reload the task to check its status before retrying.");
  return data;
}

export async function api<T>(path: string, body?: unknown, key = ""): Promise<T> {
  return read<T>(await fetch(`/api/v1${path}`, {method: body === undefined ? "GET" : "POST", headers: {"Content-Type": "application/json", ...await accessHeaders(key)}, body: body === undefined ? undefined : JSON.stringify(body), signal: AbortSignal.timeout(45000)}));
}

export async function uploadAsset(file: File, key: string, allowedCountries: string[]) {
  const digest = Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256", await file.arrayBuffer())), byte => byte.toString(16).padStart(2, "0")).join("");
  const authorization = await api<{id: string; upload_url: string; headers: Record<string, string>}>("/assets", {name: file.name, size_bytes: file.size, sha256: digest, allowed_countries: allowedCountries}, key);
  const result = await fetch(authorization.upload_url, {method: "PUT", headers: authorization.headers, body: file, credentials: "omit", redirect: "error", signal: AbortSignal.timeout(120000)});
  if (!result.ok) throw new Error("Private upload failed. Check the bucket's CORS/permissions; review retained uploads in Settings before retrying.");
  await api(`/assets/${authorization.id}/finalize`, {}, key);
  return authorization.id;
}

export async function deleteAsset(identifier: string, key: string) {
  return read(await fetch(`/api/v1/assets/${encodeURIComponent(identifier)}`, {method: "DELETE", headers: await accessHeaders(key), signal: AbortSignal.timeout(45000)}));
}

export async function download(path: string, name: string, key: string) {
  const response = await fetch(`/api/v1${path}`, {headers: await accessHeaders(key), signal: AbortSignal.timeout(30000)});
  if (!response.ok) throw new Error("Download unavailable. Check that every part succeeded and your workspace key is valid.");
  const url = URL.createObjectURL(await response.blob());
  const link = document.createElement("a"); link.href = url; link.download = name; link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const label = (value: string) => value.replaceAll("_", " ");
export const money = (value: number) => `$${value.toFixed(5)}`;
export const duration = (seconds: number) => seconds < 60 ? `${seconds}s` : `${Math.ceil(seconds / 60)} min`;
export const dateTime = (value?: string | null) => value ? new Date(value).toLocaleString(undefined, {dateStyle: "medium", timeStyle: "short"}) : "Not recorded";
export const providerName = (provider: string) => ({aws: "AWS", gcp: "Google Cloud", azure: "Azure", ibm: "IBM Cloud"}[provider] || provider);
