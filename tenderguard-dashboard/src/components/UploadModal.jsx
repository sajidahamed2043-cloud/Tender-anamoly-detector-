import React, { useState } from "react";
import { uploadDataset } from "../api";

export default function UploadModal({ open, onClose, onUploadSuccess }) {
  const [tendersFile, setTendersFile] = useState(null);
  const [bidsFile, setBidsFile] = useState(null);
  const [vendorsFile, setVendorsFile] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  if (!open) return null;

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!tendersFile || !bidsFile || !vendorsFile) {
      setError("Please select all three CSV files (tenders.csv, bids.csv, vendors.csv).");
      return;
    }
    setSubmitting(true);
    setError("");
    try {
      const updatedStats = await uploadDataset({
        tendersFile,
        bidsFile,
        vendorsFile,
      });
      onUploadSuccess(updatedStats);
      onClose();
    } catch (err) {
      setError(err.message || "Upload failed.");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Upload Dataset">
      <div className="modal-card">
        <div className="modal-header">
          <h2>Upload Procurement Dataset</h2>
          <button
            type="button"
            className="btn"
            onClick={onClose}
            disabled={submitting}
          >
            Close
          </button>
        </div>
        <p className="muted" style={{ marginTop: 0, fontSize: "12.5px" }}>
          Upload visible <code>tenders.csv</code>, <code>bids.csv</code>, and{" "}
          <code>vendors.csv</code> files. Label columns (<code>is_collusive</code>,{" "}
          <code>pattern_type</code>) are strictly rejected.
        </p>

        {error && <div className="error-banner">{error}</div>}

        <form onSubmit={handleSubmit} className="upload-form">
          <label className="upload-field">
            <span>tenders.csv</span>
            <input
              type="file"
              accept=".csv,text/csv"
              aria-label="tenders.csv"
              onChange={(e) => setTendersFile(e.target.files?.[0] || null)}
              disabled={submitting}
            />
          </label>
          <label className="upload-field">
            <span>bids.csv</span>
            <input
              type="file"
              accept=".csv,text/csv"
              aria-label="bids.csv"
              onChange={(e) => setBidsFile(e.target.files?.[0] || null)}
              disabled={submitting}
            />
          </label>
          <label className="upload-field">
            <span>vendors.csv</span>
            <input
              type="file"
              accept=".csv,text/csv"
              aria-label="vendors.csv"
              onChange={(e) => setVendorsFile(e.target.files?.[0] || null)}
              disabled={submitting}
            />
          </label>

          <div className="modal-actions">
            <button type="button" className="btn" onClick={onClose} disabled={submitting}>
              Cancel
            </button>
            <button type="submit" className="btn btn-primary" disabled={submitting}>
              {submitting ? "Running Pipeline..." : "Upload & Analyze"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
