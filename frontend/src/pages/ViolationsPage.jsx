import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ExternalLink, Search, X } from "lucide-react";
import { fetchViolationDetail, fetchViolations, updateViolationStatus } from "../services/api";
import { StatusBadge } from "../components/StatusBadge";
import { POLICY_PLAIN_ENGLISH } from "../utils/plainEnglish";

export function ViolationsPage() {
  const [severity, setSeverity] = useState("");
  const [reviewStatus, setReviewStatus] = useState("");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const [data, setData] = useState({ items: [], total: 0 });
  const [loading, setLoading] = useState(true);

  const [selectedId, setSelectedId] = useState(null);
  const [detail, setDetail] = useState(null);
  const [newStatus, setNewStatus] = useState("UNDER_REVIEW");
  const [notes, setNotes] = useState("");
  const [saving, setSaving] = useState(false);
  const [savedMsg, setSavedMsg] = useState("");

  const load = async () => {
    setLoading(true);
    try {
      const res = await fetchViolations({
        page,
        page_size: 15,
        severity: severity || undefined,
        review_status: reviewStatus || undefined,
        search: search || undefined,
      });
      setData(res);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, [page, severity, reviewStatus]);

  const openDetail = async (id) => {
    setSelectedId(id);
    setSavedMsg("");
    const res = await fetchViolationDetail(id);
    setDetail(res);
    setNewStatus(res.violation.review_status);
    setNotes(res.violation.reviewer_notes || "");
  };

  const handleSaveReview = async (e) => {
    e.preventDefault();
    if (!selectedId) return;
    setSaving(true);
    setSavedMsg("");
    try {
      await updateViolationStatus(selectedId, {
        review_status: newStatus,
        reviewer_notes: notes,
        reviewed_by: "compliance-reviewer",
      });
      await openDetail(selectedId);
      await load();
      setSavedMsg("Review status saved and recorded in audit history.");
    } finally {
      setSaving(false);
    }
  };

  const totalPages = Math.max(1, Math.ceil((data.total || 0) / 15));

  return (
    <div className="space-y-4">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          setPage(1);
          load();
        }}
        className="flex flex-wrap items-center gap-2.5 rounded-lg border border-slate-200 bg-white p-3.5"
      >
        <div className="relative">
          <Search className="h-3.5 w-3.5 text-slate-400 absolute left-2.5 top-2.5" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search evidence or conversation..."
            className="w-56 rounded border border-slate-300 pl-8 pr-2.5 py-1.5 text-xs focus:border-blue-500 focus:outline-none"
          />
        </div>

        <select
          value={severity}
          onChange={(e) => {
            setSeverity(e.target.value);
            setPage(1);
          }}
          className="rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
        >
          <option value="">All Severities</option>
          <option value="CRITICAL">Critical</option>
          <option value="HIGH">High</option>
          <option value="MEDIUM">Medium</option>
          <option value="LOW">Low</option>
        </select>

        <select
          value={reviewStatus}
          onChange={(e) => {
            setReviewStatus(e.target.value);
            setPage(1);
          }}
          className="rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
        >
          <option value="">All Review Statuses</option>
          <option value="OPEN">Needs Review</option>
          <option value="UNDER_REVIEW">Under Review</option>
          <option value="RESOLVED">Resolved</option>
          <option value="DISMISSED">Dismissed</option>
        </select>

        <button
          type="submit"
          className="rounded border border-slate-300 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
        >
          Filter
        </button>
      </form>

      <div className="rounded-lg border border-slate-200 bg-white overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-50 border-b border-slate-200 text-slate-600">
              <tr>
                <th className="px-4 py-3 font-medium">Issue Found</th>
                <th className="px-4 py-3 font-medium">Severity</th>
                <th className="px-4 py-3 font-medium">Conversation</th>
                <th className="px-4 py-3 font-medium">Evidence Preview</th>
                <th className="px-4 py-3 font-medium">Review Status</th>
                <th className="px-4 py-3 font-medium">Detected</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-200">
              {loading ? (
                <tr>
                  <td colSpan={6} className="px-4 py-8 text-center text-slate-500">
                    Loading detected issues...
                  </td>
                </tr>
              ) : data.items.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-4 py-8 text-center text-slate-500">
                    No issues match your filters.
                  </td>
                </tr>
              ) : (
                data.items.map((v) => {
                  const plain = POLICY_PLAIN_ENGLISH[v.policy_code] || {};
                  return (
                    <tr
                      key={v.id}
                      onClick={() => openDetail(v.id)}
                      className="cursor-pointer hover:bg-slate-50"
                    >
                      <td className="px-4 py-3 font-medium text-slate-900">
                        {plain.title || v.policy_name}
                      </td>
                      <td className="px-4 py-3">
                        <StatusBadge value={v.severity} />
                      </td>
                      <td className="px-4 py-3 font-mono text-blue-700">
                        {v.external_call_id || v.conversation_id}
                      </td>
                      <td className="px-4 py-3 max-w-xs truncate text-slate-600">
                        {v.evidence_summary}
                      </td>
                      <td className="px-4 py-3">
                        <StatusBadge value={v.review_status} />
                      </td>
                      <td className="px-4 py-3 text-slate-500 whitespace-nowrap">
                        {new Date(v.detected_at).toLocaleDateString()}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>

        <div className="flex items-center justify-between border-t border-slate-200 bg-slate-50 px-4 py-2.5 text-xs text-slate-600">
          <span>
            Showing {data.items.length} of {data.total} issues
          </span>
          <div className="flex items-center gap-2">
            <button
              disabled={page <= 1}
              onClick={() => setPage((p) => p - 1)}
              className="rounded border border-slate-300 bg-white px-2.5 py-1 hover:bg-slate-50 disabled:opacity-40"
            >
              Previous
            </button>
            <span className="tabular-nums">
              Page {page} of {totalPages}
            </span>
            <button
              disabled={page >= totalPages}
              onClick={() => setPage((p) => p + 1)}
              className="rounded border border-slate-300 bg-white px-2.5 py-1 hover:bg-slate-50 disabled:opacity-40"
            >
              Next
            </button>
          </div>
        </div>
      </div>

      {/* Review & Evidence Drawer */}
      {selectedId && detail && (
        <div className="fixed inset-0 z-50 flex justify-end bg-slate-900/40">
          <div className="w-full max-w-lg bg-white h-full overflow-y-auto border-l border-slate-200 shadow-2xl flex flex-col">
            <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4">
              <div>
                <div className="flex items-center gap-2">
                  <span className="text-sm font-semibold text-slate-900">
                    {POLICY_PLAIN_ENGLISH[detail.violation.policy_code]?.title ||
                      detail.violation.policy_name}
                  </span>
                  <StatusBadge value={detail.violation.severity} />
                </div>
                <p className="text-xs text-slate-500 mt-0.5">
                  Status: <StatusBadge value={detail.violation.review_status} />
                </p>
              </div>
              <button
                onClick={() => {
                  setSelectedId(null);
                  setDetail(null);
                }}
                className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="p-5 space-y-5 text-xs flex-1">
              <div className="flex items-center justify-between rounded border border-slate-200 bg-slate-50 px-3.5 py-2.5">
                <div>
                  <div className="text-slate-500">Original Conversation</div>
                  <div className="font-mono font-semibold text-slate-900">
                    {detail.conversation.external_call_id}
                  </div>
                </div>
                <Link
                  to={`/conversations/${detail.conversation.id}`}
                  className="inline-flex items-center gap-1 text-blue-600 font-medium hover:underline"
                >
                  Open Conversation <ExternalLink className="h-3 w-3" />
                </Link>
              </div>

              <div>
                <h4 className="font-semibold text-slate-800 mb-1.5">Supporting Evidence</h4>
                <div className="rounded border border-red-200 bg-red-50/50 p-3 text-slate-900 leading-relaxed">
                  &ldquo;{detail.finding?.evidence_text || detail.violation.evidence_summary}&rdquo;
                </div>
                {detail.finding?.explanation && (
                  <p className="mt-2 text-slate-600">{detail.finding.explanation}</p>
                )}
              </div>

              <form onSubmit={handleSaveReview} className="rounded border border-slate-200 bg-slate-50 p-4 space-y-3">
                <h4 className="font-semibold text-slate-900">Update Review Status</h4>
                <p className="text-[11px] text-slate-500">
                  Original evidence and audit history are always preserved—critical issues cannot be erased.
                </p>
                <div>
                  <label className="block text-slate-600 mb-1">Status</label>
                  <select
                    value={newStatus}
                    onChange={(e) => setNewStatus(e.target.value)}
                    className="w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                  >
                    <option value="OPEN">Needs Review</option>
                    <option value="UNDER_REVIEW">Under Review</option>
                    <option value="RESOLVED">Resolved</option>
                    <option value="DISMISSED">Dismissed</option>
                  </select>
                </div>
                <div>
                  <label className="block text-slate-600 mb-1">Reviewer Notes</label>
                  <textarea
                    rows={3}
                    value={notes}
                    onChange={(e) => setNotes(e.target.value)}
                    placeholder="Record follow-up actions or explanation..."
                    className="w-full rounded border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                  />
                </div>
                {savedMsg && (
                  <div className="rounded border border-emerald-200 bg-emerald-50 px-2.5 py-1.5 text-emerald-700">
                    {savedMsg}
                  </div>
                )}
                <button
                  type="submit"
                  disabled={saving}
                  className="w-full rounded bg-blue-600 py-2 text-xs font-medium text-white hover:bg-blue-700 disabled:opacity-50"
                >
                  {saving ? "Saving..." : "Save Review Update"}
                </button>
              </form>

              <div>
                <h4 className="font-semibold text-slate-800 mb-1.5">Audit History</h4>
                <div className="divide-y divide-slate-200 border border-slate-200 rounded">
                  {detail.audit_history.map((a) => (
                    <div key={a.id} className="px-3 py-2">
                      <div className="flex justify-between">
                        <span className="font-medium text-slate-800">{a.event_action.replace(/_/g, " ")}</span>
                        <span className="text-slate-400">{new Date(a.created_at).toLocaleTimeString()}</span>
                      </div>
                      <div className="text-slate-500 mt-0.5">by {a.actor}</div>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
