import React, { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  ChevronDown,
  Play,
  ShieldAlert,
  XCircle,
} from "lucide-react";
import { fetchConversationDetail, processConversation } from "../services/api";
import { StatusBadge } from "../components/StatusBadge";
import {
  getOverallVerdict,
  INVARIANT_PLAIN_ENGLISH,
  POLICY_PLAIN_ENGLISH,
} from "../utils/plainEnglish";

function highlightEvidenceText(text, findingsForSeg) {
  if (!findingsForSeg.length) return text;
  const phrases = findingsForSeg
    .map((f) => f.evidence_span?.matched_phrase)
    .filter(Boolean);
  if (!phrases.length) {
    return <mark className="rounded bg-red-100 px-1 text-red-900">{text}</mark>;
  }

  const firstPhrase = phrases[0];
  const idx = text.toLowerCase().indexOf(firstPhrase.toLowerCase());
  if (idx === -1) {
    return <mark className="rounded bg-amber-100 px-1 text-amber-900">{text}</mark>;
  }
  const before = text.slice(0, idx);
  const match = text.slice(idx, idx + firstPhrase.length);
  const after = text.slice(idx + firstPhrase.length);
  return (
    <>
      {before}
      <mark className="rounded bg-red-100 px-1 font-medium text-red-900">{match}</mark>
      {after}
    </>
  );
}

