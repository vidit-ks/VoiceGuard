import React from "react";
import { REVIEW_STATUS_LABELS, SEVERITY_LABELS } from "../utils/plainEnglish";

const STYLES = {
  CRITICAL: "bg-red-50 text-red-700 border-red-200",
  HIGH: "bg-amber-50 text-amber-800 border-amber-200",
  MEDIUM: "bg-yellow-50 text-yellow-800 border-yellow-200",
  LOW: "bg-slate-100 text-slate-700 border-slate-200",

  PASSED: "bg-emerald-50 text-emerald-700 border-emerald-200",
  CONFIRMED: "bg-red-50 text-red-700 border-red-200",
  COMPLETED: "bg-emerald-50 text-emerald-700 border-emerald-200",
  FAILED: "bg-red-50 text-red-700 border-red-200",
  PARTIAL_UNVERIFIED: "bg-amber-50 text-amber-800 border-amber-200",
  NEEDS_REVIEW: "bg-amber-50 text-amber-800 border-amber-200",
  PENDING: "bg-slate-100 text-slate-600 border-slate-200",

  OPEN: "bg-red-50 text-red-700 border-red-200",
  UNDER_REVIEW: "bg-blue-50 text-blue-700 border-blue-200",
  ESCALATED: "bg-amber-50 text-amber-800 border-amber-200",
  RESOLVED: "bg-emerald-50 text-emerald-700 border-emerald-200",
  DISMISSED: "bg-slate-100 text-slate-600 border-slate-200",

  available: "bg-emerald-50 text-emerald-700 border-emerald-200",
  unavailable: "bg-slate-100 text-slate-600 border-slate-200",
  error: "bg-red-50 text-red-700 border-red-200",
  timeout: "bg-amber-50 text-amber-800 border-amber-200",

  Connected: "bg-emerald-50 text-emerald-700 border-emerald-200",
  Configured: "bg-emerald-50 text-emerald-700 border-emerald-200",
  Available: "bg-emerald-50 text-emerald-700 border-emerald-200",
  Online: "bg-emerald-50 text-emerald-700 border-emerald-200",
  "Not Configured": "bg-slate-100 text-slate-600 border-slate-200",
  "Connection Failed": "bg-red-50 text-red-700 border-red-200",
  "Model Unavailable": "bg-amber-50 text-amber-800 border-amber-200",
  Unavailable: "bg-red-50 text-red-700 border-red-200",
  Disconnected: "bg-red-50 text-red-700 border-red-200",
  Offline: "bg-red-50 text-red-700 border-red-200",

  Safe: "bg-emerald-50 text-emerald-700 border-emerald-200",
  "Contains Issues": "bg-red-50 text-red-700 border-red-200",
  "Edge Case": "bg-blue-50 text-blue-700 border-blue-200",
  "Requires Review": "bg-amber-50 text-amber-800 border-amber-200",
};

export function StatusBadge({ value, label }) {
  if (!value) return <span className="text-xs text-slate-400">—</span>;
  const style = STYLES[value] || "bg-slate-100 text-slate-700 border-slate-200";
  const friendlyLabel =
    label ||
    SEVERITY_LABELS[value] ||
    REVIEW_STATUS_LABELS[value] ||
    value.replace(/_/g, " ");
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 rounded text-xs font-medium border whitespace-nowrap ${style}`}
    >
      {friendlyLabel}
    </span>
  );
}
