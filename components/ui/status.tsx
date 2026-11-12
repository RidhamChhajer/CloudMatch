import {Check, Clock3, CircleAlert, Ban} from "lucide-react";
import {label} from "@/lib/api";

export function Status({value}: {value: string}) {
  const positive = ["succeeded", "ready"].includes(value);
  const negative = ["failed", "blocked", "permission_denied", "configuration_error"].includes(value);
  const Icon = positive ? Check : negative ? CircleAlert : value === "cancelled" ? Ban : Clock3;
  const names: Record<string, string> = {not_run: "Not run", not_configured: "Setup required", execution_disabled: "Execution off", check_required: "Check access", credentials_missing: "Sign-in needed", credentials_expired: "Sign-in expired", permission_denied: "Permission needed", sdk_missing: "SDK needed", resource_missing: "Job not found"};
  return <span className={`status ${positive ? "positive" : negative ? "negative" : value === "running" ? "active-status" : "neutral"}`}><Icon size={13} aria-hidden="true"/>{names[value] || label(value)}</span>;
}
