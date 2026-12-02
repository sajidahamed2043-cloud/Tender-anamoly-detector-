import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { vi, describe, it, expect, beforeEach } from "vitest";
import App from "./App.jsx";

const MOCK_STATS = {
  total_tenders: 650,
  total_vendors: 120,
  flagged_by_level: { High: 98, Medium: 91, Low: 461 },
  suspicious_clusters_count: 4,
  suspicious_vendors_count: 16,
  departments: ["Public Works Department", "State Highway Authority"],
  top_departments_by_risk: [
    { department: "Public Works Department", high_risk_count: 20, avg_risk_score: 35.2 },
  ],
};

const MOCK_TENDERS_ALL = {
  total: 2,
  page: 1,
  page_size: 15,
  total_pages: 1,
  items: [
    {
      tender_id: "TND-0329",
      department: "Public Works Department",
      category: "roads",
      district: "North District",
      estimated_cost: 38964000,
      published_date: "2024-06-12",
      closing_date: "2024-07-01",
      risk_score: 84.7,
      risk_level: "High",
      flags_triggered: ["repeated_bidder_pairs", "rotating_winners"],
      flags_summary: "repeated_bidder_pairs, rotating_winners",
      is_anomaly: true,
      suspicious_cluster_id: 0,
    },
    {
      tender_id: "TND-0001",
      department: "State Highway Authority",
      category: "drainage",
      district: "East District",
      estimated_cost: 5000000,
      published_date: "2024-02-10",
      closing_date: "2024-03-01",
      risk_score: 15.2,
      risk_level: "Low",
      flags_triggered: [],
      flags_summary: "None",
      is_anomaly: false,
      suspicious_cluster_id: null,
    },
  ],
};

const MOCK_DETAIL = {
  tender: {
    tender_id: "TND-0329",
    department: "Public Works Department",
    category: "roads",
    district: "North District",
    estimated_cost: 38964000,
    published_date: "2024-06-12",
    closing_date: "2024-07-01",
    risk_score: 84.7,
    risk_level: "High",
    combined_rule_score: 0.8154,
    flags_triggered: ["repeated_bidder_pairs", "rotating_winners"],
    combined_reason: "[rotating_winners] Regular rotation",
    suspicious_cluster_id: 0,
  },
  bids: [
    {
      bidder_id: "VND-0014",
      vendor_name: "Acme Infra",
      quoted_price: 38989728.15,
      rank: 1,
      is_winner: true,
      cluster_id: 0,
      in_suspicious_cluster: true,
    },
  ],
  rule_screens: [
    { screen: "rotating_winners", flagged: true, score: 0.99, reason: "Regular rotation" },
  ],
  anomaly: {
    anomaly_score: 72.5,
    anomaly_percentile: 97.0,
    is_anomaly: true,
    top_anomaly_features: "avg_bidder_cooccurrence (|z|=6.1)",
  },
  bidder_clusters: [
    {
      cluster_id: 0,
      is_suspicious: true,
      cluster_size: 5,
      avg_edge_weight: 13.0,
      internal_density: 1.0,
      bidders_in_tender: ["VND-0014"],
    },
  ],
};

