import axios from "axios";

const api = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || "",
  timeout: 30000,
});

export const fetchHealth = () => api.get("/health").then((r) => r.data);
export const fetchDashboardSummary = () => api.get("/api/dashboard/summary").then((r) => r.data);
export const fetchConversations = (params) => api.get("/api/conversations", { params }).then((r) => r.data);
export const fetchConversationDetail = (id) => api.get(`/api/conversations/${id}`).then((r) => r.data);
export const checkPlainTextConversation = (payload) =>
  api.post("/api/conversations/check-text", payload).then((r) => r.data);
export const processConversation = (id, payload = {}) =>
  api.post(`/api/conversations/${id}/process`, payload).then((r) => r.data);
export const fetchViolations = (params) => api.get("/api/violations", { params }).then((r) => r.data);
export const fetchViolationDetail = (id) => api.get(`/api/violations/${id}`).then((r) => r.data);
export const updateViolationStatus = (id, payload) =>
  api.patch(`/api/violations/${id}/status`, payload).then((r) => r.data);
export const fetchPolicies = () => api.get("/api/policies").then((r) => r.data);
export const togglePolicy = (code, enabled) =>
  api.patch(`/api/policies/${code}`, { enabled }).then((r) => r.data);
export const fetchSettings = () => api.get("/api/settings").then((r) => r.data);
export const testSettingsConnections = () =>
  api.post("/api/settings/test-connections").then((r) => r.data);

export const fetchDemoScenarios = () => api.get("/api/demo/scenarios").then((r) => r.data);
export const runSingleDemo = (externalCallId) =>
  api.post(`/api/demo/run/${encodeURIComponent(externalCallId)}`).then((r) => r.data);
export const runAllDemos = () => api.post("/api/demo/run-all").then((r) => r.data);
export const resetDemoData = (reprocess = true) =>
  api.post("/api/demo/reset", null, { params: { reprocess } }).then((r) => r.data);

export default api;
