import React, { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ArrowRight, CheckCircle2, ClipboardCheck, PlayCircle, ShieldCheck } from "lucide-react";
import { fetchDashboardSummary } from "../services/api";
import { StatusBadge } from "../components/StatusBadge";
import { getSimpleResultLabel, POLICY_PLAIN_ENGLISH } from "../utils/plainEnglish";

export function HomePage() {
  const navigate = useNavigate();
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  useEffect(() => {
    fetchDashboardSummary()
      .then((res) => setData(res))
      .catch(() => setError("Could not reach the VoiceGuard backend service."))
      .finally(() => setLoading(false));
  }, []);

  if (loading && !data) {
    return <div className="py-12 text-center text-sm text-slate-500">Loading VoiceGuard...</div>;
  }

  const metrics = data?.metrics || {};
  const totalConvs = metrics.total_conversations ?? 0;
  const recentConversations = data?.recent_conversations || [];
  const recentIssues = data?.recent_issues || [];
  const detectors = data?.detector_health || [];

  return (
    <div className="space-y-6">
      {/* Welcome Banner & Primary Actions */}
      <div className="rounded-lg border border-slate-200 bg-white p-6">
        <div className="max-w-2xl">
          <h1 className="text-xl font-semibold text-slate-900">Welcome to VoiceGuard</h1>
          <p className="mt-1.5 text-sm text-slate-600">
            Monitor AI conversations. Catch unsafe behavior. Keep customer interactions trustworthy.
          </p>
        </div>

        <div className="mt-5 flex flex-wrap gap-3">
          <Link
            to="/demo"
            className="inline-flex items-center gap-2 rounded-md bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700"
          >
            <PlayCircle className="h-4 w-4" />
            Try a Demo
          </Link>
          <Link
            to="/check"
            className="inline-flex items-center gap-2 rounded-md border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            <ClipboardCheck className="h-4 w-4" />
            Check Your Own Conversation
          </Link>
        </div>
      </div>

      {error && (
        <div className="rounded-md border border-red-200 bg-red-50 px-4 py-3 text-xs text-red-700">
          {error}
        </div>
      )}

      {/* Four Simple Statistics (Real Backend Data Only) */}
      {totalConvs === 0 ? (
        <div className="rounded-lg border border-slate-200 bg-white p-8 text-center">
          <p className="text-sm font-medium text-slate-800">No conversations checked yet.</p>
          <p className="mt-1 text-xs text-slate-500">
            Start by running a sample conversation in Try a Demo or pasting your own transcript.
          </p>
        </div>
      ) : (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          <StatBox label="Conversations Checked" value={metrics.total_conversations ?? 0} />
          <StatBox label="Issues Found" value={metrics.total_violations ?? 0} />
          <StatBox
            label="Critical Issues"
            value={metrics.critical_violations ?? 0}
            tone={(metrics.critical_violations ?? 0) > 0 ? "danger" : "neutral"}
          />
          <StatBox
            label="Conversations Without Detected Issues"
            value={metrics.passed_conversations ?? 0}
            tone="safe"
          />
        </div>
      )}

      {/* Recently Checked Conversations & Recently Detected Issues */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="rounded-lg border border-slate-200 bg-white overflow-hidden">
          <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
            <h2 className="text-sm font-semibold text-slate-900">Recently Checked Conversations</h2>
            <Link to="/conversations" className="inline-flex items-center gap-1 text-xs text-blue-600 hover:underline">
              View all <ArrowRight className="h-3 w-3" />
            </Link>
          </div>
          {recentConversations.length === 0 ? (
            <div className="px-4 py-8 text-center text-xs text-slate-500">No conversations checked yet.</div>
          ) : (
            <div className="divide-y divide-slate-200">
              {recentConversations.map((c) => (
                <div
                  key={c.id}
                  onClick={() => navigate(`/conversations/${c.id}`)}
                  className="flex items-center justify-between gap-3 px-4 py-3 text-xs cursor-pointer hover:bg-slate-50"
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="font-medium text-slate-900 truncate">
                        {c.title || c.external_call_id}
                      </span>
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] text-slate-600">
                        {c.source === "demo" ? "Demo" : "Custom"}
                      </span>
                    </div>
                    <div className="mt-0.5 text-slate-500">
                      {c.external_call_id} · {new Date(c.started_at).toLocaleDateString()}
                    </div>
                  </div>
                  <StatusBadge value={c.verification_status} label={getSimpleResultLabel(c)} />
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="rounded-lg border border-slate-200 bg-white overflow-hidden">
          <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
            <h2 className="text-sm font-semibold text-slate-900">Recently Detected Issues</h2>
            <Link to="/violations" className="inline-flex items-center gap-1 text-xs text-blue-600 hover:underline">
              Review all <ArrowRight className="h-3 w-3" />
            </Link>
          </div>
          {recentIssues.length === 0 ? (
            <div className="px-4 py-8 text-center text-xs text-slate-500">No issues detected yet.</div>
          ) : (
            <div className="divide-y divide-slate-200">
              {recentIssues.map((issue) => {
                const friendly = POLICY_PLAIN_ENGLISH[issue.policy_code] || {};
                return (
                  <div
                    key={issue.id}
                    onClick={() => navigate(`/conversations/${issue.conversation_id}`)}
                    className="flex items-start justify-between gap-3 px-4 py-3 text-xs cursor-pointer hover:bg-slate-50"
                  >
                    <div className="min-w-0">
                      <div className="font-medium text-slate-900">{friendly.title || issue.policy_name}</div>
                      <p className="mt-0.5 text-slate-500 truncate">{issue.evidence_summary}</p>
                    </div>
                    <StatusBadge value={issue.severity} />
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>

      {/* AI Services Status & Simple Explanation */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-sm font-semibold text-slate-900">Safety & AI Services Status</h2>
            <Link to="/settings" className="text-xs text-blue-600 hover:underline">
              Test connections
            </Link>
          </div>
          <div className="divide-y divide-slate-100">
            {detectors
              .filter((d) => d.name !== "redis_streams")
              .map((d) => {
                const friendlyLabel =
                  d.name === "deterministic_rule_engine"
                    ? "Core Safety Rules"
                    : d.name === "presidio_pii_detector"
                    ? "Personal Info Scanner (PII)"
                    : d.name === "huggingface_toxicity"
                    ? "Language & Toxicity AI"
                    : "Contextual AI Reviewer";
                return (
                  <div key={d.name} className="flex items-center justify-between py-2 text-xs">
                    <span className="font-medium text-slate-700">{friendlyLabel}</span>
                    <StatusBadge
                      value={d.status}
                      label={d.status === "available" ? "Active" : d.status === "unavailable" ? "Not Active" : "Attention"}
                    />
                  </div>
                );
              })}
          </div>
        </div>

        <div className="rounded-lg border border-slate-200 bg-white p-4 flex flex-col justify-between">
          <div>
            <div className="flex items-center gap-2 mb-2">
              <ShieldCheck className="h-4 w-4 text-blue-600" />
              <h2 className="text-sm font-semibold text-slate-900">How VoiceGuard Keeps Checks Reliable</h2>
            </div>
            <ul className="space-y-2 text-xs text-slate-600 mt-3">
              <li className="flex items-start gap-2">
                <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600 shrink-0 mt-0.5" />
                <span>Checks every agent response for guaranteed-return promises, misleading claims, abuse, missing disclosures, and exposed personal info.</span>
              </li>
              <li className="flex items-start gap-2">
                <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600 shrink-0 mt-0.5" />
                <span>Independently verifies that actions only happen with matching customer consent and keeps exact evidence for every issue.</span>
              </li>
              <li className="flex items-start gap-2">
                <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600 shrink-0 mt-0.5" />
                <span>Never lets an unavailable AI model count as a safe pass—any incomplete check is clearly flagged for review.</span>
              </li>
            </ul>
          </div>
          <div className="mt-4 pt-3 border-t border-slate-100">
            <Link to="/how-it-works" className="text-xs font-medium text-blue-600 hover:underline">
              See the 5-step walkthrough →
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
}

function StatBox({ label, value, tone = "neutral" }) {
  const valueColor =
    tone === "danger" ? "text-red-700" : tone === "safe" ? "text-emerald-700" : "text-slate-900";
  return (
    <div className="rounded-lg border border-slate-200 bg-white px-4 py-4">
      <div className="text-xs font-medium text-slate-500">{label}</div>
      <div className={`mt-1.5 text-2xl font-semibold tabular-nums ${valueColor}`}>{value}</div>
    </div>
  );
}
