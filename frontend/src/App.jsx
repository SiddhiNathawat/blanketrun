import React, { useEffect, useState } from "react";

const API_BASE = import.meta.env.VITE_API_URL || "http://localhost:8000";

const ITEM_LABELS = {
  warm_blankets: "Warm Blankets",
  winter_jackets: "Winter Jackets",
};

const URGENCY_STYLES = {
  high: "bg-red-500/20 text-red-300 border border-red-500/40",
  medium: "bg-amber-500/20 text-amber-300 border border-amber-500/40",
  low: "bg-emerald-500/20 text-emerald-300 border border-emerald-500/40",
};

const STATUS_STYLES = {
  CLAIMED: "bg-sky-500/20 text-sky-300 border border-sky-500/40",
  PICKED_UP: "bg-indigo-500/20 text-indigo-300 border border-indigo-500/40",
  DELIVERED: "bg-emerald-500/20 text-emerald-300 border border-emerald-500/40",
  NEEDS_ADJUSTMENT: "bg-amber-500/25 text-amber-200 border border-amber-400",
  CANCELLED: "bg-slate-700 text-slate-300 border border-slate-600",
};

export default function App() {
  const [data, setData] = useState({ collection_points: [], shelters: [], claims: [], mode: "" });
  const [toast, setToast] = useState(null);
  const [loading, setLoading] = useState(false);

  // Quick claim form state
  const [volunteerName, setVolunteerName] = useState("Aarav");
  const [cpId, setCpId] = useState("CP-1");
  const [shelterId, setShelterId] = useState("SH-1");
  const [itemType, setItemType] = useState("warm_blankets");
  const [quantity, setQuantity] = useState(5);

  // Shelter inline need edit state
  const [needEdits, setNeedEdits] = useState({});

  const notify = (text, tone = "info") => {
    setToast({ text, tone });
    setTimeout(() => setToast(null), 6000);
  };

  const fetchDashboard = async () => {
    try {
      const res = await fetch(`${API_BASE}/dashboard`);
      const json = await res.json();
      setData(json);
    } catch {
      notify("Cannot reach backend API. Make sure local_server.py or AWS API Gateway is running.", "error");
    }
  };

  useEffect(() => {
    fetchDashboard();
  }, []);

  const handleClaim = async (e) => {
    e.preventDefault();
    setLoading(true);
    try {
      const res = await fetch(`${API_BASE}/claims`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          volunteer_name: volunteerName,
          collection_point_id: cpId,
          shelter_id: shelterId,
          item_type: itemType,
          quantity: Number(quantity),
        }),
      });
      const json = await res.json();
      if (!res.ok) {
        notify(json.error || "Claim failed", "error");
      } else {
        notify(json.message || "Bundle claimed!", "success");
      }
      await fetchDashboard();
    } finally {
      setLoading(false);
    }
  };

  const handleClaimAction = async (claimId, action) => {
    setLoading(true);
    try {
      const res = await fetch(`${API_BASE}/claims/${claimId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ action }),
      });
      const json = await res.json();
      if (!res.ok) notify(json.error || "Action failed", "error");
      else notify(json.message || "Updated!", "success");
      await fetchDashboard();
    } finally {
      setLoading(false);
    }
  };

  const handleUpdateNeed = async (shId, itType, qtyVal) => {
    setLoading(true);
    try {
      const res = await fetch(`${API_BASE}/shelters/${shId}/needs`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ item_type: itType, requested_qty: Number(qtyVal) }),
      });
      const json = await res.json();
      if (!res.ok) notify(json.error || "Failed to update need", "error");
      else {
        const extra =
          json.flagged_claims > 0
            ? ` ⚠️ Flagged ${json.flagged_claims} claim(s) for NEEDS_ADJUSTMENT (${json.excess_total} excess units).`
            : "";
        notify((json.message || "Need updated.") + extra, json.flagged_claims > 0 ? "warn" : "success");
      }
      await fetchDashboard();
    } finally {
      setLoading(false);
    }
  };

  // DEMO HELPERS
  const simulateDoubleClaimRace = async () => {
    setLoading(true);
    try {
      const payload = {
        collection_point_id: "CP-1",
        shelter_id: "SH-1",
        item_type: "warm_blankets",
        quantity: 15,
      };
      const [r1, r2] = await Promise.all([
        fetch(`${API_BASE}/claims`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ ...payload, volunteer_name: "Volunteer A" }),
        }),
        fetch(`${API_BASE}/claims`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ ...payload, volunteer_name: "Volunteer B" }),
        }),
      ]);
      const j1 = await r1.json();
      const j2 = await r2.json();
      notify(
        `Race result -> Req 1: HTTP ${r1.status} (${j1.message || j1.error}) | Req 2: HTTP ${r2.status} (${j2.message || j2.error})`,
        r1.status === 409 || r2.status === 409 ? "warn" : "info"
      );
      await fetchDashboard();
    } finally {
      setLoading(false);
    }
  };

  const simulateMidRouteDrop = () => handleUpdateNeed("SH-1", "warm_blankets", 12);

  const resetDemo = async () => {
    setLoading(true);
    try {
      await fetch(`${API_BASE}/reset-demo`, { method: "POST" });
      notify("Demo data reset to clean winter seed.", "success");
      await fetchDashboard();
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 p-4 md:p-8">
      <div className="max-w-7xl mx-auto space-y-6">
        {/* Header */}
        <header className="flex flex-col md:flex-row md:items-center md:justify-between gap-4 border-b border-slate-800 pb-4">
          <div>
            <h1 className="text-3xl font-bold tracking-tight text-sky-300">Blanket Run</h1>
            <p className="text-slate-400 text-sm">
              Concurrency-safe winter donation logistics • Collection Points → Volunteers → Shelters
            </p>
          </div>
          <span className="inline-flex items-center px-3 py-1 rounded-full text-xs font-medium bg-slate-800 border border-slate-700 text-sky-200 w-fit">
            Backend: {data.mode || "CONNECTING..."}
          </span>
        </header>

        {/* Demo Helpers Toolbar */}
        <section className="bg-slate-900 border border-slate-800 rounded-xl p-4 flex flex-wrap items-center gap-3">
          <span className="text-xs font-semibold uppercase tracking-wider text-slate-400 mr-2">
            Demo Helpers
          </span>
          <button
            onClick={simulateDoubleClaimRace}
            disabled={loading}
            className="px-3 py-1.5 rounded-lg text-sm font-medium bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50"
          >
            Simulate Double-Claim Race (15 blankets)
          </button>
          <button
            onClick={simulateMidRouteDrop}
            disabled={loading}
            className="px-3 py-1.5 rounded-lg text-sm font-medium bg-amber-600 hover:bg-amber-500 disabled:opacity-50"
          >
            Simulate Mid-Route Need Drop (SH-1 → 12)
          </button>
          <button
            onClick={resetDemo}
            disabled={loading}
            className="px-3 py-1.5 rounded-lg text-sm font-medium bg-slate-700 hover:bg-slate-600 disabled:opacity-50 ml-auto"
          >
            Reset Demo Data
          </button>
        </section>

        {/* Toast Alert */}
        {toast && (
          <div
            className={`rounded-lg px-4 py-3 text-sm font-medium border ${
              toast.tone === "error"
                ? "bg-red-950/70 border-red-500/50 text-red-200"
                : toast.tone === "warn"
                ? "bg-amber-950/70 border-amber-500/50 text-amber-200"
                : "bg-emerald-950/70 border-emerald-500/50 text-emerald-200"
            }`}
          >
            {toast.text}
          </div>
        )}

        {/* Top Grid: Collection Points + Quick Claim */}
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <section className="lg:col-span-2 bg-slate-900 border border-slate-800 rounded-xl p-5 space-y-4">
            <h2 className="text-lg font-semibold text-white">Collection Points</h2>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
              {data.collection_points.map((cp) => (
                <div key={cp.collection_point_id} className="bg-slate-950 border border-slate-800 rounded-lg p-4 space-y-3">
                  <div>
                    <h3 className="font-semibold text-sky-200">{cp.name}</h3>
                    <p className="text-xs text-slate-400">{cp.area} • {cp.collection_point_id}</p>
                  </div>
                  {Object.entries(cp.items).map(([key, counts]) => (
                    <div key={key} className="flex items-center justify-between text-sm bg-slate-900 px-3 py-2 rounded">
                      <span>{ITEM_LABELS[key] || key}</span>
                      <span className="font-mono text-xs">
                        <strong className="text-emerald-300">{counts.available_qty} avail</strong>
                        {" / "}
                        <span className="text-amber-300">{counts.reserved_qty} reserved</span>
                      </span>
                    </div>
                  ))}
                </div>
              ))}
            </div>
          </section>

          {/* Quick Claim Form */}
          <section className="bg-slate-900 border border-slate-800 rounded-xl p-5">
            <h2 className="text-lg font-semibold text-white mb-4">Claim a Bundle</h2>
            <form onSubmit={handleClaim} className="space-y-3 text-sm">
              <input
                value={volunteerName}
                onChange={(e) => setVolunteerName(e.target.value)}
                placeholder="Volunteer name"
                className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2"
                required
              />
              <select value={cpId} onChange={(e) => setCpId(e.target.value)} className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2">
                {data.collection_points.map((cp) => (
                  <option key={cp.collection_point_id} value={cp.collection_point_id}>{cp.name}</option>
                ))}
              </select>
              <select value={shelterId} onChange={(e) => setShelterId(e.target.value)} className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2">
                {data.shelters.map((sh) => (
                  <option key={sh.shelter_id} value={sh.shelter_id}>{sh.name}</option>
                ))}
              </select>
              <div className="grid grid-cols-2 gap-2">
                <select value={itemType} onChange={(e) => setItemType(e.target.value)} className="rounded-lg bg-slate-950 border border-slate-700 px-3 py-2">
                  <option value="warm_blankets">Warm Blankets</option>
                  <option value="winter_jackets">Winter Jackets</option>
                </select>
                <input
                  type="number"
                  min="1"
                  value={quantity}
                  onChange={(e) => setQuantity(e.target.value)}
                  className="rounded-lg bg-slate-950 border border-slate-700 px-3 py-2"
                  required
                />
              </div>
              <button
                type="submit"
                disabled={loading}
                className="w-full rounded-lg bg-sky-600 hover:bg-sky-500 font-medium py-2 disabled:opacity-50"
              >
                Claim Bundle Atomically
              </button>
            </form>
          </section>
        </div>

        {/* Shelters Section */}
        <section className="bg-slate-900 border border-slate-800 rounded-xl p-5 space-y-4">
          <h2 className="text-lg font-semibold text-white">Shelters & Live Needs</h2>
          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {data.shelters.map((sh) => (
              <div key={sh.shelter_id} className="bg-slate-950 border border-slate-800 rounded-lg p-4 space-y-3">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <h3 className="font-semibold text-white">{sh.name}</h3>
                    <p className="text-xs text-slate-400">{sh.area} • {sh.shelter_id}</p>
                  </div>
                  <span className={`text-[11px] uppercase px-2 py-0.5 rounded-full font-semibold ${URGENCY_STYLES[sh.urgency]}`}>
                    {sh.urgency}
                  </span>
                </div>
                {Object.entries(sh.needed_items).map(([key, counts]) => {
                  const editKey = `${sh.shelter_id}-${key}`;
                  const editVal = needEdits[editKey] ?? counts.requested_qty;
                  return (
                    <div key={key} className="bg-slate-900 p-2.5 rounded space-y-2 text-xs">
                      <div className="flex justify-between">
                        <span className="font-medium text-slate-200">{ITEM_LABELS[key] || key}</span>
                        <span className="font-mono text-slate-300">
                          {counts.fulfilled_qty} / {counts.requested_qty} fulfilled
                        </span>
                      </div>
                      <div className="flex gap-2">
                        <input
                          type="number"
                          min="0"
                          value={editVal}
                          onChange={(e) => setNeedEdits({ ...needEdits, [editKey]: e.target.value })}
                          className="w-20 rounded bg-slate-950 border border-slate-700 px-2 py-1"
                        />
                        <button
                          onClick={() => handleUpdateNeed(sh.shelter_id, key, editVal)}
                          disabled={loading}
                          className="flex-1 rounded bg-slate-700 hover:bg-slate-600 px-2 py-1 font-medium"
                        >
                          Update Need
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            ))}
          </div>
        </section>

        {/* Volunteer Claims Tracker */}
        <section className="bg-slate-900 border border-slate-800 rounded-xl p-5 space-y-4">
          <h2 className="text-lg font-semibold text-white">Volunteer Claims</h2>
          <div className="space-y-3">
            {data.claims.map((c) => (
              <div
                key={c.claim_id}
                className={`rounded-lg p-4 border flex flex-col md:flex-row md:items-center md:justify-between gap-4 ${
                  c.status === "NEEDS_ADJUSTMENT"
                    ? "bg-amber-950/30 border-amber-500"
                    : "bg-slate-950 border-slate-800"
                }`}
              >
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs text-slate-400">{c.claim_id}</span>
                    <span className="font-semibold text-white">{c.volunteer_name}</span>
                    <span className={`text-xs px-2 py-0.5 rounded-full font-medium ${STATUS_STYLES[c.status]}`}>
                      {c.status}
                    </span>
                  </div>
                  <p className="text-sm text-slate-300">
                    <strong>{c.quantity}</strong> × {ITEM_LABELS[c.item_type] || c.item_type} • {c.collection_point_id} → {c.shelter_id}
                  </p>
                  {c.adjustment_note && (
                    <p className="text-xs text-amber-300 font-medium">{c.adjustment_note}</p>
                  )}
                </div>

                <div className="flex flex-wrap gap-2 text-xs">
                  {c.status === "NEEDS_ADJUSTMENT" && (
                    <button
                      onClick={() => handleClaimAction(c.claim_id, "release_excess")}
                      className="px-3 py-1.5 rounded bg-amber-500 hover:bg-amber-400 text-slate-950 font-semibold"
                    >
                      Release Excess Stock ({c.excess_qty})
                    </button>
                  )}
                  {(c.status === "CLAIMED") && (
                    <button
                      onClick={() => handleClaimAction(c.claim_id, "PICKED_UP")}
                      className="px-3 py-1.5 rounded bg-indigo-600 hover:bg-indigo-500 font-medium"
                    >
                      Mark Picked Up
                    </button>
                  )}
                  {(c.status === "CLAIMED" || c.status === "PICKED_UP") && (
                    <>
                      <button
                        onClick={() => handleClaimAction(c.claim_id, "DELIVERED")}
                        className="px-3 py-1.5 rounded bg-emerald-600 hover:bg-emerald-500 font-medium"
                      >
                        Mark Delivered
                      </button>
                      <button
                        onClick={() => handleClaimAction(c.claim_id, "CANCELLED")}
                        className="px-3 py-1.5 rounded bg-slate-700 hover:bg-slate-600 font-medium"
                      >
                        Cancel
                      </button>
                    </>
                  )}
                </div>
              </div>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
}