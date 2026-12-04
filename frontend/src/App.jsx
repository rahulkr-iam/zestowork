import { useEffect, useState, useCallback } from "react";

export default function App() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [uploading, setUploading] = useState(false);

  // Filters
  const [city, setCity] = useState("");
  const [platform, setPlatform] = useState("");
  const [month, setMonth] = useState("");
  const [rating, setRating] = useState("");

  // Drill-down selection
  const [selectedTheme, setSelectedTheme] = useState(null);
  const [selectedSubTheme, setSelectedSubTheme] = useState(null);
  const [selectedSentiment, setSelectedSentiment] = useState("");
  const [reviews, setReviews] = useState([]);
  const [loadingReviews, setLoadingReviews] = useState(false);

  // Ask box
  const [question, setQuestion] = useState("");
  const [askResult, setAskResult] = useState(null);
  const [asking, setAsking] = useState(false);

  const buildFilterParams = useCallback(() => {
    const p = new URLSearchParams();
    if (city) p.set("city", city);
    if (platform) p.set("platform", platform);
    if (month) p.set("month", month);
    if (rating) p.set("rating", rating);
    return p;
  }, [city, platform, month, rating]);

  const fetchInsights = useCallback(async () => {
    try {
      const params = buildFilterParams();
      const res = await fetch(`/api/insights?${params.toString()}`);
      if (!res.ok) throw new Error(`Server error (${res.status})`);
      const json = await res.json();
      setData(json);
      setError("");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [buildFilterParams]);

  useEffect(() => {
    fetchInsights();
  }, [fetchInsights]);

  // Poll while background theme classification is running
  useEffect(() => {
    if (data?.batch?.status === "processing") {
      const id = setInterval(fetchInsights, 2500);
      return () => clearInterval(id);
    }
  }, [data?.batch?.status, fetchInsights]);

  // Fetch drill-down reviews when a theme/sub-theme or filter changes
  useEffect(() => {
    if (!selectedTheme) {
      setReviews([]);
      return;
    }
    const fetchDrilldown = async () => {
      setLoadingReviews(true);
      try {
        const params = buildFilterParams();
        params.set("theme", selectedTheme);
        if (selectedSubTheme) params.set("sub_theme", selectedSubTheme);
        if (selectedSentiment) params.set("sentiment", selectedSentiment);
        const res = await fetch(`/api/reviews?${params.toString()}`);
        const json = await res.json();
        setReviews(json.reviews || []);
      } finally {
        setLoadingReviews(false);
      }
    };
    fetchDrilldown();
  }, [selectedTheme, selectedSubTheme, selectedSentiment, buildFilterParams]);

  const handleUpload = async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setUploading(true);
    setError("");
    try {
      const fd = new FormData();
      fd.append("file", file);
      const res = await fetch("/api/import", { method: "POST", body: fd });
      if (!res.ok) throw new Error("Failed to import CSV");
      setSelectedTheme(null);
      setSelectedSubTheme(null);
      await fetchInsights();
    } catch (err) {
      setError(err.message);
    } finally {
      setUploading(false);
    }
  };

  const handleAsk = async (e) => {
    e.preventDefault();
    if (!question.trim()) return;
    setAsking(true);
    try {
      const res = await fetch("/api/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question }),
      });
      const json = await res.json();
      setAskResult(json);
    } finally {
      setAsking(false);
    }
  };

  const themes = data?.themes || [];
  const monthlyTrend = data?.monthly_trend || [];
  const uniqueMonths = [...new Set(monthlyTrend.map((m) => m.month))].sort();

  return (
    <div style={styles.page}>
      <header style={styles.header}>
        <div>
          <h1 style={{ margin: 0, fontSize: 24 }}>Zesto Review Insights</h1>
          <p style={{ margin: "4px 0 0", color: "#555", fontSize: 14 }}>
            Customer voice themes, sentiment splits, and monthly velocity
          </p>
        </div>
        <div style={{ display: "flex", gap: 10, alignItems: "center" }}>
          {data?.batch?.status === "completed" && (
            <a href="/api/export/labels.csv" style={styles.btnSecondary}>
              Export labels.csv
            </a>
          )}
          <label style={styles.btnPrimary}>
            {uploading ? "Uploading..." : "Import Reviews CSV"}
            <input type="file" accept=".csv" onChange={handleUpload} style={{ display: "none" }} />
          </label>
        </div>
      </header>

      {data && !data.llm_configured && (
        <div style={styles.bannerWarn}>
          <strong>No LLM API key configured:</strong> Running in keyword fallback mode. Set{" "}
          <code>GEMINI_API_KEY</code> in <code>.env</code> for full AI theme discovery.
        </div>
      )}

      {data?.batch?.status === "processing" && (
        <div style={styles.bannerInfo}>
          Analyzing reviews in background: {data.batch.processed} / {data.batch.total} processed...
        </div>
      )}

      {error && <div style={styles.bannerError}>Error: {error}</div>}

      {/* Filter Bar */}
      <section style={styles.filterBar}>
        <select value={city} onChange={(e) => setCity(e.target.value)} style={styles.select}>
          <option value="">All Cities</option>
          {(data?.filters?.cities || []).map((c) => (
            <option key={c} value={c}>{c}</option>
          ))}
        </select>
        <select value={platform} onChange={(e) => setPlatform(e.target.value)} style={styles.select}>
          <option value="">All Platforms</option>
          {(data?.filters?.platforms || []).map((p) => (
            <option key={p} value={p}>{p}</option>
          ))}
        </select>
        <select value={month} onChange={(e) => setMonth(e.target.value)} style={styles.select}>
          <option value="">All Months</option>
          {(data?.filters?.months || []).map((m) => (
            <option key={m} value={m}>{m}</option>
          ))}
        </select>
        <select value={rating} onChange={(e) => setRating(e.target.value)} style={styles.select}>
          <option value="">All Ratings</option>
          {[5, 4, 3, 2, 1].map((r) => (
            <option key={r} value={r}>{r} ★</option>
          ))}
        </select>
        {(city || platform || month || rating) && (
          <button
            onClick={() => { setCity(""); setPlatform(""); setMonth(""); setRating(""); }}
            style={styles.btnLink}
          >
            Reset filters
          </button>
        )}
        <span style={{ marginLeft: "auto", fontSize: 13, color: "#555" }}>
          Showing <strong>{data?.total_reviews ?? 0}</strong> reviews
        </span>
      </section>

      {/* Ask Questions Box */}
      <form onSubmit={handleAsk} style={styles.askBox}>
        <input
          type="text"
          placeholder="Ask a question about these reviews (e.g., 'What is the biggest complaint in Delhi?')"
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          style={styles.askInput}
        />
        <button type="submit" disabled={asking} style={styles.btnPrimary}>
          {asking ? "Checking DB..." : "Ask"}
        </button>
      </form>
      {askResult && (
        <div style={styles.askResult}>
          <p style={{ margin: "0 0 6px" }}>{askResult.answer}</p>
          {askResult.evidence_review_ids?.length > 0 && (
            <small style={{ color: "#555" }}>
              Evidence IDs: {askResult.evidence_review_ids.join(", ")}
            </small>
          )}
        </div>
      )}

      {loading ? (
        <p>Loading insights...</p>
      ) : themes.length === 0 ? (
        <div style={styles.emptyState}>
          <h3>No themes to display yet</h3>
          <p>Upload a <code>reviews.csv</code> file above to extract customer themes and sentiments.</p>
        </div>
      ) : (
        <div style={styles.mainGrid}>
          {/* Left: Themes & Sub-themes */}
          <div>
            <h2 style={styles.sectionTitle}>Themes & Sub-Themes (Click to inspect reviews)</h2>
            <div style={{ display: "flex", flexDirection: "column", gap: 12 }}>
              {themes.map((t) => {
                const posPct = t.total ? Math.round((t.positive / t.total) * 100) : 0;
                const negPct = t.total ? Math.round((t.negative / t.total) * 100) : 0;
                const isSelected = selectedTheme === t.theme && !selectedSubTheme;
                return (
                  <div
                    key={t.theme}
                    style={{
                      ...styles.card,
                      borderColor: isSelected ? "#2563eb" : "#e5e7eb",
                    }}
                  >
                    <div
                      onClick={() => {
                        setSelectedTheme(t.theme);
                        setSelectedSubTheme(null);
                        setSelectedSentiment("");
                      }}
                      style={{ cursor: "pointer" }}
                    >
                      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                        <strong style={{ fontSize: 16 }}>{t.theme}</strong>
                        <span style={styles.badge}>{t.total} reviews</span>
                      </div>
                      <div style={styles.barTrack}>
                        <div style={{ width: `${posPct}%`, background: "#16a34a", height: "100%" }} />
                        <div style={{ width: `${negPct}%`, background: "#dc2626", height: "100%" }} />
                      </div>
                      <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12, color: "#555", marginTop: 4 }}>
                        <span style={{ color: "#16a34a" }}>{t.positive} positive ({posPct}%)</span>
                        <span style={{ color: "#dc2626" }}>{t.negative} negative ({negPct}%)</span>
                      </div>
                    </div>

                    {/* Sub-theme pills */}
                    <div style={styles.subThemeWrap}>
                      {t.sub_themes.map((st) => {
                        const activeSub = selectedTheme === t.theme && selectedSubTheme === st.sub_theme;
                        return (
                          <button
                            key={st.sub_theme}
                            onClick={() => {
                              setSelectedTheme(t.theme);
                              setSelectedSubTheme(st.sub_theme);
                              setSelectedSentiment("");
                            }}
                            style={{
                              ...styles.subPill,
                              background: activeSub ? "#2563eb" : "#f3f4f6",
                              color: activeSub ? "#fff" : "#111827",
                            }}
                          >
                            {st.sub_theme} ({st.total}) ·{" "}
                            <span style={{ color: activeSub ? "#bbf7d0" : "#16a34a" }}>+{st.positive}</span>/
                            <span style={{ color: activeSub ? "#fecaca" : "#dc2626" }}>-{st.negative}</span>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                );
              })}
            </div>

            {/* Chosen PM Feature: Monthly Trend Table */}
            {uniqueMonths.length > 0 && (
              <div style={{ ...styles.card, marginTop: 20 }}>
                <h3 style={{ margin: "0 0 10px", fontSize: 15 }}>Monthly Issue Velocity (Negative vs Positive)</h3>
                <div style={{ overflowX: "auto" }}>
                  <table style={styles.table}>
                    <thead>
                      <tr>
                        <th style={styles.th}>Theme</th>
                        {uniqueMonths.map((m) => (
                          <th key={m} style={styles.th}>{m}</th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {themes.slice(0, 6).map((t) => (
                        <tr key={t.theme}>
                          <td style={styles.td}><strong>{t.theme}</strong></td>
                          {uniqueMonths.map((m) => {
                            const cell = monthlyTrend.find((x) => x.theme === t.theme && x.month === m);
                            return (
                              <td key={m} style={styles.td}>
                                {cell ? (
                                  <span>
                                    {cell.total} <small style={{ color: "#dc2626" }}>(-{cell.negative})</small>
                                  </span>
                                ) : (
                                  "—"
                                )}
                              </td>
                            );
                          })}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}
          </div>

          {/* Right: Evidence Review Drawer */}
          <div style={styles.drawer}>
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 12 }}>
              <h2 style={{ ...styles.sectionTitle, margin: 0 }}>
                {selectedTheme
                  ? `${selectedTheme}${selectedSubTheme ? ` → ${selectedSubTheme}` : ""}`
                  : "Review Evidence"}
              </h2>
              {selectedTheme && (
                <select
                  value={selectedSentiment}
                  onChange={(e) => setSelectedSentiment(e.target.value)}
                  style={styles.select}
                >
                  <option value="">All Sentiments</option>
                  <option value="negative">Negative only</option>
                  <option value="positive">Positive only</option>
                  <option value="neutral">Neutral only</option>
                </select>
              )}
            </div>

            {!selectedTheme ? (
              <p style={{ color: "#666", fontSize: 14 }}>
                Click any theme or sub-theme on the left to inspect the exact customer reviews behind the numbers.
              </p>
            ) : loadingReviews ? (
              <p>Loading reviews...</p>
            ) : reviews.length === 0 ? (
              <p style={{ color: "#666" }}>No reviews match this filter combination.</p>
            ) : (
              <div style={{ display: "flex", flexDirection: "column", gap: 10, maxHeight: "75vh", overflowY: "auto" }}>
                {reviews.map((r) => (
                  <div key={r.review_id} style={styles.reviewCard}>
                    <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12, color: "#555" }}>
                      <span><strong>{r.review_id}</strong> · {r.city} · {r.platform}</span>
                      <span>{r.date} · {"★".repeat(r.rating)}</span>
                    </div>
                    <p style={{ margin: "8px 0", fontSize: 14, lineHeight: 1.4 }}>{r.review_text}</p>
                    <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                      {r.labels.map((l, idx) => (
                        <span
                          key={idx}
                          style={{
                            fontSize: 11,
                            padding: "2px 8px",
                            borderRadius: 12,
                            background: l.sentiment === "positive" ? "#dcfce7" : l.sentiment === "negative" ? "#fee2e2" : "#f3f4f6",
                            color: l.sentiment === "positive" ? "#166534" : l.sentiment === "negative" ? "#991b1b" : "#374151",
                          }}
                        >
                          {l.theme}: {l.sub_theme} ({l.sentiment})
                        </span>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

const styles = {
  page: { fontFamily: "system-ui, -apple-system, sans-serif", maxWidth: 1280, margin: "0 auto", padding: 20, color: "#111827" },
  header: { display: "flex", justifyContent: "space-between", alignItems: "center", borderBottom: "1px solid #e5e7eb", paddingBottom: 16, marginBottom: 16 },
  btnPrimary: { background: "#2563eb", color: "#fff", padding: "8px 14px", borderRadius: 6, fontSize: 14, fontWeight: 500, cursor: "pointer", border: "none" },
  btnSecondary: { background: "#f3f4f6", color: "#111827", padding: "8px 14px", borderRadius: 6, fontSize: 14, textDecoration: "none", border: "1px solid #d1d5db" },
  btnLink: { background: "none", border: "none", color: "#2563eb", cursor: "pointer", fontSize: 13 },
  bannerWarn: { background: "#fef3c7", border: "1px solid #f59e0b", padding: "10px 14px", borderRadius: 6, marginBottom: 14, fontSize: 14 },
  bannerInfo: { background: "#dbeafe", border: "1px solid #3b82f6", padding: "10px 14px", borderRadius: 6, marginBottom: 14, fontSize: 14 },
  bannerError: { background: "#fee2e2", border: "1px solid #ef4444", padding: "10px 14px", borderRadius: 6, marginBottom: 14, fontSize: 14 },
  filterBar: { display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center", background: "#f9fafb", padding: 12, borderRadius: 8, marginBottom: 14 },
  select: { padding: "6px 10px", borderRadius: 6, border: "1px solid #d1d5db", fontSize: 14, background: "#fff" },
  askBox: { display: "flex", gap: 8, marginBottom: 14 },
  askInput: { flex: 1, padding: "8px 12px", borderRadius: 6, border: "1px solid #d1d5db", fontSize: 14 },
  askResult: { background: "#f0fdf4", border: "1px solid #86efac", padding: 12, borderRadius: 6, marginBottom: 16, fontSize: 14 },
  mainGrid: { display: "grid", gridTemplateColumns: "1.2fr 1fr", gap: 20, alignItems: "start" },
  sectionTitle: { fontSize: 16, marginBottom: 12 },
  card: { border: "1px solid #e5e7eb", borderRadius: 8, padding: 14, background: "#fff" },
  badge: { background: "#f3f4f6", padding: "2px 8px", borderRadius: 12, fontSize: 12, fontWeight: 600 },
  barTrack: { display: "flex", height: 8, background: "#e5e7eb", borderRadius: 4, overflow: "hidden", marginTop: 8 },
  subThemeWrap: { display: "flex", flexWrap: "wrap", gap: 6, marginTop: 10 },
  subPill: { border: "none", borderRadius: 6, padding: "4px 8px", fontSize: 12, cursor: "pointer" },
  drawer: { border: "1px solid #e5e7eb", borderRadius: 8, padding: 16, background: "#f9fafb", position: "sticky", top: 16 },
  reviewCard: { background: "#fff", border: "1px solid #e5e7eb", borderRadius: 6, padding: 12 },
  emptyState: { textAlign: "center", padding: 48, border: "1px dashed #d1d5db", borderRadius: 8 },
  table: { width: "100%", borderCollapse: "collapse", fontSize: 13 },
  th: { textAlign: "left", borderBottom: "1px solid #e5e7eb", padding: "6px 8px", color: "#555" },
  td: { borderBottom: "1px solid #f3f4f6", padding: "6px 8px" },
};