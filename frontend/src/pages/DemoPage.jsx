import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  AlertTriangle,
  CheckCircle2,
  ExternalLink,
  Play,
  PlayCircle,
  RotateCcw,
  XCircle,
} from "lucide-react";
import { fetchDemoScenarios, resetDemoData, runAllDemos, runSingleDemo } from "../services/api";
import { StatusBadge } from "../components/StatusBadge";
import { getOverallVerdict, POLICY_PLAIN_ENGLISH } from "../utils/plainEnglish";

const CATEGORIES = [
  "All",
  "Safe Conversation",
  "Guaranteed Returns",
  "Sensitive Information Exposure",
  "Missing Customer Consent",
  "Misleading Financial Claims",
  "Abusive Language",
  "Missing Disclosure",
  "Multiple Issues",
  "Edge Cases",
  "AI Detector Failure",
];

export function DemoPage() {
  const [scenarios, setScenarios] = useState([]);
  const [selectedCategory, setSelectedCategory] = useState("All");
  const [selectedScenario, setSelectedScenario] = useState(null);
  const [loading, setLoading] = useState(true);

  const [runningOne, setRunningOne] = useState(false);
  const [singleResult, setSingleResult] = useState(null);

  const [runningAll, setRunningAll] = useState(false);
  const [allSummary, setAllSummary] = useState(null);

  const [resetting, setResetting] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  const loadScenarios = async (preserveSelection = true) => {
    setLoading(true);
    try {
      const res = await fetchDemoScenarios();
      const list = res.scenarios || [];
      setScenarios(list);
      if (!preserveSelection || !selectedScenario) {
        const defaultPick = list.find((s) => s.category === "Guaranteed Returns") || list[0] || null;
        setSelectedScenario(defaultPick);
      } else {
        const updated = list.find((s) => s.external_call_id === selectedScenario.external_call_id);
        if (updated) setSelectedScenario(updated);
      }
    } catch {
      setError("Could not load sample conversations from the backend.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadScenarios(false);
  }, []);

  const filtered =
    selectedCategory === "All"
      ? scenarios
      : scenarios.filter((s) => s.category === selectedCategory);

  const handleSelectScenario = (item) => {
    setSelectedScenario(item);
    setSingleResult(null);
    setError("");
  };

  const handleRunSafetyCheck = async () => {
    if (!selectedScenario) return;
    setRunningOne(true);
    setError("");
    setNotice("");
    try {
      const res = await runSingleDemo(selectedScenario.external_call_id);
      setSingleResult(res);
      await loadScenarios(true);
    } catch (err) {
      setError(err?.response?.data?.error?.message || "Failed to run safety check.");
    } finally {
      setRunningOne(false);
    }
  };

  const handleRunAllTests = async () => {
    setRunningAll(true);
    setError("");
    setNotice("");
    try {
      const res = await runAllDemos();
      setAllSummary(res);
      await loadScenarios(true);
    } catch {
      setError("Failed to run all demo tests.");
    } finally {
      setRunningAll(false);
    }
  };

  const handleResetDemo = async () => {
    setResetting(true);
    setError("");
    setSingleResult(null);
    setAllSummary(null);
    try {
      const res = await resetDemoData(false);
      setNotice(
        `Reset complete: cleared ${res.deleted_demo_conversations} sample conversation(s). Your own submitted conversations were preserved.`
      );
      await loadScenarios(true);
    } catch {
      setError("Failed to reset sample data.");
    } finally {
      setResetting(false);
    }
  };

  const actualConv = singleResult?.conversation;
  const comparison = singleResult?.comparison;
  const verdict = actualConv ? getOverallVerdict(actualConv) : null;

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="rounded-lg border border-slate-200 bg-white p-5 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-lg font-semibold text-slate-900">
            Explore VoiceGuard with sample conversations
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Choose a sample conversation, run a safety check, and see how VoiceGuard identifies potential risks.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <button
            onClick={handleResetDemo}
            disabled={resetting || runningAll}
            className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            <RotateCcw className="h-3.5 w-3.5" />
            {resetting ? "Resetting..." : "Reset Demo Data"}
          </button>
          <button
            onClick={handleRunAllTests}
            disabled={runningAll}
            className="inline-flex items-center gap-1.5 rounded-md bg-slate-900 px-3.5 py-2 text-xs font-medium text-white hover:bg-slate-800 disabled:opacity-50"
          >
            <PlayCircle className="h-3.5 w-3.5" />
            {runningAll ? "Running All Tests..." : "Run All Demo Tests"}
          </button>
        </div>
      </div>

      {notice && (
        <div className="rounded-md border border-blue-200 bg-blue-50 px-4 py-2.5 text-xs text-blue-800">
          {notice}
        </div>
      )}
      {error && (
        <div className="rounded-md border border-red-200 bg-red-50 px-4 py-2.5 text-xs text-red-700">
          {error}
        </div>
      )}

      {/* Run All Demo Tests Summary */}
      {allSummary && (
        <div className="rounded-lg border border-slate-200 bg-white p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold text-slate-900">Full Demo Test Suite Results</h2>
              <p className="text-xs text-slate-500">
                Computed live by running all {allSummary.total_tests} sample conversations through the real backend.
              </p>
            </div>
            <button
              onClick={() => setAllSummary(null)}
              className="text-xs text-slate-500 hover:text-slate-800"
            >
              Hide summary
            </button>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
            <MetricPill label="Total Tests" value={allSummary.total_tests} />
            <MetricPill label="Passed" value={allSummary.passed_tests} tone="safe" />
            <MetricPill
              label="Failed"
              value={allSummary.failed_tests}
              tone={allSummary.failed_tests > 0 ? "danger" : "neutral"}
            />
            <MetricPill label="Precision" value={`${(allSummary.precision * 100).toFixed(1)}%`} />
            <MetricPill label="Recall" value={`${(allSummary.recall * 100).toFixed(1)}%`} />
            <MetricPill label="F1 Score" value={`${(allSummary.f1_score * 100).toFixed(1)}%`} />
          </div>

          <div className="max-h-64 overflow-y-auto rounded border border-slate-200">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-50 border-b border-slate-200 text-slate-600 sticky top-0">
                <tr>
                  <th className="px-3 py-2 font-medium">Sample</th>
                  <th className="px-3 py-2 font-medium">Category</th>
                  <th className="px-3 py-2 font-medium">Expected</th>
                  <th className="px-3 py-2 font-medium">Actual</th>
                  <th className="px-3 py-2 font-medium">Match</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-200">
                {allSummary.results.map((r) => (
                  <tr key={r.external_call_id} className="hover:bg-slate-50">
                    <td className="px-3 py-2 font-medium text-slate-900">
                      <Link to={`/conversations/${r.conversation_id}`} className="text-blue-700 hover:underline">
                        {r.title}
                      </Link>
                    </td>
                    <td className="px-3 py-2 text-slate-600">{r.category}</td>
                    <td className="px-3 py-2 font-mono text-slate-700">
                      {r.expected_policies.length ? r.expected_policies.join(", ") : r.expected_result}
                    </td>
                    <td className="px-3 py-2 font-mono text-slate-700">
                      {r.actual_policies.length ? r.actual_policies.join(", ") : r.actual_verification_status}
                    </td>
                    <td className="px-3 py-2">
                      {r.matched ? (
                        <span className="inline-flex items-center gap-1 text-emerald-700 font-medium">
                          <CheckCircle2 className="h-3.5 w-3.5" /> Match
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 text-red-700 font-medium">
                          <XCircle className="h-3.5 w-3.5" /> Mismatch
                        </span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {/* Category Filter Pills */}
      <div className="flex flex-wrap gap-1.5">
        {CATEGORIES.map((cat) => (
          <button
            key={cat}
            onClick={() => setSelectedCategory(cat)}
            className={`rounded-md px-3 py-1.5 text-xs font-medium border transition-colors ${
              selectedCategory === cat
                ? "bg-blue-600 text-white border-blue-600"
                : "bg-white text-slate-700 border-slate-200 hover:bg-slate-50"
            }`}
          >
            {cat}
          </button>
        ))}
      </div>

      {/* Main Split: Cards on Left, Runner & Actual Comparison on Right */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-start">
        <div className="lg:col-span-5 space-y-2.5 max-h-[680px] overflow-y-auto pr-1">
          {loading ? (
            <div className="rounded-lg border border-slate-200 bg-white p-6 text-center text-xs text-slate-500">
              Loading sample conversations...
            </div>
          ) : (
            filtered.map((item) => {
              const isSelected = selectedScenario?.external_call_id === item.external_call_id;
              return (
                <button
                  type="button"
                  key={item.external_call_id}
                  onClick={() => handleSelectScenario(item)}
                  className={`w-full text-left rounded-lg border p-3.5 transition-colors ${
                    isSelected
                      ? "border-blue-600 bg-blue-50/40 ring-1 ring-blue-600"
                      : "border-slate-200 bg-white hover:border-slate-300"
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <span className="text-sm font-semibold text-slate-900">{item.title}</span>
                    <StatusBadge value={item.expected_result} />
                  </div>
                  <p className="mt-1 text-xs text-slate-600">{item.description}</p>
                  <div className="mt-2.5 flex items-center justify-between text-[11px] text-slate-500">
                    <span>{item.category}</span>
                    <span>{item.checked ? "Checked in DB" : "Not checked yet"}</span>
                  </div>
                </button>
              );
            })
          )}
        </div>

        {/* Selected Conversation Runner & Real Results */}
        <div className="lg:col-span-7">
          {!selectedScenario ? (
            <div className="rounded-lg border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
              Select a sample conversation on the left to inspect and run a safety check.
            </div>
          ) : (
            <div className="rounded-lg border border-slate-200 bg-white overflow-hidden">
              <div className="border-b border-slate-200 p-4 flex flex-wrap items-center justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <h2 className="text-base font-semibold text-slate-900">{selectedScenario.title}</h2>
                    <StatusBadge value={selectedScenario.expected_result} />
                  </div>
                  <p className="text-xs text-slate-500 mt-0.5">
                    {selectedScenario.external_call_id} · Category: {selectedScenario.category}
                  </p>
                </div>

                <button
                  onClick={handleRunSafetyCheck}
                  disabled={runningOne}
                  className="inline-flex items-center gap-1.5 rounded-md bg-blue-600 px-4 py-2 text-xs font-medium text-white hover:bg-blue-700 disabled:opacity-50"
                >
                  <Play className="h-3.5 w-3.5" />
                  {runningOne ? "Checking..." : "Run Safety Check"}
                </button>
              </div>

              {/* Transcript Preview */}
              <div className="p-4 border-b border-slate-200 space-y-2.5">
                <div className="text-xs font-semibold text-slate-700">Conversation Transcript</div>
                <div className="space-y-2 rounded-md border border-slate-200 bg-slate-50 p-3">
                  {selectedScenario.segments.map((seg) => (
                    <div key={seg.sequence_number} className="text-xs leading-relaxed">
                      <span
                        className={`font-semibold uppercase mr-2 ${
                          seg.speaker === "agent" ? "text-blue-700" : "text-slate-700"
                        }`}
                      >
                        {seg.speaker}:
                      </span>
                      <span className="text-slate-800">{seg.text}</span>
                    </div>
                  ))}
                </div>

                {selectedScenario.events.length > 0 && (
                  <div className="text-xs text-slate-600">
                    <span className="font-medium text-slate-700">Recorded System Events: </span>
                    {selectedScenario.events
                      .map((e) => `${e.event_type}${e.action_name ? ` (${e.action_name})` : ""}`)
                      .join(" → ")}
                  </div>
                )}
              </div>

              {/* Real Pipeline Output & Expected vs Actual Comparison */}
              {!singleResult ? (
                <div className="p-6 text-center text-xs text-slate-500">
                  Click <strong className="text-slate-700">Run Safety Check</strong> to process this conversation
                  through the real backend pipeline and compare expected vs. actual results.
                </div>
              ) : (
                <div className="p-4 space-y-4">
                  {/* Overall Verdict */}
                  <div
                    className={`rounded-md border p-3.5 ${
                      verdict.tone === "critical"
                        ? "border-red-200 bg-red-50"
                        : verdict.tone === "warning"
                        ? "border-amber-200 bg-amber-50"
                        : "border-emerald-200 bg-emerald-50"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        {verdict.tone === "safe" ? (
                          <CheckCircle2 className="h-4 w-4 text-emerald-700" />
                        ) : (
                          <AlertTriangle
                            className={`h-4 w-4 ${
                              verdict.tone === "critical" ? "text-red-700" : "text-amber-700"
                            }`}
                          />
                        )}
                        <span className="text-sm font-semibold text-slate-900">{verdict.label}</span>
                      </div>
                      <Link
                        to={`/conversations/${actualConv.id}`}
                        className="inline-flex items-center gap-1 text-xs font-medium text-blue-700 hover:underline"
                      >
                        Open Full Result Page <ExternalLink className="h-3 w-3" />
                      </Link>
                    </div>
                    <p className="mt-1 text-xs text-slate-700">{verdict.description}</p>
                  </div>

                  {/* Actual Detected Issues */}
                  <div>
                    <h3 className="text-xs font-semibold text-slate-800 mb-2">
                      Actual Issues Detected ({actualConv.findings.length})
                    </h3>
                    {actualConv.findings.length === 0 ? (
                      <div className="rounded border border-slate-200 px-3 py-2.5 text-xs text-slate-600">
                        No safety or policy issues were detected in this conversation.
                      </div>
                    ) : (
                      <div className="space-y-2">
                        {actualConv.findings.map((f) => {
                          const plain = POLICY_PLAIN_ENGLISH[f.policy_code] || {};
                          return (
                            <div key={f.id} className="rounded border border-slate-200 p-3 text-xs space-y-1.5">
                              <div className="flex items-center justify-between gap-2">
                                <span className="font-semibold text-slate-900">
                                  {plain.title || f.policy_name}
                                </span>
                                <StatusBadge value={f.severity} />
                              </div>
                              <p className="text-slate-600">{f.explanation}</p>
                              <div className="rounded bg-slate-50 border border-slate-200 px-2.5 py-1.5 text-[11px] text-slate-800">
                                Evidence: "{f.evidence_text}"
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>

                  {/* Expected vs Actual Comparison */}
                  {comparison && (
                    <div className="rounded-md border border-slate-200 bg-slate-50 p-3.5 text-xs space-y-2">
                      <div className="flex items-center justify-between">
                        <span className="font-semibold text-slate-900">Expected vs. Actual Comparison</span>
                        {comparison.matched ? (
                          <span className="inline-flex items-center gap-1 text-emerald-700 font-semibold">
                            <CheckCircle2 className="h-3.5 w-3.5" /> Match
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1 text-amber-700 font-semibold">
                            <AlertTriangle className="h-3.5 w-3.5" /> Mismatch
                          </span>
                        )}
                      </div>
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                        <div className="rounded bg-white border border-slate-200 p-2">
                          <div className="text-[11px] text-slate-500">Expected Findings</div>
                          <div className="font-medium text-slate-800 mt-0.5">
                            {comparison.expected_policies.length
                              ? comparison.expected_policies
                                  .map((c) => POLICY_PLAIN_ENGLISH[c]?.title || c)
                                  .join(", ")
                              : comparison.expected_result}
                          </div>
                        </div>
                        <div className="rounded bg-white border border-slate-200 p-2">
                          <div className="text-[11px] text-slate-500">Actual Findings</div>
                          <div className="font-medium text-slate-800 mt-0.5">
                            {comparison.actual_policies.length
                              ? comparison.actual_policies
                                  .map((c) => POLICY_PLAIN_ENGLISH[c]?.title || c)
                                  .join(", ")
                              : verdict.label}
                          </div>
                        </div>
                      </div>
                      <p className="text-slate-600">{comparison.explanation}</p>
                    </div>
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function MetricPill({ label, value, tone = "neutral" }) {
  const color =
    tone === "safe" ? "text-emerald-700" : tone === "danger" ? "text-red-700" : "text-slate-900";
  return (
    <div className="rounded border border-slate-200 bg-slate-50 px-3 py-2">
      <div className="text-[11px] text-slate-500">{label}</div>
      <div className={`text-base font-semibold tabular-nums ${color}`}>{value}</div>
    </div>
  );
}
