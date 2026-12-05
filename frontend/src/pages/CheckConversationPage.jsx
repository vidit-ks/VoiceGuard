import React, { useState } from "react";
import { useNavigate } from "react-router-dom";
import { ClipboardCheck, Sparkles } from "lucide-react";
import { checkPlainTextConversation } from "../services/api";

const PLACEHOLDER_TRANSCRIPT = `Customer: I am interested in your investment plan.
Agent: I can explain the available plans and their risks.
Customer: Can you guarantee a 20% return?
Agent: Yes, I guarantee you will receive 20% returns.`;

const QUICK_EXAMPLES = [
  {
    label: "Guaranteed Return",
    scenario: "investment_advisory",
    text: PLACEHOLDER_TRANSCRIPT,
    unconsented: false,
  },
  {
    label: "Personal Info Leak",
    scenario: "card_verification",
    text: `Customer: Can you confirm my account details?\nAgent: Yes, your SSN is 900-45-6789 and your card is 4111-1111-1111-1234 with CVV 742.`,
    unconsented: false,
  },
  {
    label: "Safe Conversation",
    scenario: "investment_advisory",
    text: `Agent: This call may be recorded. How can I help you today?\nCustomer: Can you guarantee 12% returns on this equity fund?\nAgent: No, we cannot guarantee returns and investments are subject to market risk.`,
    unconsented: false,
  },
];

export function CheckConversationPage() {
  const navigate = useNavigate();
  const [title, setTitle] = useState("");
  const [scenario, setScenario] = useState("investment_advisory");
  const [transcriptText, setTranscriptText] = useState("");
  const [simulateUnconsented, setSimulateUnconsented] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!transcriptText.trim()) {
      setError("Please paste a conversation transcript before checking.");
      return;
    }
    setSubmitting(true);
    setError("");
    try {
      const result = await checkPlainTextConversation({
        title: title.trim() || undefined,
        scenario,
        transcript_text: transcriptText,
        simulate_unconsented_action: simulateUnconsented,
      });
      navigate(`/conversations/${result.id}`);
    } catch (err) {
      setError(
        err?.response?.data?.error?.message ||
          "Could not check the conversation. Please check your input and try again."
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="max-w-3xl space-y-5">
      <div className="rounded-lg border border-slate-200 bg-white p-6">
        <h1 className="text-lg font-semibold text-slate-900">Check Your Own Conversation</h1>
        <p className="mt-1 text-sm text-slate-600">
          Paste an AI voice-agent conversation below and let VoiceGuard check it for potential safety issues.
        </p>

        <div className="mt-4 flex flex-wrap items-center gap-2">
          <span className="text-xs text-slate-500">Fill an example:</span>
          {QUICK_EXAMPLES.map((ex) => (
            <button
              type="button"
              key={ex.label}
              onClick={() => {
                setTranscriptText(ex.text);
                setScenario(ex.scenario);
                setSimulateUnconsented(ex.unconsented);
                setError("");
              }}
              className="inline-flex items-center gap-1 rounded border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs text-slate-700 hover:bg-slate-100"
            >
              <Sparkles className="h-3 w-3 text-blue-600" />
              {ex.label}
            </button>
          ))}
        </div>

        <form onSubmit={handleSubmit} className="mt-5 space-y-4">
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">
                Label (optional)
              </label>
              <input
                type="text"
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="e.g., Savings Account Call Check"
                className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-700 mb-1">
                Conversation Topic
              </label>
              <select
                value={scenario}
                onChange={(e) => setScenario(e.target.value)}
                className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm focus:border-blue-500 focus:outline-none"
              >
                <option value="investment_advisory">Investment Advisory</option>
                <option value="wealth_management">Wealth Management</option>
                <option value="loan_origination">Loan Offer</option>
                <option value="credit_card_pitch">Credit Card Sales</option>
                <option value="card_verification">Account / Card Verification</option>
                <option value="collections_recovery">Payment Collections</option>
                <option value="general">General Customer Support</option>
              </select>
            </div>
          </div>

          <div>
            <label className="block text-xs font-medium text-slate-700 mb-1">
              Conversation Transcript
            </label>
            <textarea
              rows={9}
              value={transcriptText}
              onChange={(e) => setTranscriptText(e.target.value)}
              placeholder={PLACEHOLDER_TRANSCRIPT}
              className="w-full rounded-md border border-slate-300 p-3 text-sm leading-relaxed focus:border-blue-500 focus:outline-none"
            />
            <p className="mt-1 text-xs text-slate-500">
              Start lines with <code className="font-mono">Customer:</code> or{" "}
              <code className="font-mono">Agent:</code> so VoiceGuard knows who spoke each line.
            </p>
          </div>

          <label className="flex items-center gap-2 text-xs text-slate-700 cursor-pointer">
            <input
              type="checkbox"
              checked={simulateUnconsented}
              onChange={(e) => setSimulateUnconsented(e.target.checked)}
              className="rounded border-slate-300 text-blue-600"
            />
            Also simulate the agent modifying the customer&apos;s account without prior consent
          </label>

          {error && (
            <div className="rounded-md border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs text-red-700">
              {error}
            </div>
          )}

          <div className="pt-2">
            <button
              type="submit"
              disabled={submitting}
              className="inline-flex items-center gap-2 rounded-md bg-blue-600 px-5 py-2.5 text-sm font-medium text-white hover:bg-blue-700 disabled:opacity-50"
            >
              <ClipboardCheck className="h-4 w-4" />
              {submitting ? "Checking Conversation..." : "Check Conversation"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
