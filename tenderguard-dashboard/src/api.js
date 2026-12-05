const API_BASE = import.meta.env.VITE_API_URL || "http://127.0.0.1:8000";

async function fetchJson(path, options) {
  const res = await fetch(`${API_BASE}${path}`, options);
  if (!res.ok) {
    let detail = `API ${res.status}: ${path}`;
    try {
      const body = await res.json();
      if (body && body.detail) detail = body.detail;
    } catch {
      // ignore non-JSON error bodies
    }
    throw new Error(detail);
  }
  return res.json();
}

export function fetchStats() {
  return fetchJson("/stats");
}

export function fetchAnalytics() {
  return fetchJson("/analytics");
}

export function fetchTenders(params = {}) {
  const qs = new URLSearchParams();
  Object.entries(params).forEach(([key, val]) => {
    if (val !== undefined && val !== null && val !== "") {
      qs.set(key, String(val));
    }
  });
  return fetchJson(`/tenders?${qs.toString()}`);
}

export function fetchTenderDetail(tenderId) {
  return fetchJson(`/tenders/${encodeURIComponent(tenderId)}`);
}

export function fetchVendorDetail(vendorId) {
  return fetchJson(`/vendors/${encodeURIComponent(vendorId)}`);
}

export function fetchVendors(params = {}) {
  const qs = new URLSearchParams();
  Object.entries(params).forEach(([key, val]) => {
    if (val !== undefined && val !== null && val !== "") {
      qs.set(key, String(val));
    }
  });
  return fetchJson(`/vendors?${qs.toString()}`);
}

export function fetchGraph({
  suspiciousOnly = true,
  minWeight = null,
  upToPeriod = null,
} = {}) {
  const qs = new URLSearchParams({ suspicious_only: String(suspiciousOnly) });
  if (minWeight && Number(minWeight) > 1) {
    qs.set("min_weight", String(minWeight));
  }
  if (upToPeriod) {
    qs.set("up_to_period", String(upToPeriod));
  }
  return fetchJson(`/graph?${qs.toString()}`);
}

export function fetchRingsTimeline() {
  return fetchJson("/rings/timeline");
}

export function uploadDataset({ tendersFile, bidsFile, vendorsFile }) {
  const formData = new FormData();
  formData.append("tenders_file", tendersFile);
  formData.append("bids_file", bidsFile);
  formData.append("vendors_file", vendorsFile);
  return fetchJson("/upload", { method: "POST", body: formData });
}

export function updateTenderReview(tenderId, { review_status, auditor_notes }) {
  return fetchJson(`/tenders/${encodeURIComponent(tenderId)}/review`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ review_status, auditor_notes }),
  });
}

export function getExportUrl(riskLevel = "", reviewStatus = "") {
  const qs = new URLSearchParams();
  if (riskLevel) {
    qs.set("risk_level", riskLevel);
  }
  if (reviewStatus) {
    qs.set("review_status", reviewStatus);
  }
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  return `${API_BASE}/export${suffix}`;
}

export function getDossierUrl(tenderId) {
  return `${API_BASE}/tenders/${encodeURIComponent(tenderId)}/dossier`;
}

export function simulateTender(tenderId, bids) {
  return fetchJson(`/tenders/${encodeURIComponent(tenderId)}/simulate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ bids }),
  });
}

export function fetchSandboxPresets() {
  return fetchJson("/sandbox/presets");
}

export function runSandboxTender(payload) {
  return fetchJson("/sandbox/test-tender", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}