describe("TenderGuard Dashboard", () => {
  beforeEach(() => {
    global.fetch = vi.fn((url) => {
      const urlStr = String(url);
      if (urlStr.includes("/stats")) {
        return Promise.resolve({ ok: true, json: () => Promise.resolve(MOCK_STATS) });
      }
      if (urlStr.includes("/tenders/TND-0329")) {
        return Promise.resolve({ ok: true, json: () => Promise.resolve(MOCK_DETAIL) });
      }
      if (urlStr.includes("/tenders?")) {
        if (urlStr.includes("risk_level=High")) {
          return Promise.resolve({
            ok: true,
            json: () =>
              Promise.resolve({
                ...MOCK_TENDERS_ALL,
                total: 1,
                items: [MOCK_TENDERS_ALL.items[0]],
              }),
          });
        }
        return Promise.resolve({ ok: true, json: () => Promise.resolve(MOCK_TENDERS_ALL) });
      }
      if (urlStr.includes("/vendors?")) {
        return Promise.resolve({
          ok: true,
          json: () =>
            Promise.resolve({
              total: 1,
              page: 1,
              page_size: 25,
              total_pages: 1,
              items: [
                {
                  vendor_id: "VND-0014",
                  name: "Acme Infra",
                  cluster_id: 0,
                  cluster_size: 5,
                  in_suspicious_cluster: true,
                  flagged_tenders_count: 12,
                  total_tenders_count: 15,
                  overall_win_share: 0.33,
                  avg_win_price_gap_vs_estimate: 0.02,
                  degree: 4,
                },
              ],
            }),
        });
      }
      if (urlStr.includes("/analytics")) {
        return Promise.resolve({
          ok: true,
          json: () =>
            Promise.resolve({
              by_department: [
                {
                  department: "Public Works Department",
                  total_tenders: 110,
                  high_risk_count: 20,
                  medium_risk_count: 15,
                  flagged_rate: 0.3182,
                  flagged_spend: 250000000,
                  avg_risk_score: 35.2,
                },
              ],
              by_category: [
                {
                  category: "roads",
                  total_tenders: 220,
                  high_risk_count: 35,
                  medium_risk_count: 30,
                  flagged_rate: 0.2955,
                  flagged_spend: 500000000,
                  avg_risk_score: 32.1,
                },
              ],
              by_district: [
                {
                  district: "North District",
                  total_tenders: 80,
                  high_risk_count: 12,
                  medium_risk_count: 10,
                  flagged_rate: 0.275,
                  flagged_spend: 180000000,
                  avg_risk_score: 30.4,
                },
              ],
              score_distribution: [
                { bucket: "0-10", count: 100 },
                { bucket: "10-20", count: 200 },
                { bucket: "20-30", count: 161 },
                { bucket: "30-40", count: 91 },
                { bucket: "40-50", count: 50 },
                { bucket: "50-60", count: 30 },
                { bucket: "60-70", count: 12 },
                { bucket: "70-80", count: 6 },
                { bucket: "80-90", count: 0 },
                { bucket: "90-100", count: 0 },
              ],
              rule_trigger_counts: {
                repeated_bidder_pairs: 107,
                rotating_winners: 38,
                cover_bid_clustering: 44,
                price_close_to_estimate: 33,
              },
            }),
        });
      }
      return Promise.resolve({ ok: true, json: () => Promise.resolve({ nodes: [], links: [] }) });
    });
  });

  it("renders stats, filters tenders by risk_level, and opens evidence panel", async () => {
    render(<App />);

    // Stats and initial tender rows render
    expect(await screen.findByText("650")).toBeInTheDocument();
    expect(await screen.findByText("TND-0329")).toBeInTheDocument();
    expect(screen.getByText("TND-0001")).toBeInTheDocument();

    // Filter to High risk only -> TND-0001 disappears
    fireEvent.change(screen.getByLabelText("Risk Level"), {
      target: { value: "High" },
    });
    await waitFor(() => {
      expect(screen.queryByText("TND-0001")).not.toBeInTheDocument();
    });
    expect(screen.getByText("TND-0329")).toBeInTheDocument();

    // Click TND-0329 -> evidence panel populates with bids, anomaly drivers, Auditor Review & Export Case Dossier
    fireEvent.click(screen.getByText("TND-0329"));
    expect(await screen.findByText("VND-0014")).toBeInTheDocument();
    expect(screen.getByText(/avg_bidder_cooccurrence/)).toBeInTheDocument();
    expect(screen.getByLabelText("Auditor Review Status")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Save Review/i })).toBeInTheDocument();
    const dossierLink = screen.getByRole("link", { name: /Export Case Dossier/i });
    expect(dossierLink).toHaveAttribute(
      "href",
      expect.stringContaining("/tenders/TND-0329/dossier")
    );

    // Review Status filter dropdown is present
    expect(screen.getByLabelText("Review Status")).toBeInTheDocument();

    // Export Audit CSV link reflects active High risk filter
    const exportLink = screen.getByRole("link", { name: /Export Audit CSV/i });
    expect(exportLink).toHaveAttribute("href", expect.stringContaining("/export?risk_level=High"));

    // Upload Dataset button opens the Upload modal
    fireEvent.click(screen.getByRole("button", { name: /Upload Dataset/i }));
    expect(screen.getByRole("dialog", { name: /Upload Dataset/i })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Cancel/i }));

    // Vendors tab renders Vendor Directory table
    fireEvent.click(screen.getByRole("button", { name: /^Vendors$/i }));
    expect(await screen.findByText("Acme Infra")).toBeInTheDocument();

    // Analytics tab renders Risk Score Distribution and Department Risk Breakdown
    fireEvent.click(screen.getByRole("button", { name: /^Analytics$/i }));
    expect(await screen.findByText("Risk Score Distribution (0–100)")).toBeInTheDocument();
    expect(screen.getByText("Department Risk Breakdown")).toBeInTheDocument();
  });
});