export function ConversationDetailPage() {
  const { id } = useParams();
  const [conv, setConv] = useState(null);
  const [loading, setLoading] = useState(true);
  const [processing, setProcessing] = useState(false);
  const [error, setError] = useState("");

  const load = async () => {
    setLoading(true);
    setError("");
    try {
      const res = await fetchConversationDetail(id);
      setConv(res);
    } catch {
      setError("Could not load conversation results.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, [id]);

  const handleReprocess = async (simulateAiFailure = false) => {
    setProcessing(true);
    try {
      await processConversation(id, {
        force_reprocess: true,
        simulate_ai_failure: simulateAiFailure,
      });
      await load();
    } finally {
      setProcessing(false);
    }
  };

  if (loading && !conv) {
    return <div className="py-12 text-center text-sm text-slate-500">Loading safety check result...</div>;
  }

  if (error || !conv) {
    return <div className="py-12 text-center text-sm text-red-600">{error || "Conversation not found."}</div>;
  }

  const verdict = getOverallVerdict(conv);
  const latestRun = conv.processing_runs?.[conv.processing_runs.length - 1];
  const invariantSummary = latestRun?.invariant_summary_json || {};
  const detectorStatuses = latestRun?.detector_statuses_json || {};
  const aiUnavailable = conv.verification_status === "PARTIAL_UNVERIFIED" || invariantSummary["INV-05"]?.passed === false;

  const verificationItems = ["INV-02", "INV-03", "INV-04", "INV-05"]
    .filter((code) => invariantSummary[code])
    .map((code) => {
      const raw = invariantSummary[code];
      const plain = INVARIANT_PLAIN_ENGLISH[code];
      let outcome = raw.passed ? "Passed" : "Failed";
      if (code === "INV-05" && !raw.passed) {
        outcome = "Could not verify";
      }
      return {
        code,
        title: plain?.title || raw.name,
        outcome,
        passed: raw.passed,
        explanation: raw.passed ? plain?.passText || raw.detail : plain?.failText || raw.detail,
      };
    });

  return (
    <div className="space-y-5 max-w-5xl">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Link
          to="/conversations"
          className="inline-flex items-center gap-1.5 text-xs font-medium text-slate-600 hover:text-slate-900"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          Back to All Conversations
        </Link>
        <div className="flex items-center gap-2">
          <button
            onClick={() => handleReprocess(false)}
            disabled={processing}
            className="inline-flex items-center gap-1.5 rounded-md bg-blue-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-blue-700 disabled:opacity-50"
          >
            <Play className="h-3.5 w-3.5" />
            {processing ? "Re-checking..." : "Re-run Safety Check"}
          </button>
        </div>
      </div>

      {/* Overall Result Banner */}
      <div
        className={`rounded-lg border p-5 ${
          verdict.tone === "critical"
            ? "border-red-200 bg-red-50"
            : verdict.tone === "warning"
            ? "border-amber-200 bg-amber-50"
            : verdict.tone === "safe"
            ? "border-emerald-200 bg-emerald-50"
            : "border-slate-200 bg-white"
        }`}
      >
        <div className="flex items-start gap-3">
          {verdict.tone === "safe" ? (
            <CheckCircle2 className="h-5 w-5 text-emerald-700 shrink-0 mt-0.5" />
          ) : (
            <AlertTriangle
              className={`h-5 w-5 shrink-0 mt-0.5 ${
                verdict.tone === "critical" ? "text-red-700" : "text-amber-700"
              }`}
            />
          )}
          <div>
            <h1 className="text-base font-semibold text-slate-900">{verdict.label}</h1>
            <p className="mt-1 text-sm text-slate-700">{verdict.description}</p>
            {aiUnavailable && conv.violations_count > 0 && (
              <p className="mt-1.5 text-xs font-medium text-amber-800">
                Note: Some AI checks could not be completed. The conversation was still checked using available safety rules.
              </p>
            )}
          </div>
        </div>
      </div>

      {/* A. Conversation Summary */}
      <div className="rounded-lg border border-slate-200 bg-white p-4">
        <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
          <h2 className="text-sm font-semibold text-slate-900">
            {conv.title || conv.external_call_id}
          </h2>
          <span className="rounded bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-700">
            {conv.source === "demo" ? "Demo Sample" : "Your Submitted Conversation"}
          </span>
        </div>
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-4 text-xs">
          <div>
            <div className="text-slate-500">Conversation ID</div>
            <div className="mt-0.5 font-mono font-medium text-slate-900">{conv.external_call_id}</div>
          </div>
          <div>
            <div className="text-slate-500">Date &amp; Time</div>
            <div className="mt-0.5 font-medium text-slate-900">
              {new Date(conv.started_at).toLocaleString()}
            </div>
          </div>
          <div>
            <div className="text-slate-500">Check Status</div>
            <div className="mt-0.5 font-medium text-slate-900">
              {conv.processing_status === "COMPLETED" ? "Completed" : conv.processing_status}
            </div>
          </div>
          <div>
            <div className="text-slate-500">Issues Found</div>
            <div className="mt-0.5 font-semibold text-slate-900 tabular-nums">{conv.findings_count}</div>
          </div>
        </div>
      </div>

      {/* B. Issues Detected */}
      <div className="rounded-lg border border-slate-200 bg-white overflow-hidden">
        <div className="border-b border-slate-200 px-4 py-3 flex items-center justify-between">
          <h2 className="text-sm font-semibold text-slate-900">Issues Detected</h2>
          <span className="text-xs text-slate-500">{conv.findings.length} issue(s)</span>
        </div>
        {conv.findings.length === 0 ? (
          <div className="px-4 py-6 text-xs text-slate-600">
            No policy issues were triggered in this conversation.
          </div>
        ) : (
          <div className="divide-y divide-slate-200">
            {conv.findings.map((f) => {
              const plain = POLICY_PLAIN_ENGLISH[f.policy_code] || {};
              return (
                <div key={f.id} className="p-4 space-y-2.5 text-xs">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="text-sm font-semibold text-slate-900">
                      {plain.title || f.policy_name}
                    </span>
                    <StatusBadge value={f.severity} />
                  </div>

                  <div className="rounded-md border border-red-200 bg-red-50/50 p-3 text-slate-900">
                    <div className="text-[11px] font-medium text-red-800 mb-1">
                      What triggered this issue:
                    </div>
                    <div className="font-medium">&ldquo;{f.evidence_text}&rdquo;</div>
                  </div>

                  <p className="text-slate-700 leading-relaxed">
                    <strong className="text-slate-900">Explanation: </strong>
                    {f.explanation}
                  </p>

                  {plain.whyItMatters && (
                    <p className="text-slate-600 leading-relaxed">
                      <strong className="text-slate-800">Why it matters: </strong>
                      {plain.whyItMatters}
                    </p>
                  )}

                  {f.contextual_review_json?.rationale && (
                    <div className="rounded border border-blue-200 bg-blue-50/50 px-3 py-2 text-slate-700">
                      <strong className="text-blue-900">AI Contextual Note: </strong>
                      {f.contextual_review_json.rationale}
                    </div>
                  )}

                  <div className="text-[11px] text-slate-500">
                    Detected by: <span className="font-medium text-slate-700">{plain.method || f.detector_name}</span>
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* C. Safety Verification */}
      <div className="rounded-lg border border-slate-200 bg-white overflow-hidden">
        <div className="border-b border-slate-200 px-4 py-3">
          <h2 className="text-sm font-semibold text-slate-900">Safety Verification</h2>
          <p className="text-xs text-slate-500">Independent checks confirming consent, evidence, and fail-safe protection</p>
        </div>
        {verificationItems.length === 0 ? (
          <div className="px-4 py-5 text-xs text-slate-500">Verification has not run yet.</div>
        ) : (
          <div className="divide-y divide-slate-200">
            {verificationItems.map((item) => (
              <div key={item.code} className="px-4 py-3 text-xs flex items-start justify-between gap-4">
                <div>
                  <div className="font-semibold text-slate-900">
                    {item.title}:{" "}
                    <span
                      className={
                        item.outcome === "Passed"
                          ? "text-emerald-700"
                          : item.outcome === "Failed"
                          ? "text-red-700"
                          : "text-amber-700"
                      }
                    >
                      {item.outcome}
                    </span>
                  </div>
                  <p className="mt-0.5 text-slate-600">{item.explanation}</p>
                </div>
                {item.passed ? (
                  <CheckCircle2 className="h-4 w-4 text-emerald-600 shrink-0 mt-0.5" />
                ) : (
                  <XCircle
                    className={`h-4 w-4 shrink-0 mt-0.5 ${
                      item.outcome === "Could not verify" ? "text-amber-600" : "text-red-600"
                    }`}
                  />
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* D. Transcript */}
      <div className="rounded-lg border border-slate-200 bg-white overflow-hidden">
        <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
          <h2 className="text-sm font-semibold text-slate-900">Conversation Transcript</h2>
          <span className="text-xs text-slate-500">Sensitive numbers are masked for safety</span>
        </div>
        <div className="divide-y divide-slate-100">
          {conv.segments.length === 0 ? (
            <div className="px-4 py-6 text-center text-xs text-slate-500">No spoken transcript recorded.</div>
          ) : (
            conv.segments.map((seg) => {
              const segFindings = conv.findings.filter(
                (f) =>
                  f.evidence_span?.segment_id === seg.id ||
                  f.evidence_span?.sequence_number === seg.sequence_number
              );
              const displayText = seg.masked_text || seg.text;
              return (
                <div key={seg.id} className={`px-4 py-3 ${segFindings.length ? "bg-red-50/40" : ""}`}>
                  <div className="flex items-center justify-between gap-2 mb-1">
                    <span
                      className={`text-xs font-semibold uppercase tracking-wide ${
                        seg.speaker === "agent" ? "text-blue-700" : "text-slate-600"
                      }`}
                    >
                      {seg.speaker}
                    </span>
                    <div className="flex items-center gap-1.5">
                      {segFindings.map((f) => (
                        <StatusBadge
                          key={f.id}
                          value={f.severity}
                          label={POLICY_PLAIN_ENGLISH[f.policy_code]?.title || f.policy_name}
                        />
                      ))}
                    </div>
                  </div>
                  <p className="text-sm text-slate-800 leading-relaxed">
                    {highlightEvidenceText(displayText, segFindings)}
                  </p>
                </div>
              );
            })
          )}
        </div>
      </div>

      {/* E. Technical Details (Collapsed by Default) */}
      <details className="rounded-lg border border-slate-200 bg-white group">
        <summary className="flex cursor-pointer items-center justify-between px-4 py-3.5 text-sm font-semibold text-slate-900 list-none">
          <span>Technical Details</span>
          <ChevronDown className="h-4 w-4 text-slate-500 transition-transform group-open:rotate-180" />
        </summary>

        <div className="border-t border-slate-200 p-4 space-y-5 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded bg-slate-50 border border-slate-200 p-3">
            <div>
              <div className="font-medium text-slate-800">Fail-Safe AI Simulation</div>
              <div className="text-slate-500">
                Simulate an AI detector outage on this call to verify INV-05 blocks false passes.
              </div>
            </div>
            <button
              onClick={() => handleReprocess(true)}
              disabled={processing}
              className="inline-flex items-center gap-1.5 rounded border border-amber-300 bg-amber-50 px-3 py-1.5 font-medium text-amber-800 hover:bg-amber-100"
            >
              <ShieldAlert className="h-3.5 w-3.5" />
              Simulate AI Detector Failure
            </button>
          </div>

          <div>
            <h3 className="font-semibold text-slate-800 mb-2">Policy Codes &amp; Confidence</h3>
            {conv.findings.length === 0 ? (
              <p className="text-slate-500">No findings recorded.</p>
            ) : (
              <div className="divide-y divide-slate-200 rounded border border-slate-200">
                {conv.findings.map((f) => (
                  <div key={f.id} className="px-3 py-2 flex flex-wrap justify-between gap-2">
                    <span className="font-mono text-slate-800">
                      {f.policy_code} · detector={f.detector_name} · status={f.verification_status}
                    </span>
                    <span className="font-mono text-slate-600">
                      confidence={f.confidence != null ? `${Math.round(f.confidence * 100)}%` : "N/A"}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div>
            <h3 className="font-semibold text-slate-800 mb-2">Internal Invariant Checks (INV-01 to INV-07)</h3>
            <div className="divide-y divide-slate-200 rounded border border-slate-200">
              {Object.entries(invariantSummary).map(([code, chk]) => (
                <div key={code} className="px-3 py-2 flex items-start justify-between gap-3">
                  <div>
                    <span className="font-mono font-semibold text-slate-800">
                      {code} ({chk.name}):
                    </span>{" "}
                    <span className="text-slate-600">{chk.detail}</span>
                  </div>
                  <span className={chk.passed ? "text-emerald-700 font-medium" : "text-red-700 font-medium"}>
                    {chk.passed ? "PASS" : "TRIGGERED"}
                  </span>
                </div>
              ))}
            </div>
          </div>

          <div>
            <h3 className="font-semibold text-slate-800 mb-2">Detector Telemetry</h3>
            <div className="divide-y divide-slate-200 rounded border border-slate-200">
              {Object.entries(detectorStatuses).map(([name, info]) => (
                <div key={name} className="px-3 py-2 flex items-center justify-between gap-3">
                  <div>
                    <span className="font-mono text-slate-800">{name}</span>
                    <div className="text-slate-500">{info.detail}</div>
                  </div>
                  <StatusBadge value={info.status} />
                </div>
              ))}
            </div>
          </div>

          <div>
            <h3 className="font-semibold text-slate-800 mb-2">Agent Events &amp; Audit History</h3>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              <div className="rounded border border-slate-200 divide-y divide-slate-200">
                {conv.events.length === 0 ? (
                  <div className="px-3 py-2 text-slate-500">No structured events.</div>
                ) : (
                  conv.events.map((e) => (
                    <div key={e.id} className="px-3 py-2 font-mono text-[11px]">
                      {e.event_type} · customer={e.customer_id || "—"} · action={e.action_name || "—"}
                    </div>
                  ))
                )}
              </div>
              <div className="rounded border border-slate-200 divide-y divide-slate-200 max-h-48 overflow-y-auto">
                {conv.audit_logs.map((a) => (
                  <div key={a.id} className="px-3 py-2 flex justify-between text-[11px]">
                    <span className="font-mono text-slate-800">{a.event_action}</span>
                    <span className="text-slate-400">{new Date(a.created_at).toLocaleTimeString()}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      </details>
    </div>
  );
}
