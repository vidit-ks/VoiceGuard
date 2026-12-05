import React, { useEffect, useState } from "react";
import { ChevronDown, RefreshCw } from "lucide-react";
import { fetchSettings, testSettingsConnections } from "../services/api";
import { StatusBadge } from "../components/StatusBadge";

export function SettingsPage() {
  const [settings, setSettings] = useState(null);
  const [liveProbe, setLiveProbe] = useState(null);
  const [loading, setLoading] = useState(true);
  const [testing, setTesting] = useState(false);

  useEffect(() => {
    fetchSettings()
      .then((res) => setSettings(res))
      .finally(() => setLoading(false));
  }, []);

  const handleTestConnections = async () => {
    setTesting(true);
    try {
      const res = await testSettingsConnections();
      setLiveProbe(res);
    } finally {
      setTesting(false);
    }
  };

  if (loading && !settings) {
    return <div className="py-12 text-center text-sm text-slate-500">Loading settings...</div>;
  }

  const app = settings?.application || {};
  const db = settings?.database || {};
  const ai = settings?.ai_integrations || {};

  const geminiStatus =
    liveProbe?.gemini?.status ||
    (!ai.gemini_api_key_configured || !ai.gemini_enabled ? "Not Configured" : "Configured");
  const geminiDetail =
    liveProbe?.gemini?.detail ||
    (ai.gemini_api_key_configured
      ? "API key loaded from server environment. Click Test Connection to verify live response."
      : "No Gemini API key configured. Core deterministic safety checks remain operational.");

  const hfStatus =
    liveProbe?.huggingface?.status ||
    (!ai.huggingface_token_configured || !ai.huggingface_enabled ? "Not Configured" : "Configured");
  const hfDetail =
    liveProbe?.huggingface?.detail ||
    (ai.huggingface_token_configured
      ? `Token loaded for ${ai.huggingface_model}. Click Test Connection to verify model availability.`
      : "No Hugging Face token configured. Deterministic language safety checks remain operational.");

  const piiStatus =
    liveProbe?.pii_detection?.status || (ai.presidio_enabled ? "Available" : "Unavailable");
  const piiDetail =
    liveProbe?.pii_detection?.detail ||
    (ai.presidio_enabled
      ? "Presidio personal information scanner is active."
      : "Presidio PII scanner is disabled.");

  const dbStatus = liveProbe?.database?.status || (db.connected ? "Connected" : "Disconnected");
  const backendStatus = liveProbe?.backend?.status || "Online";

  return (
    <div className="space-y-5 max-w-3xl">
      <div className="rounded-lg border border-slate-200 bg-white overflow-hidden">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-5 py-4">
          <div>
            <h1 className="text-base font-semibold text-slate-900">AI Services &amp; System Health</h1>
            <p className="text-xs text-slate-500 mt-0.5">
              Credentials are read securely from the server environment and are never shown in the browser.
            </p>
          </div>
          <button
            onClick={handleTestConnections}
            disabled={testing}
            className="inline-flex items-center gap-1.5 rounded-md bg-blue-600 px-3.5 py-2 text-xs font-medium text-white hover:bg-blue-700 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${testing ? "animate-spin" : ""}`} />
            {testing ? "Testing..." : "Test Connection"}
          </button>
        </div>

        <div className="divide-y divide-slate-200 text-xs">
          <ServiceRow name="Gemini" status={geminiStatus} detail={geminiDetail} />
          <ServiceRow name="Hugging Face" status={hfStatus} detail={hfDetail} />
          <ServiceRow name="PII Detection" status={piiStatus} detail={piiDetail} />
          <ServiceRow
            name="Database"
            status={dbStatus}
            detail={liveProbe?.database?.detail || `Connected (${db.dialect})`}
          />
          <ServiceRow
            name="Backend"
            status={backendStatus}
            detail={liveProbe?.backend?.detail || `${app.name} API server is running`}
          />
        </div>
      </div>

      {/* Expandable Technical Details */}
      <details className="rounded-lg border border-slate-200 bg-white group">
        <summary className="flex cursor-pointer items-center justify-between px-5 py-3.5 text-sm font-semibold text-slate-900 list-none">
          <span>Technical Details</span>
          <ChevronDown className="h-4 w-4 text-slate-500 transition-transform group-open:rotate-180" />
        </summary>
        <div className="border-t border-slate-200 divide-y divide-slate-200 text-xs">
          <TechRow label="Environment" value={app.environment} />
          <TechRow label="Version" value={app.version} />
          <TechRow label="Database Dialect" value={`${db.dialect} (${db.url_masked})`} />
          <TechRow label="Queue Mode" value={app.queue_backend} />
          <TechRow label="Gemini Model" value={ai.gemini_model} />
          <TechRow label="Hugging Face Model" value={ai.huggingface_model} />
        </div>
      </details>
    </div>
  );
}

function ServiceRow({ name, status, detail }) {
  return (
    <div className="px-5 py-3.5 flex items-start justify-between gap-4">
      <div>
        <div className="text-sm font-medium text-slate-900">{name}</div>
        <p className="mt-0.5 text-slate-600">{detail}</p>
      </div>
      <StatusBadge value={status} />
    </div>
  );
}

function TechRow({ label, value }) {
  return (
    <div className="px-5 py-2.5 flex items-center justify-between gap-3">
      <span className="text-slate-500">{label}</span>
      <span className="font-mono text-slate-800">{value}</span>
    </div>
  );
}
