(() => {
  const RING_CIRCUMFERENCE = 2 * Math.PI * 50; // r = 50 -> ~314.16

  const state = {
    report: null,
    history: [],
    thresholds: null,
    selectedKeyword: "ALL",
    searchQuery: "",
  };

  function statusColor(status) {
    if (status === "CRITICAL") return "#ef4444";
    if (status === "WARNING") return "#f59e0b";
    if (status === "OK") return "#22c55e";
    return "#64748b";
  }

  function applyStatusClass(el, status) {
    el.classList.remove("status-OK", "status-WARNING", "status-CRITICAL", "status-UNKNOWN");
    el.classList.add(`status-${status || "UNKNOWN"}`);
  }

  function setGauge(ringId, valueId, percent, fallbackColor, status) {
    const ring = document.getElementById(ringId);
    const val = document.getElementById(valueId);
    ring.style.strokeDasharray = `${RING_CIRCUMFERENCE}`;
    if (typeof percent === "number" && Number.isFinite(percent)) {
      const clamped = Math.max(0, Math.min(100, percent));
      const offset = RING_CIRCUMFERENCE * (1 - clamped / 100);
      ring.style.strokeDashoffset = `${offset}`;
      ring.style.stroke = status === "OK" ? fallbackColor : statusColor(status);
      val.textContent = `${clamped.toFixed(1)}%`;
    } else {
      ring.style.strokeDashoffset = `${RING_CIRCUMFERENCE}`;
      ring.style.stroke = "#64748b";
      val.textContent = "N/A";
    }
  }

  function formatUtcShort(iso) {
    if (!iso) return "—";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return iso;
    return d.toISOString().replace("T", " ").slice(0, 16);
  }

  function formatTimeOnly(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return "";
    return d.toISOString().slice(11, 16);
  }

  function escapeHtml(text) {
    return String(text)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function renderHeader(report) {
    const overall = report.overall_status || "UNKNOWN";
    const pill = document.getElementById("overallPill");
    applyStatusClass(pill, overall);
    document.getElementById("overallText").textContent = overall;

    const sys = report.system || {};
    document.getElementById("hostName").textContent = sys.hostname || "unknown-host";
    document.getElementById("hostDetails").textContent = `${sys.os || "OS"} · ${sys.architecture || "arch"}`;
    document.getElementById("statUptime").textContent = sys.uptime_human || "—";
    document.getElementById("statLoad").textContent = Array.isArray(sys.load_average_1m_5m_15m)
      ? sys.load_average_1m_5m_15m.join(" / ")
      : "N/A";
    document.getElementById("statRuntime").textContent = `${sys.cpu_cores ?? "—"} cores · Py ${sys.python_version || "—"}`;
    document.getElementById("statTimestamp").textContent = formatUtcShort(report.timestamp_utc);
  }

  function renderMetrics(report, thresholds) {
    const sys = report.system || {};
    const cpu = report.cpu || {};
    const mem = report.memory || {};
    const disks = Array.isArray(report.disks) ? report.disks : [];

    // CPU
    const cpuBadge = document.getElementById("cpuBadge");
    applyStatusClass(cpuBadge, cpu.status);
    cpuBadge.textContent = cpu.status || "UNKNOWN";
    document.getElementById("cpuSource").textContent = cpu.source || "unavailable";
    document.getElementById("cpuCores").textContent = sys.cpu_cores ?? "—";
    document.getElementById("cpuLoad1m").textContent = Array.isArray(sys.load_average_1m_5m_15m)
      ? sys.load_average_1m_5m_15m[0]
      : "N/A";
    setGauge("cpuRing", "cpuVal", cpu.used_percent, "#22c55e", cpu.status);
    if (thresholds?.cpu) {
      document.getElementById("cpuThresh").innerHTML =
        `<span>Warn: ${thresholds.cpu.warning_percent}%</span><span>Crit: ${thresholds.cpu.critical_percent}%</span>`;
    }

    // Memory
    const memBadge = document.getElementById("memBadge");
    applyStatusClass(memBadge, mem.status);
    memBadge.textContent = mem.status || "UNKNOWN";
    document.getElementById("memSource").textContent = mem.source || "unavailable";
    document.getElementById("memUsed").textContent = mem.used_gb != null ? `${mem.used_gb.toFixed(2)} GiB` : "N/A";
    document.getElementById("memTotal").textContent = mem.total_gb != null ? `${mem.total_gb.toFixed(2)} GiB` : "N/A";
    document.getElementById("memAvail").textContent = mem.available_gb != null ? `${mem.available_gb.toFixed(2)} GiB` : "N/A";
    setGauge("memRing", "memVal", mem.used_percent, "#a78bfa", mem.status);
    if (thresholds?.memory) {
      document.getElementById("memThresh").innerHTML =
        `<span>Warn: ${thresholds.memory.warning_percent}%</span><span>Crit: ${thresholds.memory.critical_percent}%</span>`;
    }

    // Disk
    const primaryDisk = disks[0] || {};
    const diskBadge = document.getElementById("diskBadge");
    applyStatusClass(diskBadge, primaryDisk.status);
    diskBadge.textContent = primaryDisk.status || "UNKNOWN";
    document.getElementById("diskSummary").textContent = `${disks.length} mount${disks.length === 1 ? "" : "s"} checked`;
    document.getElementById("diskMount").textContent = primaryDisk.path || "—";
    document.getElementById("diskUsed").textContent = primaryDisk.used_gb != null ? `${primaryDisk.used_gb.toFixed(2)} GiB` : "N/A";
    document.getElementById("diskFree").textContent = primaryDisk.free_gb != null ? `${primaryDisk.free_gb.toFixed(2)} GiB` : "N/A";
    setGauge("diskRing", "diskVal", primaryDisk.used_percent, "#38bdf8", primaryDisk.status);

    const diskList = document.getElementById("diskList");
    if (disks.length > 1) {
      diskList.innerHTML = disks.map((d) => {
        const pct = typeof d.used_percent === "number" ? d.used_percent : 0;
        const barColor = d.status === "OK" ? "#38bdf8" : statusColor(d.status);
        return `
          <div>
            <div class="disk-row-top">
              <span>${escapeHtml(d.path)}</span>
              <span>${d.used_percent != null ? `${d.used_percent.toFixed(1)}%` : "N/A"}</span>
            </div>
            <div class="progress-track">
              <div class="progress-bar" style="width:${pct}%;background:${barColor};"></div>
            </div>
          </div>
        `;
      }).join("");
    } else {
      diskList.innerHTML = "";
    }

    if (thresholds?.disk) {
      document.getElementById("diskThresh").innerHTML =
        `<span>Warn: ${thresholds.disk.warning_percent}%</span><span>Crit: ${thresholds.disk.critical_percent}%</span>`;
    }
  }

  function renderLogControls(logs) {
    const counts = logs.counts_by_keyword || {};
    const keywords = Object.keys(counts).sort();
    const chipContainer = document.getElementById("logChips");

    const allChips = [
      `<button type="button" class="chip ${state.selectedKeyword === "ALL" ? "active" : ""}" data-kw="ALL">ALL (${logs.matched_count || 0})</button>`,
      ...keywords.map((kw) => {
        const active = state.selectedKeyword === kw ? "active" : "";
        return `<button type="button" class="chip ${active}" data-kw="${escapeHtml(kw)}">${escapeHtml(kw)} (${counts[kw]})</button>`;
      }),
    ];
    chipContainer.innerHTML = allChips.join("");

    chipContainer.querySelectorAll(".chip").forEach((btn) => {
      btn.addEventListener("click", () => {
        state.selectedKeyword = btn.dataset.kw || "ALL";
        renderLogControls(logs);
        renderLogFeed(logs);
      });
    });

    // Keyword count bar chart
    const barContainer = document.getElementById("keywordBars");
    const maxCount = Math.max(1, ...Object.values(counts));
    if (keywords.length === 0) {
      barContainer.innerHTML = `<div class="empty-state">No warning or error keywords matched.</div>`;
    } else {
      barContainer.innerHTML = keywords
        .sort((a, b) => counts[b] - counts[a])
        .map((kw) => {
          const pct = (counts[kw] / maxCount) * 100;
          const isCrit = /critical|out of memory|segfault|error/i.test(kw);
          const color = isCrit ? "#ef4444" : "#f59e0b";
          return `
            <div class="kw-row">
              <span class="kw-label" title="${escapeHtml(kw)}">${escapeHtml(kw)}</span>
              <div class="progress-track">
                <div class="progress-bar" style="width:${pct}%;background:${color};"></div>
              </div>
              <span class="kw-count">${counts[kw]}</span>
            </div>
          `;
        })
        .join("");
    }
  }

  function renderLogFeed(logs) {
    const feed = document.getElementById("logFeed");
    const entries = Array.isArray(logs.recent_matches) ? logs.recent_matches : [];
    const q = state.searchQuery.trim().toLowerCase();

    const filtered = entries.filter((entry) => {
      const kwOk =
        state.selectedKeyword === "ALL" ||
        (Array.isArray(entry.keywords) && entry.keywords.includes(state.selectedKeyword));
      const textOk = !q || (entry.line || "").toLowerCase().includes(q);
      return kwOk && textOk;
    });

    if (filtered.length === 0) {
      feed.innerHTML = `<div class="empty-state">No log entries match your current filter.</div>`;
      return;
    }

    feed.innerHTML = filtered
      .slice()
      .reverse()
      .map((entry) => {
        const kws = Array.isArray(entry.keywords) ? entry.keywords : [];
        const isCrit = kws.some((k) => /critical|out of memory|segfault|error/i.test(k));
        const tags = kws.map((k) => `<span class="log-tag">${escapeHtml(k)}</span>`).join("");
        return `
          <div class="log-entry ${isCrit ? "sev-crit" : ""}">
            <div class="log-entry-tags">${tags}</div>
            <div>${escapeHtml(entry.line || "")}</div>
          </div>
        `;
      })
      .join("");
  }

  function renderLogs(report) {
    const logs = report.logs || {};
    const logBadge = document.getElementById("logBadge");
    applyStatusClass(logBadge, logs.status);
    logBadge.textContent = logs.status || "UNKNOWN";
    const src = Array.isArray(logs.sources_checked) && logs.sources_checked.length
      ? logs.sources_checked.join(", ")
      : "no readable source";
    document.getElementById("logSubtitle").textContent =
      `${logs.matched_count || 0} matches in ${logs.total_lines_scanned || 0} lines · ${src}`;
    renderLogControls(logs);
    renderLogFeed(logs);
  }

  function renderTrendChart(history) {
    const svg = document.getElementById("trendChart");
    document.getElementById("historyCount").textContent =
      `${history.length} snapshot${history.length === 1 ? "" : "s"}`;

    const W = 420;
    const H = 190;
    const padL = 34;
    const padR = 14;
    const padT = 16;
    const padB = 26;
    const innerW = W - padL - padR;
    const innerH = H - padT - padB;

    let grid = "";
    [0, 25, 50, 75, 100].forEach((val) => {
      const y = padT + innerH * (1 - val / 100);
      grid += `<line x1="${padL}" y1="${y}" x2="${W - padR}" y2="${y}" stroke="#1e293b" stroke-dasharray="3,4" />`;
      grid += `<text x="${padL - 6}" y="${y + 4}" text-anchor="end" fill="#64748b" font-size="10" font-family="monospace">${val}%</text>`;
    });

    if (!history.length) {
      svg.innerHTML = `${grid}<text x="${W / 2}" y="${H / 2}" text-anchor="middle" fill="#64748b" font-size="12">No trend data yet</text>`;
      return;
    }

    const xFor = (i) => {
      if (history.length === 1) return padL + innerW / 2;
      return padL + (i / (history.length - 1)) * innerW;
    };
    const yFor = (val) => padT + innerH * (1 - Math.max(0, Math.min(100, val)) / 100);

    const series = [
      { key: "cpu_percent", color: "#22c55e" },
      { key: "memory_percent", color: "#a78bfa" },
      { key: "disk_percent", color: "#38bdf8" },
    ];

    let linesHtml = "";
    series.forEach(({ key, color }) => {
      const pts = history
        .map((pt, i) => (typeof pt[key] === "number" ? { x: xFor(i), y: yFor(pt[key]), v: pt[key] } : null))
        .filter(Boolean);
      if (pts.length >= 2) {
        const path = pts.map((p, i) => `${i === 0 ? "M" : "L"}${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");
        linesHtml += `<path d="${path}" fill="none" stroke="${color}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" />`;
      }
      pts.forEach((p) => {
        linesHtml += `<circle cx="${p.x.toFixed(1)}" cy="${p.y.toFixed(1)}" r="3.4" fill="${color}" stroke="#090f1d" stroke-width="1.2"><title>${key}: ${p.v.toFixed(1)}%</title></circle>`;
      });
    });

    const firstLabel = formatTimeOnly(history[0].timestamp_utc);
    const lastLabel = formatTimeOnly(history[history.length - 1].timestamp_utc);
    let xLabels = `<text x="${xFor(0)}" y="${H - 7}" text-anchor="${history.length === 1 ? "middle" : "start"}" fill="#64748b" font-size="10" font-family="monospace">${firstLabel} UTC</text>`;
    if (history.length > 1) {
      xLabels += `<text x="${xFor(history.length - 1)}" y="${H - 7}" text-anchor="end" fill="#64748b" font-size="10" font-family="monospace">${lastLabel} UTC</text>`;
    }

    svg.innerHTML = grid + linesHtml + xLabels;
  }

  async function fetchJson(url) {
    const res = await fetch(`${url}?t=${Date.now()}`, { cache: "no-store" });
    if (!res.ok) throw new Error(`HTTP ${res.status} for ${url}`);
    return res.json();
  }

  async function loadDashboard() {
    const btn = document.getElementById("refreshBtn");
    btn.textContent = "Refreshing...";
    try {
      const [report, history, thresholds] = await Promise.all([
        fetchJson("./data/latest_report.json"),
        fetchJson("./data/history.json").catch(() => []),
        fetchJson("./data/thresholds.json").catch(() => null),
      ]);
      state.report = report;
      state.history = Array.isArray(history) ? history : [];
      state.thresholds = thresholds;

      renderHeader(report);
      renderMetrics(report, thresholds);
      renderLogs(report);
      renderTrendChart(state.history);
    } catch (err) {
      document.getElementById("overallText").textContent = "ERROR";
      document.getElementById("hostName").textContent = "Failed to load snapshot";
      document.getElementById("hostDetails").textContent = String(err);
    } finally {
      btn.textContent = "Refresh Data";
    }
  }

  document.getElementById("refreshBtn").addEventListener("click", loadDashboard);
  document.getElementById("logSearch").addEventListener("input", (e) => {
    state.searchQuery = e.target.value;
    if (state.report?.logs) renderLogFeed(state.report.logs);
  });

  document.querySelectorAll(".copy-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const text = btn.dataset.copy || "";
      try {
        await navigator.clipboard.writeText(text);
        const orig = btn.textContent;
        btn.textContent = "Copied!";
        setTimeout(() => { btn.textContent = orig; }, 1400);
      } catch {
        btn.textContent = "Select";
      }
    });
  });

  loadDashboard();
})();
