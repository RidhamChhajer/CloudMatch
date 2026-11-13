"use client";
import {useState} from "react";
import {Cloud, ShieldCheck, Terminal, ArrowUpRight, Check, Copy} from "lucide-react";
import {api, dateTime, providerName, type Connection, type Template} from "@/lib/api";
import {Button} from "./ui/button";
import {Status} from "./ui/status";

export const guides: Record<string, {url: string; command: string; steps: string[]}> = {
  aws: {url: "https://docs.aws.amazon.com/cli/latest/userguide/cli-configure-sign-in.html", command: "aws login --profile cloudmatch --region ap-south-1", steps: ["Sign in on the API host using the AWS CLI.", "Configure the ECS cluster, reusable artifact-v1 worker definition, subnet and security group in CLOUDMATCH_AWS_DEPLOYMENTS.", "Run the documented AWS Compose overlay with a CloudMatch API key. This enables future billable submissions."]},
  gcp: {url: "https://docs.cloud.google.com/run/docs/create-jobs", command: "gcloud auth application-default login", steps: ["Create a project with billing, Cloud Run and Artifact Registry enabled.", "Publish the artifact-v1 worker and configure a single-task Cloud Run Job. Set CLOUDMATCH_GCP_DEPLOYMENTS.", "Configure ADC credentials, the GCP credential library and verified pricing meters on the API host."]},
  azure: {url: "https://learn.microsoft.com/en-us/azure/container-apps/jobs", command: "az login", steps: ["Choose an enabled subscription and create a Container Apps environment.", "Configure a manual artifact-v1 Container Apps Job and CLOUDMATCH_AZURE_DEPLOYMENTS.", "Make the Azure login or managed identity and Azure credential library available to the API host."]},
  ibm: {url: "https://cloud.ibm.com/docs/codeengine?topic=codeengine-job-plan", command: "ibmcloud login", steps: ["Use a billing-enabled IBM account and a scoped service ID API key.", "Create a Code Engine project and a single-instance task-mode base job with zero retries and a finite timeout in us-south, eu-de or jp-tok. Do not run it during setup.", "Set CLOUDMATCH_IBM_DEPLOYMENTS and CLOUDMATCH_IBM_API_KEY for trusted local mode, or save your workspace's profile in Cloud connections. Prices use public USD list rates before free allowances."]},
};

export default function CloudConnections({connections, apiKey, onTemplates, onChecked}: {connections: Connection[]; apiKey: string; onTemplates: (templates: Template[]) => void; onChecked: () => Promise<void>}) {
  const [results, setResults] = useState<Record<string, {state: string; message: string; checked_at: string}>>({});
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [copied, setCopied] = useState("");
  async function check(provider: string) {
    setBusy(provider); setError("");
    try {
      const result = await api<{state: string; message: string; checked_at: string; templates: Template[]}>(`/connections/${provider}/check`, {}, apiKey);
      setResults(previous => ({...previous, [provider]: result})); onTemplates(result.templates); await onChecked();
    } catch (error) {setError(error instanceof Error ? error.message : "Could not check access. Retry when the API is reachable.");}
    finally {setBusy("");}
  }
  return <div className="connections-layout"><div className="connection-list">
    {error && <div role="alert" className="feedback error">{error}</div>}
    {connections.map(connection => {
      const result = results[connection.provider], guide = guides[connection.provider];
      return <article className="glass connection-card" key={connection.provider}>
        <div className="connection-top"><span className={`cloud-icon ${connection.provider}`}><Cloud size={25}/></span><div><h2>{providerName(connection.provider)}</h2><p className="subtle">{connection.regions.length ? connection.regions.join(" · ") : "No region configured"}</p></div><Status value={result?.state || connection.state}/></div>
        <p>{result?.message || connection.message}</p>
        <div className="connection-facts"><span><Check size={15}/>Configuration <strong>{connection.configured ? "Present" : "Missing"}</strong></span><span><ShieldCheck size={15}/>Execution <strong>{connection.execution_enabled ? "Enabled" : "Off"}</strong></span></div>
        {result && <small>Last access check: {dateTime(result.checked_at)}. Checking access does not enable execution.</small>}
        <div className="actions"><Button variant="outline" disabled={!!busy} onClick={() => check(connection.provider)}>{busy === connection.provider ? "Checking…" : "Check access"}</Button><a className="text-link" href={guide.url} target="_blank" rel="noreferrer">Official setup guide <ArrowUpRight size={15}/></a></div>
        <details><summary>Setup instructions</summary><ol className="instruction-list">{guide.steps.map(step => <li key={step}>{step}</li>)}</ol>
          <div className="code-row"><code>{guide.command}</code><Button variant="ghost" size="icon" aria-label={`Copy ${providerName(connection.provider)} sign-in command`} onClick={async () => {try {await navigator.clipboard.writeText(guide.command); setCopied(connection.provider);} catch {setError("Copy is unavailable. Select the command text instead.");}}}>{copied === connection.provider ? <Check/> : <Copy/>}</Button></div>
          <small>Run this on the API host. Never paste cloud passwords or access keys into CloudMatch.</small>
        </details>
      </article>;
    })}
  </div><aside className="glass help-card"><img src="/images/cloud-routing.png" alt="" width="350" height="234"/><span className="eyebrow">YOUR CLOUDS, ONE WORKSPACE</span><h2>Connect once.<br/>Run with clarity.</h2><p>Access checks read the reusable worker definition. They do not create resources, change billing or launch work.</p><div className="help-note"><Terminal size={18}/><span>Cloud identities stay in the backend environment. User sign-in is separate from cloud execution access.</span></div></aside></div>;
}
