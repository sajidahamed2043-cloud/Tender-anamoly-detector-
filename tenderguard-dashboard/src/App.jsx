import React, { useCallback, useEffect, useState } from "react";
import {
  fetchAnalytics,
  fetchGraph,
  fetchRingsTimeline,
  fetchStats,
  fetchTenderDetail,
  fetchTenders,
  fetchVendorDetail,
  fetchVendors,
} from "./api";
import StatsBar from "./components/StatsBar.jsx";
import TenderList from "./components/TenderList.jsx";
import TenderEvidencePanel from "./components/TenderEvidencePanel.jsx";
import NetworkGraphView from "./components/NetworkGraphView.jsx";
import VendorDirectory from "./components/VendorDirectory.jsx";
import AnalyticsView from "./components/AnalyticsView.jsx";
import UploadModal from "./components/UploadModal.jsx";
import GuidedTour, { TOUR_STEPS } from "./components/GuidedTour.jsx";
import RedTeamSandboxModal from "./components/RedTeamSandboxModal.jsx";

const WELCOME_DISMISSED_KEY = "tenderguard_welcome_dismissed";

const INITIAL_FILTERS = {
  department: "",
  risk_level: "",
  review_status: "",
  vendor_id: "",
  min_score: "",
  max_score: "",
  sort_by: "risk_score",
  sort_dir: "desc",
  use_feedback: false,
};

