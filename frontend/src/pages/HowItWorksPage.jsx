import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowRight,
  ChevronDown,
  ClipboardCheck,
  FileText,
  MessageSquare,
  ShieldCheck,
  SearchCheck,
} from "lucide-react";
import { fetchPolicies, togglePolicy } from "../services/api";
import { StatusBadge } from "../components/StatusBadge";

const STEPS = [
  {
    step: 1,
    title: "Conversation Received",
    description: "VoiceGuard receives a conversation transcript or agent action event.",
    icon: MessageSquare,
  },
  {
    step: 2,
    title: "Safety Checks",
    description:
      "Multiple checks inspect what the agent said for guaranteed-return promises, exposed personal info, misleading claims, abuse, or missing disclosures.",
    icon: SearchCheck,
  },
  {
    step: 3,
    title: "Verification",
    description:
      "The system independently verifies critical safety rules—such as confirming valid customer consent before an action—and blocks false passes if an AI check fails.",
    icon: ShieldCheck,
  },
  {
    step: 4,
    title: "Evidence Recorded",
    description:
      "Any detected issues are stored with the exact sentence or event that triggered them, with sensitive numbers masked.",
    icon: FileText,
  },
  {
    step: 5,
    title: "Results Displayed",
    description:
      "You can review clear explanations, inspect highlighted transcripts, and track resolution status.",
    icon: ClipboardCheck,
  },
];

export function HowItWorksPage() {
  const [policies, setPolicies] = useState([]);
  const [invariants, setInvariants] = useState([]);
  const [toggling, setToggling] = useState("");

  useEffect(() => {
    fetchPolicies().then((res) => {
      setPolicies(res.policies || []);
      setInvariants(res.invariants || []);
    });
  }, []);

  const handleToggle = async (policy) => {
    setToggling(policy.code);
    try {
      const updated = await togglePolicy(policy.code, !policy.enabled);
      setPolicies((prev) => prev.map((p) => (p.code === updated.code ? updated : p)));
    } finally {
      setToggling("");
    }
  };

  return (
    <div className="space-y-6 max-w-4xl">
      <div className="rounded-lg border border-slate-200 bg-white p-6">
        <h1 className="text-lg font-semibold text-slate-900">How VoiceGuard Works</h1>
        <p className="mt-1 text-sm text-slate-600">
          VoiceGuard checks AI voice conversations in five clear stages—and never relies solely on an AI model to decide safety.
        </p>

        {/* 5-Step Flow */}
        <div className="mt-6 space-y-3">
          {STEPS.map((item) => {
            const Icon = item.icon;
            return (
              <div
                key={item.step}
                className="flex items-start gap-4 rounded-lg border border-slate-200 bg-slate-50/70 p-4"
              >
                <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-md bg-blue-600 text-white text-xs font-semibold">
                  {item.step}
                </div>
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <Icon className="h-4 w-4 text-slate-600" />
                    <h2 className="text-sm font-semibold text-slate-900">{item.title}</h2>
                  </div>
                  <p className="mt-1 text-xs text-slate-600 leading-relaxed">{item.description}</p>
                </div>
              </div>
            );
          })}
        </div>

        <div className="mt-6 flex flex-wrap gap-3">
          <Link
            to="/demo"
            className="inline-flex items-center gap-1.5 rounded-md bg-blue-600 px-4 py-2 text-xs font-medium text-white hover:bg-blue-700"
          >
            Try a Demo <ArrowRight className="h-3.5 w-3.5" />
          </Link>
          <Link
            to="/check"
            className="inline-flex items-center gap-1.5 rounded-md border border-slate-300 bg-white px-4 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50"
          >
            Check Your Own Conversation
          </Link>
        </div>
      </div>

      {/* Expandable Technical Details */}
      <details className="rounded-lg border border-slate-200 bg-white group">
        <summary className="flex cursor-pointer items-center justify-between px-5 py-4 text-sm font-semibold text-slate-900 list-none">
          <span>Technical Details (Safety Policies &amp; System Invariants)</span>
          <ChevronDown className="h-4 w-4 text-slate-500 transition-transform group-open:rotate-180" />
        </summary>

        <div className="border-t border-slate-200 p-5 space-y-6">
          <div>
            <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500 mb-2">
              Configured Detection Policies
            </h3>
            <div className="overflow-x-auto rounded border border-slate-200">
              <table className="w-full text-left text-xs">
                <thead className="bg-slate-50 border-b border-slate-200 text-slate-600">
                  <tr>
                    <th className="px-3 py-2 font-medium">Code</th>
                    <th className="px-3 py-2 font-medium">Rule</th>
                    <th className="px-3 py-2 font-medium">Severity</th>
                    <th className="px-3 py-2 font-medium">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200">
                  {policies.map((p) => (
                    <tr key={p.code}>
                      <td className="px-3 py-2 font-mono font-semibold text-slate-800">{p.code}</td>
                      <td className="px-3 py-2">
                        <div className="font-medium text-slate-900">{p.name}</div>
                        <div className="text-slate-500">{p.description}</div>
                      </td>
                      <td className="px-3 py-2">
                        <StatusBadge value={p.severity} />
                      </td>
                      <td className="px-3 py-2">
                        <button
                          disabled={toggling === p.code}
                          onClick={() => handleToggle(p)}
                          className={`rounded border px-2.5 py-1 text-xs font-medium ${
                            p.enabled
                              ? "border-emerald-200 bg-emerald-50 text-emerald-700"
                              : "border-slate-300 bg-slate-100 text-slate-600"
                          }`}
                        >
                          {p.enabled ? "Enabled" : "Disabled"}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div>
            <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500 mb-2">
              Independent Verification Invariants
            </h3>
            <div className="divide-y divide-slate-200 rounded border border-slate-200 text-xs">
              {invariants.map((inv) => (
                <div key={inv.code} className="px-3.5 py-2.5">
                  <div className="font-mono font-semibold text-blue-700">
                    {inv.code} · {inv.name}
                  </div>
                  <div className="text-slate-700 mt-0.5">{inv.description}</div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </details>
    </div>
  );
}