export default function App() {
  const [activeTab, setActiveTab] = useState("tenders");
  const [stats, setStats] = useState(null);
  const [error, setError] = useState("");
  const [uploadOpen, setUploadOpen] = useState(false);
  const [sandboxOpen, setSandboxOpen] = useState(false);
  const [dataVersion, setDataVersion] = useState(0);

  // Tender list state
  const [filters, setFilters] = useState(INITIAL_FILTERS);
  const [page, setPage] = useState(1);
  const [tendersPage, setTendersPage] = useState(null);
  const [tendersLoading, setTendersLoading] = useState(false);

  // Selected tender evidence state
  const [selectedTenderId, setSelectedTenderId] = useState(null);
  const [tenderDetail, setTenderDetail] = useState(null);
  const [detailLoading, setDetailLoading] = useState(false);

  // Network graph & vendor profile state
  const [suspiciousOnly, setSuspiciousOnly] = useState(true);
  const [minWeight, setMinWeight] = useState(3);
  const [upToPeriod, setUpToPeriod] = useState(null);
  const [graphData, setGraphData] = useState(null);
  const [graphLoading, setGraphLoading] = useState(false);
  const [ringsTimeline, setRingsTimeline] = useState(null);
  const [ringsTimelineLoading, setRingsTimelineLoading] = useState(false);
  const [selectedVendorId, setSelectedVendorId] = useState(null);
  const [selectedVendor, setSelectedVendor] = useState(null);
  const [vendorLoading, setVendorLoading] = useState(false);

  // Vendor directory state
  const [vendorFilters, setVendorFilters] = useState({
    search: "",
    suspicious_only: false,
    sort_by: "flagged_tenders",
    order: "desc",
  });
  const [vendorPage, setVendorPage] = useState(1);
  const [vendorsPageData, setVendorsPageData] = useState(null);
  const [vendorsLoading, setVendorsLoading] = useState(false);

  // Macro analytics state
  const [analytics, setAnalytics] = useState(null);
  const [analyticsLoading, setAnalyticsLoading] = useState(false);

  // Interactive Guided Walkthrough & welcome banner state
  const [tourOpen, setTourOpen] = useState(false);
  const [tourStep, setTourStep] = useState(0);
  const [welcomeDismissed, setWelcomeDismissed] = useState(() => {
    try {
      return window.localStorage.getItem(WELCOME_DISMISSED_KEY) === "true";
    } catch {
      return false;
    }
  });

  useEffect(() => {
    fetchStats()
      .then(setStats)
      .catch((err) => setError(`Failed to load stats: ${err.message}`));
  }, []);

  useEffect(() => {
    setTendersLoading(true);
    fetchTenders({ ...filters, page, page_size: 15 })
      .then((data) => {
        setTendersPage(data);
        setError("");
      })
      .catch((err) => setError(`Failed to load tenders: ${err.message}`))
      .finally(() => setTendersLoading(false));
  }, [filters, page, dataVersion]);

  useEffect(() => {
    if (!selectedTenderId) return;
    setDetailLoading(true);
    fetchTenderDetail(selectedTenderId)
      .then(setTenderDetail)
      .catch((err) => setError(`Failed to load tender detail: ${err.message}`))
      .finally(() => setDetailLoading(false));
  }, [selectedTenderId, dataVersion]);

  useEffect(() => {
    if (activeTab !== "network") return;
    setGraphLoading(true);
    fetchGraph({
      suspiciousOnly,
      minWeight: suspiciousOnly ? null : minWeight,
      upToPeriod,
    })
      .then(setGraphData)
      .catch((err) => setError(`Failed to load graph: ${err.message}`))
      .finally(() => setGraphLoading(false));
  }, [activeTab, suspiciousOnly, minWeight, upToPeriod, dataVersion]);

  useEffect(() => {
    if (activeTab !== "network") return;
    setRingsTimelineLoading(true);
    fetchRingsTimeline()
      .then(setRingsTimeline)
      .catch((err) => setError(`Failed to load ring timelines: ${err.message}`))
      .finally(() => setRingsTimelineLoading(false));
  }, [activeTab, dataVersion]);

  useEffect(() => {
    if (activeTab !== "vendors") return;
    setVendorsLoading(true);
    fetchVendors({ ...vendorFilters, page: vendorPage, page_size: 25 })
      .then((data) => {
        setVendorsPageData(data);
        setError("");
      })
      .catch((err) => setError(`Failed to load vendors: ${err.message}`))
      .finally(() => setVendorsLoading(false));
  }, [activeTab, vendorFilters, vendorPage, dataVersion]);

  useEffect(() => {
    if (activeTab !== "analytics") return;
    setAnalyticsLoading(true);
    fetchAnalytics()
      .then((data) => {
        setAnalytics(data);
        setError("");
      })
      .catch((err) => setError(`Failed to load analytics: ${err.message}`))
      .finally(() => setAnalyticsLoading(false));
  }, [activeTab, dataVersion]);

  const handleVendorFilterChange = (key, value) => {
    setVendorFilters((prev) => ({ ...prev, [key]: value }));
    setVendorPage(1);
  };

  const handleUploadSuccess = useCallback((updatedStats) => {
    setStats(updatedStats);
    setFilters(INITIAL_FILTERS);
    setPage(1);
    setSelectedTenderId(null);
    setTenderDetail(null);
    setSelectedVendor(null);
    setUpToPeriod(null);
    setError("");
    setDataVersion((v) => v + 1);
  }, []);

  const handleFilterChange = (key, value) => {
    setFilters((prev) => ({ ...prev, [key]: value }));
    setPage(1);
  };

  const handleResetFilters = () => {
    setFilters(INITIAL_FILTERS);
    setPage(1);
  };

  const handleSelectVendor = useCallback((vendorId, { switchTab = "network" } = {}) => {
    if (switchTab) {
      setActiveTab(switchTab);
    }
    setSelectedVendorId(vendorId);
    setVendorLoading(true);
    fetchVendorDetail(vendorId)
      .then(setSelectedVendor)
      .catch((err) => setError(`Failed to load vendor: ${err.message}`))
      .finally(() => setVendorLoading(false));
  }, []);

  const handleReviewSaved = useCallback((updatedReview) => {
    setTenderDetail((prev) =>
      prev
        ? {
            ...prev,
            review: updatedReview,
            tender: {
              ...prev.tender,
              review_status: updatedReview.review_status,
              auditor_notes: updatedReview.auditor_notes,
            },
          }
        : prev
    );
    fetchStats().then(setStats).catch(() => {});
    setDataVersion((v) => v + 1);
  }, []);

  const handleJumpToTender = useCallback((tenderId) => {
    setSelectedTenderId(tenderId);
    setActiveTab("tenders");
  }, []);

  const applyTourStep = useCallback(
    (idx) => {
      const clamped = Math.max(0, Math.min(idx, TOUR_STEPS.length - 1));
      const step = TOUR_STEPS[clamped];
      setTourStep(clamped);
      if (step.tab) {
        setActiveTab(step.tab);
      }
      if (step.selectTopTender && !selectedTenderId && tendersPage?.items?.length > 0) {
        setSelectedTenderId(tendersPage.items[0].tender_id);
      }
    },
    [selectedTenderId, tendersPage]
  );

  const handleStartTour = useCallback(() => {
    setTourOpen(true);
    applyTourStep(0);
  }, [applyTourStep]);

  const handleDismissWelcome = useCallback(() => {
    setWelcomeDismissed(true);
    try {
      window.localStorage.setItem(WELCOME_DISMISSED_KEY, "true");
    } catch {
      // ignore storage errors
    }
  }, []);

  return (
    <div className="app-shell">
      <header className="app-header">
        <div>
          <h1>TenderGuard Audit Dashboard</h1>
          <p>Read-only procurement collusion review (Rule Screens · Isolation Forest · Co-Bidding Network)</p>
        </div>
        <div className="header-actions">
          <div className="tabs">
            <button
              type="button"
              className={`tab-btn ${activeTab === "tenders" ? "active" : ""}`}
              onClick={() => setActiveTab("tenders")}
            >
              Tenders &amp; Evidence
            </button>
            <button
              type="button"
              className={`tab-btn ${activeTab === "vendors" ? "active" : ""}`}
              onClick={() => setActiveTab("vendors")}
            >
              Vendors
            </button>
            <button
              type="button"
              className={`tab-btn ${activeTab === "network" ? "active" : ""}`}
              onClick={() => setActiveTab("network")}
            >
              Vendor Network
            </button>
            <button
              type="button"
              className={`tab-btn ${activeTab === "analytics" ? "active" : ""}`}
              onClick={() => setActiveTab("analytics")}
            >
              Analytics
            </button>
          </div>
          <button
            type="button"
            className="btn"
            onClick={() => setSandboxOpen(true)}
          >
            Red-Team Sandbox
          </button>
          <button
            type="button"
            className="btn"
            onClick={handleStartTour}
          >
            Start Walkthrough
          </button>
          <button
            type="button"
            className="btn btn-primary"
            onClick={() => setUploadOpen(true)}
          >
            Upload Dataset
          </button>
        </div>
      </header>

      {!welcomeDismissed && !tourOpen && (
        <div className="welcome-banner" role="region" aria-label="Welcome Guide">
          <span>
            <strong>New to TenderGuard?</strong> Take a 60-second interactive walkthrough
            covering the Plain-English case stories, AI Re-Rank, What-If Simulator, Fiscal
            Overcharge, and Temporal Ring Replay.
          </span>
          <div className="welcome-banner-actions">
            <button
              type="button"
              className="btn btn-primary"
              onClick={handleStartTour}
            >
              Take 60-Second Tour
            </button>
            <button
              type="button"
              className="btn"
              onClick={handleDismissWelcome}
            >
              Dismiss
            </button>
          </div>
        </div>
      )}

      <GuidedTour
        open={tourOpen}
        stepIndex={tourStep}
        onPrev={() => applyTourStep(tourStep - 1)}
        onNext={() => applyTourStep(tourStep + 1)}
        onClose={() => setTourOpen(false)}
      />

      <UploadModal
        open={uploadOpen}
        onClose={() => setUploadOpen(false)}
        onUploadSuccess={handleUploadSuccess}
      />

      <RedTeamSandboxModal
        open={sandboxOpen}
        onClose={() => setSandboxOpen(false)}
      />

      {error && <div className="error-banner">{error}</div>}

      <StatsBar stats={stats} />

      {activeTab === "tenders" ? (
        <div className="main-split">
          <TenderList
            tendersPage={tendersPage}
            loading={tendersLoading}
            departments={stats?.departments || []}
            filters={filters}
            onFilterChange={handleFilterChange}
            onResetFilters={handleResetFilters}
            selectedTenderId={selectedTenderId}
            onSelectTender={setSelectedTenderId}
            page={page}
            onPageChange={setPage}
          />
          <TenderEvidencePanel
            detail={tenderDetail}
            loading={detailLoading}
            onSelectVendor={handleSelectVendor}
            onReviewSaved={handleReviewSaved}
          />
        </div>
      ) : activeTab === "vendors" ? (
        <VendorDirectory
          vendorsPage={vendorsPageData}
          loading={vendorsLoading}
          filters={vendorFilters}
          onFilterChange={handleVendorFilterChange}
          page={vendorPage}
          onPageChange={setVendorPage}
          selectedVendorId={selectedVendorId}
          selectedVendor={selectedVendor}
          vendorLoading={vendorLoading}
          onSelectVendor={(vid) => handleSelectVendor(vid, { switchTab: null })}
          onJumpToTender={handleJumpToTender}
        />
      ) : activeTab === "analytics" ? (
        <AnalyticsView analytics={analytics} loading={analyticsLoading} />
      ) : (
        <NetworkGraphView
          graphData={graphData}
          loading={graphLoading}
          suspiciousOnly={suspiciousOnly}
          onToggleSuspiciousOnly={setSuspiciousOnly}
          minWeight={minWeight}
          onChangeMinWeight={setMinWeight}
          upToPeriod={upToPeriod}
          onChangeUpToPeriod={setUpToPeriod}
          ringsTimeline={ringsTimeline}
          ringsTimelineLoading={ringsTimelineLoading}
          selectedVendor={selectedVendor}
          vendorLoading={vendorLoading}
          onSelectVendor={(vid) => handleSelectVendor(vid, { switchTab: "network" })}
          onClearVendor={() => {
            setSelectedVendorId(null);
            setSelectedVendor(null);
          }}
          onJumpToTender={handleJumpToTender}
        />
      )}
    </div>
  );
}
