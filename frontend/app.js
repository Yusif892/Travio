const $ = (id) => document.getElementById(id);
const ANONYMOUS_USER_SESSION_KEY = "travio-anonymous-user-id";
const savedAnonymousUserId = sessionStorage.getItem(ANONYMOUS_USER_SESSION_KEY);
if (savedAnonymousUserId) $("userId").value = savedAnonymousUserId;
$("userId").addEventListener("input", () => {
  if ($("userId").value !== sessionStorage.getItem(ANONYMOUS_USER_SESSION_KEY)) {
    sessionStorage.removeItem(ANONYMOUS_USER_SESSION_KEY);
  }
});

let tripId = null;
let currentItinerary = null;
let currentDetail = null;
let busy = false;

const ACTION_IDS = [
  "createTrip",
  "listTrips",
  "approve",
  "reject",
  "book",
  "sendFeedback",
  "sendMessage",
  "savePreference",
  "loadPreferences",
];

const STATUS_ICONS = {
  info: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"></circle><line x1="12" y1="16" x2="12" y2="12"></line><line x1="12" y1="8" x2="12.01" y2="8"></line></svg>',
  success: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 11.08V12a10 10 0 1 1-5.93-9.14"></path><polyline points="22 4 12 14.01 9 11.01"></polyline></svg>',
  error: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="10"></circle><line x1="15" y1="9" x2="9" y2="15"></line><line x1="9" y1="9" x2="15" y2="15"></line></svg>',
  warning: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"></path><line x1="12" y1="9" x2="12" y2="13"></line><line x1="12" y1="17" x2="12.01" y2="17"></line></svg>',
  loading: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a9 9 0 1 1-6.219-8.56"></path></svg>',
};

function setBusy(on) {
  busy = on;
  for (const id of ACTION_IDS) {
    const el = $(id);
    if (el) el.disabled = on;
  }
  document.querySelectorAll(".pref-remove, .trip-card-btn").forEach((el) => {
    el.disabled = on;
  });
}

function headers() {
  const result = { "Content-Type": "application/json" };
  const user = $("userId").value.trim();
  if (user) result["X-User-Id"] = user;
  return result;
}

function formatApiError(status, body) {
  const detail = body && body.detail !== undefined ? body.detail : body;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((err) => {
        const loc = Array.isArray(err.loc) ? err.loc.slice(1).join(".") : "";
        return loc ? `${loc}: ${err.msg}` : err.msg || JSON.stringify(err);
      })
      .join("; ");
  }
  if (detail && Array.isArray(detail.errors)) {
    return detail.errors.join("; ");
  }
  if (detail && typeof detail === "object") {
    return JSON.stringify(detail);
  }
  return `Request failed with status ${status}`;
}

async function api(path, options = {}, loadingLabel = "Working on your request...") {
  if (window.location.protocol === "file:") {
    throw new Error(
      "This page was opened directly from disk. Double-click START_TRAVIO.bat in the project folder, then use the browser page it opens (http://127.0.0.1:8080/ui/)."
    );
  }
  setBusy(true);
  setStatus(loadingLabel, { variant: "loading", title: "Processing" });
  try {
    let response;
    try {
      response = await fetch(`/api/v1${path}`, {
        ...options,
        headers: { ...headers(), ...(options.headers || {}) },
      });
    } catch {
      throw new Error(
        `Cannot reach the TRAVIO API at ${window.location.origin}/api/v1${path}. Make sure uvicorn is running and open the app via the server's /ui/ URL.`
      );
    }
    const text = await response.text();
    let body = null;
    try {
      body = text ? JSON.parse(text) : null;
    } catch {
      body = text;
    }
    if (!response.ok) {
      throw new Error(formatApiError(response.status, body));
    }
    return body;
  } finally {
    setBusy(false);
  }
}

function setStatus(text, { variant = "info", title = null } = {}) {
  const banner = $("statusBanner");
  const titleNode = $("statusTitle");
  const textNode = $("status");
  const iconNode = $("statusIcon");

  banner.className = `status-banner status-${variant}`;
  iconNode.innerHTML = STATUS_ICONS[variant] || STATUS_ICONS.info;

  const defaultTitles = {
    info: "Status",
    success: "Success",
    error: "Action Failed",
    warning: "Attention Needed",
    loading: "Working...",
  };
  titleNode.textContent = title || defaultTitles[variant] || "Status";
  textNode.textContent = text;
}

function notify(message, variant = "info") {
  const container = $("toastContainer");
  const toast = document.createElement("div");
  toast.className = `toast toast-${variant}`;
  const text = document.createElement("span");
  text.textContent = message;
  toast.append(text);
  container.append(toast);
  setTimeout(() => {
    toast.remove();
  }, 4200);
}

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function formatMoney(amount, currency = "USD") {
  const num = Number(amount);
  if (!Number.isFinite(num)) return `${amount ?? "0"} ${currency}`.trim();
  const code = (currency || "USD").trim().toUpperCase();
  try {
    return new Intl.NumberFormat(undefined, {
      style: "currency",
      currency: code,
      maximumFractionDigits: 2,
    }).format(num);
  } catch {
    return `${num.toFixed(2)} ${code}`.trim();
  }
}

function formatDateLabel(isoDate, includeWeekday = true) {
  if (!isoDate) return "—";
  const parts = String(isoDate).slice(0, 10).split("-").map(Number);
  if (parts.length !== 3 || parts.some(Number.isNaN)) return String(isoDate);
  const dt = new Date(Date.UTC(parts[0], parts[1] - 1, parts[2]));
  return new Intl.DateTimeFormat(undefined, {
    weekday: includeWeekday ? "short" : undefined,
    month: "short",
    day: "numeric",
    year: "numeric",
    timeZone: "UTC",
  }).format(dt);
}

function formatTimeRange(start, end) {
  const s = String(start || "").slice(11, 16);
  const e = String(end || "").slice(11, 16);
  if (s && e) return `${s} – ${e}`;
  return s || e || "All day";
}

function formatStatusLabel(status) {
  if (!status) return "Draft";
  return String(status)
    .replace(/_/g, " ")
    .replace(/\b\w/g, (ch) => ch.toUpperCase());
}

function statusBadgeClass(status) {
  const s = String(status || "").toLowerCase();
  if (["approved", "booked", "confirmed", "succeeded", "accepted"].includes(s)) return "state-success";
  if (["rejected", "failed", "cancelled"].includes(s)) return "state-danger";
  if (["awaiting_approval", "clarification_needed", "partially_booked", "pending"].includes(s)) return "state-warning";
  return "state-info";
}

function requestBody() {
  const preferences = $("preferences")
    .value.split(",")
    .map((item) => item.trim())
    .filter(Boolean);
  return {
    origin: $("origin").value.trim() || null,
    destination: $("destination").value.trim() || null,
    departure_date: $("departure").value || null,
    return_date: $("return").value || null,
    budget: $("budget").value || null,
    travelers: Number($("travelers").value) || null,
    currency: ($("currency").value || "USD").trim().toUpperCase(),
    preferences,
  };
}

function populateFormFromRequest(req) {
  if (!req) return;
  if (req.origin !== undefined && req.origin !== null) $("origin").value = req.origin;
  if (req.destination !== undefined && req.destination !== null) $("destination").value = req.destination;
  if (req.departure_date) $("departure").value = String(req.departure_date).slice(0, 10);
  if (req.return_date) $("return").value = String(req.return_date).slice(0, 10);
  if (req.budget !== undefined && req.budget !== null) $("budget").value = req.budget;
  if (req.travelers !== undefined && req.travelers !== null) $("travelers").value = req.travelers;
  if (req.currency) $("currency").value = req.currency;
  if (Array.isArray(req.preferences)) $("preferences").value = req.preferences.join(", ");
}

function updateStepper(status, hasItinerary) {
  const s = String(status || "").toLowerCase();
  const planned = $("workflowStepper").querySelector('[data-step="planned"]');
  const review = $("workflowStepper").querySelector('[data-step="awaiting_approval"]');
  const decision = $("workflowStepper").querySelector('[data-step="decision"]');
  const booked = $("workflowStepper").querySelector('[data-step="booked"]');
  const decisionLabel = $("decisionStepLabel");

  for (const node of [planned, review, decision, booked]) {
    node.className = "step-item";
  }
  decisionLabel.textContent = "Approval";

  if (!tripId) return;

  if (hasItinerary || ["awaiting_approval", "approved", "rejected", "booked", "partially_booked"].includes(s)) {
    planned.classList.add("is-done");
  } else {
    planned.classList.add("is-active");
    return;
  }

  if (s === "awaiting_approval" || s === "planning") {
    review.classList.add("is-active");
  } else if (s === "approved") {
    review.classList.add("is-done");
    decision.classList.add("is-done");
    decisionLabel.textContent = "Approved";
    booked.classList.add("is-active");
  } else if (s === "rejected") {
    review.classList.add("is-done");
    decision.classList.add("is-rejected");
    decisionLabel.textContent = "Rejected";
  } else if (s === "booked" || s === "partially_booked") {
    review.classList.add("is-done");
    decision.classList.add("is-done");
    decisionLabel.textContent = "Approved";
    booked.classList.add("is-done");
  }
}

function renderApprovalBanner(approval, status) {
  const container = $("approvalBanner");
  container.replaceChildren();

  const decision = approval?.decision ? String(approval.decision).toLowerCase() : null;
  const effective = decision || (status === "approved" || status === "rejected" ? status : null);

  if (!effective) {
    container.className = "decision-card hidden";
    return;
  }

  const isApproved = effective === "approved";
  container.className = `decision-card ${isApproved ? "decision-approved" : "decision-rejected"}`;

  const main = el("div", "decision-main");
  const icon = el("span", "decision-icon");
  icon.innerHTML = isApproved ? STATUS_ICONS.success : STATUS_ICONS.error;

  const textWrap = el("div");
  const heading = el(
    "strong",
    null,
    isApproved ? "Itinerary Approved — Ready for Booking" : "Itinerary Rejected — Changes Requested"
  );
  const sub = el(
    "p",
    null,
    isApproved
      ? "You approved this version of the plan. Click Book Approved Plan to confirm your reservations."
      : approval?.comment
        ? `Rejection reason: "${approval.comment}". Submit feedback below to generate an updated plan.`
        : "This plan was rejected and cannot be booked as-is. Enter feedback below to replan."
  );
  textWrap.append(heading, sub);
  main.append(icon, textWrap);

  const metaParts = [];
  if (approval?.itinerary_version) metaParts.push(`Version v${approval.itinerary_version}`);
  if (approval?.created_at) metaParts.push(new Date(approval.created_at).toLocaleString());
  const meta = el("div", "decision-meta", metaParts.join(" · "));

  container.append(main, meta);
}

function renderTripHeader(detail) {
  const pill = $("tripStatusPill");
  const versionBadge = $("versionBadge");
  const metaLine = $("tripMetaLine");

  if (!detail && !tripId) {
    pill.className = "state-badge state-neutral hidden";
    versionBadge.className = "version-pill hidden";
    metaLine.textContent = "No active trip selected";
    updateStepper("", false);
    renderApprovalBanner(null, null);
    return;
  }

  const status = detail?.status || (currentItinerary ? "awaiting_approval" : "draft");
  pill.className = `state-badge ${statusBadgeClass(status)}`;
  pill.textContent = formatStatusLabel(status);

  if (currentItinerary?.version) {
    versionBadge.textContent = `v${currentItinerary.version}`;
    versionBadge.classList.remove("hidden");
  } else {
    versionBadge.classList.add("hidden");
  }

  const req = detail?.trip_request;
  if (req && (req.origin || req.destination)) {
    const route = `${req.origin || "Origin"} → ${req.destination || "Destination"}`;
    const dates =
      req.departure_date && req.return_date
        ? `${formatDateLabel(req.departure_date, false)} – ${formatDateLabel(req.return_date, false)}`
        : "";
    const travelers = req.travelers ? `${req.travelers} traveler${req.travelers > 1 ? "s" : ""}` : "";
    metaLine.textContent = [route, dates, travelers].filter(Boolean).join(" · ");
  } else {
    metaLine.textContent = `Trip ID: ${tripId}`;
  }

  updateStepper(status, Boolean(currentItinerary));
  renderApprovalBanner(detail?.approval || null, status);
}

function renderEmptyItinerary() {
  const container = $("itinerary");
  container.replaceChildren();
  const card = el("section", "card empty-state-card");
  const empty = el("div", "empty-state");
  const icon = el("div", "empty-icon");
  icon.innerHTML =
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M17.8 19.2L16 11l3.5-3.5C21 6 21.5 4 21 3c-1-.5-3 0-4.5 1.5L13 8 4.8 6.2c-.5-.1-.9.1-1.1.5l-.3.5c-.2.5-.1 1 .3 1.3L9 12l-2 3H4l-1 1 3 2 2 3 1-1v-3l3-2 3.5 5.3c.3.4.8.5 1.3.3l.5-.2c.4-.3.6-.7.5-1.2z"></path></svg>';
  const h3 = el("h3", null, "Your itinerary will appear here");
  const p = el("p", null, "Fill out your origin, destination, dates, and budget on the left, then click Create Trip to generate a verified day-by-day plan.");
  empty.append(icon, h3, p);
  card.append(empty);
  container.append(card);
}

function renderItinerary(itinerary) {
  const container = $("itinerary");
  container.replaceChildren();
  if (!itinerary) {
    renderEmptyItinerary();
    return;
  }

  const currency = itinerary.currency || itinerary.cost?.currency || "USD";
  const cost = itinerary.cost || {};
  const days = itinerary.days || [];

  // 1. Summary & Cost Card
  const summaryCard = el("section", "card");
  const summaryHeader = el("div", "card-header");
  const titleRow = el("div", "card-title-row");
  titleRow.append(el("h2", null, "Cost & Trip Summary"));
  const budgetPill = el(
    "span",
    `state-badge ${cost.within_budget === false ? "state-danger" : "state-success"}`,
    cost.within_budget === false ? "Over Budget" : "Within Budget"
  );
  titleRow.append(budgetPill);
  summaryHeader.append(titleRow);
  summaryCard.append(summaryHeader);

  const metrics = el("div", "summary-grid");

  const totalMetric = el("div", "metric-card");
  totalMetric.append(
    el("span", "metric-label", "Total Cost"),
    el("span", "metric-value", formatMoney(cost.total ?? 0, currency)),
    el("span", "metric-sub", cost.budget ? `Budget: ${formatMoney(cost.budget, currency)}` : "No budget cap set")
  );

  const daysMetric = el("div", "metric-card");
  const itemCount = days.reduce((sum, d) => sum + (d.items ? d.items.length : 0), 0);
  daysMetric.append(
    el("span", "metric-label", "Trip Length"),
    el("span", "metric-value", `${days.length} Day${days.length === 1 ? "" : "s"}`),
    el("span", "metric-sub", `${itemCount} scheduled item${itemCount === 1 ? "" : "s"}`)
  );

  const estMetric = el("div", "metric-card");
  estMetric.append(
    el("span", "metric-label", "Estimated Portion"),
    el("span", "metric-value", formatMoney(cost.estimated_amount ?? 0, currency)),
    el("span", "metric-sub", Number(cost.estimated_amount || 0) > 0 ? "Includes provider estimates" : "All prices confirmed")
  );

  metrics.append(totalMetric, daysMetric, estMetric);
  summaryCard.append(metrics);

  const byCategory = cost.by_category || {};
  const entries = Object.entries(byCategory);
  if (entries.length > 0) {
    const breakdown = el("div", "cost-breakdown");
    const totalNum = Math.max(Number(cost.total || 0), 1);
    for (const [category, amount] of entries) {
      const row = el("div", "cost-bar-row");
      row.append(el("span", "cost-bar-label", category));
      const track = el("div", "cost-bar-track");
      const fill = el("div", "cost-bar-fill");
      const pct = Math.min(100, Math.max(4, Math.round((Number(amount || 0) / totalNum) * 100)));
      fill.style.width = `${pct}%`;
      track.append(fill);
      row.append(track, el("span", "cost-bar-amount", formatMoney(amount, currency)));
      breakdown.append(row);
    }
    summaryCard.append(breakdown);
  }
  container.append(summaryCard);

  // 2. Conflicts, Unscheduled Activities, Notes
  const unscheduled = itinerary.unscheduled || [];
  const conflicts = (itinerary.conflicts || []).filter(
    (c) => !(unscheduled.length > 0 && c.code === "UNSCHEDULED_ACTIVITY")
  );
  const notes = itinerary.notes || [];

  const CONFLICT_LABELS = {
    BUDGET_EXCEEDED: "Over Budget",
    OVERLAP: "Schedule Overlap",
    OUTSIDE_OPENING_HOURS: "Outside Opening Hours",
    INSUFFICIENT_TRAVEL: "Tight Travel Time",
    MIN_CONNECTION: "Short Connection",
    LODGING_NOT_COVERING: "Lodging Gap",
    CURRENCY_MISMATCH: "Currency Mismatch",
    UNSCHEDULED_ACTIVITY: "Unscheduled Activity",
    MISSING_DATA: "Missing Details",
  };

  if (conflicts.length > 0 || unscheduled.length > 0 || notes.length > 0) {
    const alertsCard = el("section", "card");
    const hdr = el("div", "card-header");
    hdr.append(el("h2", null, "Trip Notes & Alerts"));
    alertsCard.append(hdr);

    const list = el("div", "alert-list");
    for (const c of conflicts) {
      const sev = String(c.severity || "warning").toLowerCase();
      const item = el("div", `alert-item ${sev === "error" ? "alert-error" : "alert-warning"}`);
      const body = el("div");
      const label = CONFLICT_LABELS[c.code] || formatStatusLabel(String(c.code || "Alert").toLowerCase());
      body.append(el("strong", null, `${label}: `), document.createTextNode(c.message || ""));
      item.append(body);
      if (c.day) item.append(el("span", "tag", formatDateLabel(c.day, false)));
      list.append(item);
    }

    if (unscheduled.length > 0) {
      const item = el("div", "alert-item alert-warning");
      const body = el("div");
      const names = unscheduled.map((u) => u.title).join(", ");
      const reason = unscheduled[0]?.reason || "Could not fit within your daily schedule.";
      body.append(
        el("strong", null, `${unscheduled.length} Unscheduled Activit${unscheduled.length === 1 ? "y" : "ies"}: `),
        document.createTextNode(`${names} — ${reason}`)
      );
      item.append(body);
      list.append(item);
    }

    for (const note of notes) {
      const item = el("div", "alert-item alert-info");
      item.append(el("span", null, note));
      list.append(item);
    }

    alertsCard.append(list);
    container.append(alertsCard);
  }

  // Build explanation lookup map
  const explanationMap = new Map();
  for (const exp of itinerary.explanations || []) {
    if (exp.item_id && exp.text) explanationMap.set(exp.item_id, exp.text);
  }

  // 3. Day-by-day Timeline
  days.forEach((day, idx) => {
    const dayCard = el("section", "day-card");
    const dayHeader = el("div", "day-header");
    const left = el("div", "day-title-group");
    left.append(
      el("span", "day-number", `Day ${idx + 1}`),
      el("h3", "day-date", formatDateLabel(day.date, true))
    );
    const count = day.items ? day.items.length : 0;
    dayHeader.append(left, el("span", "count-pill", `${count} item${count === 1 ? "" : "s"}`));
    dayCard.append(dayHeader);

    const itemsWrap = el("div", "day-items");
    if (count === 0) {
      itemsWrap.append(el("p", "card-subtitle", "Free day — no scheduled activities."));
    } else {
      for (const item of day.items) {
        const row = el("article", "timeline-item");
        row.append(el("div", "item-time", formatTimeRange(item.start, item.end)));

        const content = el("div", "item-content");
        const titleRow = el("div", "item-title-row");
        const kind = String(item.kind || "activity").toLowerCase();
        titleRow.append(
          el("span", `kind-badge kind-${kind}`, kind),
          el("span", "item-title", item.title)
        );
        if (item.category && item.category !== kind) {
          titleRow.append(el("span", "tag", item.category));
        }
        content.append(titleRow);

        const explanation = item.explanation || explanationMap.get(item.item_id);
        if (explanation) {
          content.append(el("p", "item-explanation", explanation));
        }

        const priceCol = el("div", "item-price-col");
        priceCol.append(el("span", "item-price", formatMoney(item.amount ?? 0, item.currency || currency)));
        if (item.is_estimate) {
          priceCol.append(el("span", "estimate-tag", "Estimate"));
        }

        row.append(content, priceCol);
        itemsWrap.append(row);
      }
    }

    dayCard.append(itemsWrap);
    container.append(dayCard);
  });
}

function renderBookings(bookings) {
  const section = $("bookingsSection");
  const list = $("bookingsList");
  const badge = $("bookingsBadge");
  list.replaceChildren();

  if (!Array.isArray(bookings) || bookings.length === 0) {
    section.classList.add("hidden");
    return;
  }

  section.classList.remove("hidden");
  const allConfirmed = bookings.every((b) => String(b.status).toLowerCase() === "confirmed");
  badge.className = `state-badge ${allConfirmed ? "state-success" : "state-warning"}`;
  badge.textContent = allConfirmed ? "All Confirmed" : "Partial / Check Status";
  badge.classList.remove("hidden");

  for (const b of bookings) {
    const card = el("div", "booking-card");
    const top = el("div", "booking-top");
    top.append(
      el("span", `kind-badge kind-${String(b.item_kind || "activity").toLowerCase()}`, b.item_kind || "item"),
      el("span", `state-badge ${statusBadgeClass(b.status)}`, formatStatusLabel(b.status))
    );
    card.append(top);
    card.append(el("div", "booking-ref", `Ref: ${b.confirmation_id || b.booking_id}`));
    const meta = [];
    if (b.provider) meta.push(`Provider: ${b.provider}`);
    if (b.amount !== undefined && b.amount !== null) meta.push(formatMoney(b.amount, b.currency || "USD"));
    card.append(el("div", "trip-dates", meta.join(" · ")));
    if (b.error) {
      card.append(el("div", "alert-item alert-error", b.error));
    }
    list.append(card);
  }
}

function renderTripsList(trips) {
  const container = $("tripList");
  const countBadge = $("tripCountBadge");
  container.replaceChildren();

  countBadge.textContent = String(trips.length);
  countBadge.classList.remove("hidden");

  if (!trips || trips.length === 0) {
    const empty = el("div", "empty-state compact");
    empty.append(el("p", null, "No saved trips found for this traveler."));
    container.append(empty);
    return;
  }

  for (const trip of trips) {
    const btn = el("button", `trip-card-btn${trip.trip_id === tripId ? " is-selected" : ""}`);
    btn.type = "button";
    const top = el("div", "trip-card-top");
    const route = `${trip.origin || "Origin"} → ${trip.destination || "Destination"}`;
    top.append(
      el("span", "trip-route", route),
      el("span", `state-badge ${statusBadgeClass(trip.status)}`, formatStatusLabel(trip.status))
    );
    const dates =
      trip.departure_date && trip.return_date
        ? `${formatDateLabel(trip.departure_date, false)} – ${formatDateLabel(trip.return_date, false)}`
        : `ID: ${String(trip.trip_id).slice(0, 8)}...`;
    btn.append(top, el("span", "trip-dates", dates));
    btn.addEventListener("click", async () => {
      tripId = trip.trip_id;
      try {
        await loadTripDetail();
        renderTripsList(trips);
        notify(`Loaded trip to ${trip.destination || "destination"}.`, "info");
      } catch (error) {
        setStatus(error.message, { variant: "error", title: "Could not load trip" });
        notify(error.message, "error");
      }
    });
    container.append(btn);
  }
}

function renderPreferencesList(entries) {
  const container = $("preferencesOutput");
  container.replaceChildren();

  if (!entries || entries.length === 0) {
    const empty = el("div", "empty-state compact");
    empty.append(el("p", null, "No saved preferences yet."));
    container.append(empty);
    return;
  }

  for (const entry of entries) {
    const row = el("div", "pref-item");
    const info = el("div", "pref-info");
    info.append(
      el("span", "pref-key", entry.key),
      document.createTextNode("="),
      el("span", "pref-val", String(entry.value)),
      el("span", "tag", entry.category || "general"),
      el("span", "tag", entry.trip_id ? "This trip" : "Global")
    );

    const removeBtn = el("button", "pref-remove", "Remove");
    removeBtn.type = "button";
    removeBtn.addEventListener("click", async () => {
      try {
        const query = entry.trip_id ? `?trip_id=${encodeURIComponent(entry.trip_id)}` : "";
        await api(`/preferences/${encodeURIComponent(entry.key)}${query}`, { method: "DELETE" }, "Removing preference...");
        notify(`Removed preference "${entry.key}".`, "info");
        await refreshPreferences();
      } catch (error) {
        setStatus(error.message, { variant: "error", title: "Could not remove preference" });
        notify(error.message, "error");
      }
    });

    row.append(info, removeBtn);
    container.append(row);
  }
}

function renderFeedbackSummary(result) {
  const box = $("feedbackSummary");
  box.replaceChildren();
  if (!result) {
    box.className = "feedback-summary hidden";
    return;
  }

  const isClarification = Boolean(result.needs_clarification);
  const changedCount = Array.isArray(result.changed_days) ? result.changed_days.length : 0;
  box.className = `feedback-summary${isClarification ? " is-clarification" : ""}`;

  const header = el("div", "feedback-summary-header");
  const intent = result.intent || {};
  const titleText = isClarification
    ? "Clarification Needed"
    : changedCount > 0
      ? `Feedback Applied (${formatStatusLabel(intent.action || "updated")} → ${formatStatusLabel(intent.target || "itinerary")})`
      : `Feedback Reviewed (${formatStatusLabel(intent.action || "note")} → ${formatStatusLabel(intent.target || "itinerary")})`;
  const badgeClass = isClarification ? "state-warning" : changedCount > 0 ? "state-success" : "state-info";
  const badgeText = isClarification ? "Needs Details" : changedCount > 0 ? "Replanned" : "No Changes";
  header.append(
    el("strong", null, titleText),
    el("span", `state-badge ${badgeClass}`, badgeText)
  );
  box.append(header);

  if (result.clarification) {
    box.append(el("p", null, result.clarification));
  }

  if (Array.isArray(result.notes) && result.notes.length > 0) {
    for (const note of result.notes) {
      box.append(el("p", null, note));
    }
  }

  const tags = el("div", "feedback-tags");
  if (Array.isArray(result.changed_days) && result.changed_days.length > 0) {
    tags.append(el("span", "tag", `Changed: ${result.changed_days.map((d) => formatDateLabel(d, false)).join(", ")}`));
  }
  if (Array.isArray(result.unchanged_days) && result.unchanged_days.length > 0) {
    tags.append(el("span", "tag", `Preserved: ${result.unchanged_days.length} day(s)`));
  }
  if (Array.isArray(result.reverified_item_ids) && result.reverified_item_ids.length > 0) {
    tags.append(el("span", "tag", `Re-verified: ${result.reverified_item_ids.length} item(s)`));
  }
  if (tags.childElementCount > 0) box.append(tags);

  if (Array.isArray(result.verification_failures) && result.verification_failures.length > 0) {
    box.append(el("p", null, `Verification notes: ${result.verification_failures.join("; ")}`));
  }
}

async function loadItinerary() {
  if (!tripId) throw new Error("Create or load a trip first.");
  currentItinerary = await api(`/trips/${tripId}/itinerary`, {}, "Loading itinerary...");
  renderItinerary(currentItinerary);
  renderTripHeader(currentDetail);
  setStatus(`Loaded itinerary v${currentItinerary.version}. Review the schedule below and approve when ready.`, {
    variant: "info",
    title: `Itinerary v${currentItinerary.version} Ready`,
  });
  return currentItinerary;
}

async function loadTripDetail() {
  if (!tripId) return null;
  const detail = await api(`/trips/${tripId}`, {}, "Loading trip details...");
  currentDetail = detail;
  if (detail.trip_request) populateFormFromRequest(detail.trip_request);
  if (detail.itinerary) {
    currentItinerary = detail.itinerary;
    renderItinerary(currentItinerary);
  } else {
    currentItinerary = null;
    renderEmptyItinerary();
  }
  renderBookings(detail.bookings || []);
  renderTripHeader(detail);

  const s = String(detail.status || "").toLowerCase();
  if (s === "approved") {
    setStatus("Your plan is approved and ready to book.", { variant: "success", title: "Plan Approved" });
  } else if (s === "rejected") {
    setStatus("This plan was rejected. Submit feedback below to generate an updated itinerary.", {
      variant: "error",
      title: "Plan Rejected",
    });
  } else if (s === "booked") {
    setStatus("All trip reservations are confirmed.", { variant: "success", title: "Trip Booked" });
  } else if (s === "partially_booked" || s === "failed") {
    setStatus(`Trip status is ${formatStatusLabel(s)}. Review booking details below.`, {
      variant: "warning",
      title: formatStatusLabel(s),
    });
  } else {
    setStatus(`Itinerary v${currentItinerary?.version || 1} is awaiting your review.`, {
      variant: "info",
      title: "Awaiting Approval",
    });
  }
  return detail;
}

async function refreshPreferences() {
  const query = tripId ? `?trip_id=${encodeURIComponent(tripId)}` : "";
  const entries = await api(`/preferences${query}`, {}, "Loading preferences...");
  renderPreferencesList(entries);
  return entries;
}

function validateTripDates(req) {
  const today = new Date();
  const yyyy = today.getFullYear();
  const mm = String(today.getMonth() + 1).padStart(2, "0");
  const dd = String(today.getDate()).padStart(2, "0");
  const todayIso = `${yyyy}-${mm}-${dd}`;

  if (req.departure_date && req.departure_date < todayIso) {
    throw new Error(`Departure date (${req.departure_date}) cannot be in the past. Choose ${todayIso} or later.`);
  }
  if (req.return_date && req.return_date < todayIso) {
    throw new Error(`Return date (${req.return_date}) cannot be in the past. Choose ${todayIso} or later.`);
  }
  if (req.departure_date && req.return_date && req.return_date < req.departure_date) {
    throw new Error("Return date must be on or after the departure date.");
  }
}

function initDateBounds() {
  const today = new Date();
  const todayIso = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-${String(today.getDate()).padStart(2, "0")}`;
  const dep = $("departure");
  const ret = $("return");
  if (dep) {
    dep.min = todayIso;
    dep.addEventListener("change", () => {
      if (ret) ret.min = dep.value && dep.value >= todayIso ? dep.value : todayIso;
    });
  }
  if (ret) {
    ret.min = dep && dep.value >= todayIso ? dep.value : todayIso;
  }
}

initDateBounds();

$("createTrip").addEventListener("click", async () => {
  try {
    const req = requestBody();
    validateTripDates(req);
    $("feedbackSummary").className = "feedback-summary hidden";
    const created = await api(
      "/trips",
      {
        method: "POST",
        body: JSON.stringify({
          request: req,
          message: $("message").value,
          user_id: $("userId").value.trim() || null,
        }),
      },
      "Planning your trip across transport, lodging, and experiences..."
    );
    if (created.access_token) {
      $("userId").value = created.access_token;
      sessionStorage.setItem(ANONYMOUS_USER_SESSION_KEY, created.access_token);
    }
    tripId = created.trip_id;

    if (created.status === "accepted") {
      await loadTripDetail();
      notify("Trip itinerary generated and verified!", "success");
    } else if (created.status === "clarification_needed") {
      currentItinerary = null;
      currentDetail = null;
      renderEmptyItinerary();
      renderBookings([]);
      renderTripHeader(null);
      const missing = (created.missing_fields || []).join(", ");
      setStatus(`${created.message}${missing ? ` Missing: ${missing}.` : ""}`, {
        variant: "warning",
        title: "More Details Needed",
      });
      notify("Please fill in the missing trip details and click Continue / Update Trip.", "warning");
    } else {
      currentItinerary = null;
      currentDetail = null;
      renderEmptyItinerary();
      renderBookings([]);
      renderTripHeader(null);
      setStatus(created.message || "Trip request was rejected.", {
        variant: "error",
        title: "Request Rejected",
      });
      notify("Trip request rejected by intake checks.", "error");
    }
  } catch (error) {
    setStatus(error.message, { variant: "error", title: "Could Not Create Trip" });
    notify(error.message, "error");
  }
});

$("listTrips").addEventListener("click", async () => {
  try {
    const trips = await api("/trips", {}, "Loading your trips...");
    renderTripsList(trips);
    setStatus(`Loaded ${trips.length} saved trip${trips.length === 1 ? "" : "s"}.`, {
      variant: "info",
      title: "Trip History Updated",
    });
    notify(`Loaded ${trips.length} trip(s).`, "info");
  } catch (error) {
    setStatus(error.message, { variant: "error", title: "Could Not Load Trips" });
    notify(error.message, "error");
  }
});

$("approve").addEventListener("click", async () => {
  try {
    if (!tripId) throw new Error("Create or load a trip first.");
    if (!currentItinerary) await loadItinerary();
    const approval = await api(
      `/trips/${tripId}/approval`,
      {
        method: "POST",
        body: JSON.stringify({
          decision: "approved",
          comment: $("feedback").value.trim() || null,
          expected_version: currentItinerary.version,
        }),
      },
      "Recording your approval..."
    );
    await loadTripDetail();
    notify(`Itinerary v${approval.itinerary_version} approved!`, "success");
  } catch (error) {
    setStatus(error.message, { variant: "error", title: "Approval Failed" });
    notify(error.message, "error");
  }
});

$("reject").addEventListener("click", async () => {
  if (!tripId) {
    setStatus("Create or load a trip first.", { variant: "warning", title: "Choose a Trip" });
    notify("Create or load a trip first.", "warning");
    return;
  }

  // Requesting a change should begin a refinement rather than reject the
  // entire itinerary. This also avoids showing an alarming error-state icon.
  const feedback = $("feedback");
  feedback.focus();
  feedback.scrollIntoView({ behavior: "smooth", block: "center" });
  setStatus("Tell us what you would like to change, then select Refine plan.", {
    variant: "info",
    title: "What should we adjust?",
  });
  notify("Add your requested changes below.", "info");
});

$("book").addEventListener("click", async () => {
  try {
    if (!tripId) throw new Error("Create or load a trip first.");
    const booking = await api(`/trips/${tripId}/bookings`, { method: "POST" }, "Confirming bookings...");
    await loadTripDetail();
    if (booking.status === "confirmed" && !booking.partial) {
      notify("All reservations confirmed!", "success");
    } else {
      notify("Booking completed with partial or failed items. Check details below.", "warning");
    }
  } catch (error) {
    setStatus(error.message, { variant: "error", title: "Booking Blocked" });
    notify(error.message, "error");
  }
});

$("sendFeedback").addEventListener("click", async () => {
  try {
    if (!tripId) throw new Error("Create or load a trip first.");
    const message = $("feedback").value.trim();
    if (!message) throw new Error("Enter feedback first.");
    const result = await api(
      `/trips/${tripId}/feedback`,
      {
        method: "POST",
        body: JSON.stringify({
          message,
          expected_version: currentItinerary ? currentItinerary.version : null,
        }),
      },
      "Replanning affected parts of your itinerary..."
    );
    renderFeedbackSummary(result);

    if (result.needs_clarification) {
      setStatus(result.clarification || "Please clarify your feedback so we can update the right part of the trip.", {
        variant: "warning",
        title: "Clarification Needed",
      });
      notify("Clarification needed before replanning.", "warning");
    } else if (Array.isArray(result.changed_days) && result.changed_days.length > 0) {
      await loadTripDetail();
      notify("Itinerary updated based on your feedback!", "success");
    } else {
      const note = (result.notes && result.notes[0]) || "No itinerary changes were needed.";
      setStatus(note, { variant: "info", title: "Feedback Reviewed" });
      notify(note, "info");
    }
  } catch (error) {
    setStatus(error.message, { variant: "error", title: "Feedback Failed" });
    notify(error.message, "error");
  }
});

$("sendMessage").addEventListener("click", async () => {
  try {
    if (!tripId) throw new Error("Create or load a trip first.");
    const req = requestBody();
    validateTripDates(req);
    const message = $("feedback").value.trim() || "Update my trip";
    const result = await api(
      `/trips/${tripId}/messages`,
      {
        method: "POST",
        body: JSON.stringify({ message, request: req }),
      },
      "Updating your trip..."
    );
    if (result.status === "accepted") {
      await loadTripDetail();
      notify("Trip updated!", "success");
    } else {
      setStatus(result.message || "Update requires more details.", {
        variant: result.status === "rejected" ? "error" : "warning",
        title: formatStatusLabel(result.status),
      });
    }
  } catch (error) {
    setStatus(error.message, { variant: "error", title: "Update Failed" });
    notify(error.message, "error");
  }
});

$("savePreference").addEventListener("click", async () => {
  try {
    const key = $("prefKey").value.trim();
    if (!key) throw new Error("Enter a preference key.");
    const entry = await api(
      "/preferences",
      {
        method: "PUT",
        body: JSON.stringify({
          key,
          value: $("prefValue").value,
          category: $("prefCategory").value.trim() || "general",
          trip_id: tripId,
        }),
      },
      "Saving preference..."
    );
    await refreshPreferences();
    setStatus(`Saved preference "${entry.key}".`, { variant: "success", title: "Preference Saved" });
    notify(`Preference "${entry.key}" saved.`, "success");
  } catch (error) {
    setStatus(error.message, { variant: "error", title: "Could Not Save Preference" });
    notify(error.message, "error");
  }
});

$("loadPreferences").addEventListener("click", async () => {
  try {
    const entries = await refreshPreferences();
    setStatus(`Loaded ${entries.length} preference${entries.length === 1 ? "" : "s"}.`, {
      variant: "info",
      title: "Preferences Loaded",
    });
    notify(`Loaded ${entries.length} preference(s).`, "info");
  } catch (error) {
    setStatus(error.message, { variant: "error", title: "Could Not Load Preferences" });
    notify(error.message, "error");
  }
});

document.querySelectorAll(".chip[data-feedback]").forEach((chip) => {
  chip.addEventListener("click", () => {
    $("feedback").value = chip.getAttribute("data-feedback") || "";
    $("feedback").focus();
  });
});

// The editorial landing controls intentionally feed the same trip request used
// by the API workspace, so the discovery experience is more than decorative.
document.querySelectorAll("[data-scroll]").forEach((control) => {
  control.addEventListener("click", () => {
    document.querySelector(control.getAttribute("data-scroll"))?.scrollIntoView({ behavior: "smooth" });
  });
});

document.querySelectorAll(".mood[data-mood]").forEach((mood) => {
  mood.addEventListener("click", () => {
    mood.classList.toggle("is-selected");
    const choices = [...document.querySelectorAll(".mood.is-selected")].map((node) => node.dataset.mood);
    $("preferences").value = choices.join(", ");
  });
});

document.querySelectorAll(".destination-card[data-destination]").forEach((card) => {
  card.addEventListener("click", () => {
    $("destination").value = card.dataset.destination || "";
    document.querySelector("#trip-canvas")?.scrollIntoView({ behavior: "smooth" });
    $("destination").focus();
  });
});

// Keep the small decorative aircraft tied to actual page progress. A single
// animation-frame loop coalesces scroll events and never touches form handlers.
const flightSvg = document.querySelector(".scroll-flight");
if (flightSvg && !window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
  const flightTrack = flightSvg.querySelector(".scroll-flight-track");
  const flightProgress = flightSvg.querySelector(".scroll-flight-progress");
  const flightPlane = flightSvg.querySelector(".scroll-flight-plane");
  let flightFrame = 0;
  let flightPathLength = 0;
  let flightPageProgress = 0;

  const updateFlightRoute = () => {
    const width = window.innerWidth;
    const height = window.innerHeight;
    const x = Math.max(40, Math.min(58, width * 0.04));
    const start = Math.min(72, height * 0.11);
    const end = Math.max(start + 1, height - Math.min(72, height * 0.11));
    const span = end - start;
    const route = `M${x} ${start} C${x - 20} ${start + span * 0.12}, ${x + 14} ${start + span * 0.23}, ${x - 5} ${start + span * 0.34} S${x - 22} ${start + span * 0.52}, ${x - 4} ${start + span * 0.64} S${x + 16} ${start + span * 0.84}, ${x - 10} ${end}`;
    flightSvg.setAttribute("viewBox", `0 0 ${width} ${height}`);
    flightSvg.setAttribute("preserveAspectRatio", "none");
    flightTrack.setAttribute("d", route);
    flightProgress.setAttribute("d", route);
    flightPathLength = flightTrack.getTotalLength();
    flightProgress.style.strokeDasharray = `${flightPathLength}`;
    renderFlight();
  };

  const renderFlight = () => {
    flightFrame = 0;
    const maxScroll = Math.max(1, document.documentElement.scrollHeight - window.innerHeight);
    const progress = Math.max(0, Math.min(1, window.scrollY / maxScroll));
    flightPageProgress += (progress - flightPageProgress) * 0.16;
    const distance = flightPageProgress * flightPathLength;
    const point = flightTrack.getPointAtLength(distance);
    const next = flightTrack.getPointAtLength(Math.min(flightPathLength, distance + 1));
    const angle = Math.atan2(next.y - point.y, next.x - point.x) * 180 / Math.PI + 90;
    flightProgress.style.strokeDashoffset = `${flightPathLength - distance}`;
    flightPlane.setAttribute("transform", `translate(${point.x} ${point.y}) rotate(${angle})`);
    document.body.classList.toggle("is-scrolled", window.scrollY > 24);
    if (Math.abs(progress - flightPageProgress) > 0.001) flightFrame = window.requestAnimationFrame(renderFlight);
  };

  const scheduleFlight = () => {
    if (!flightFrame) flightFrame = window.requestAnimationFrame(renderFlight);
  };
  updateFlightRoute();
  window.addEventListener("scroll", scheduleFlight, { passive: true });
  window.addEventListener("resize", updateFlightRoute, { passive: true });
}

// Ease the hero illustration out as its section scrolls away, and restore it
// when the traveler scrolls back toward the top.
const heroSection = document.querySelector(".hero");
const heroArtScroll = document.querySelector(".hero-art-scroll");
if (heroSection && heroArtScroll) {
  let heroArtFrame = 0;
  const renderHeroArt = () => {
    heroArtFrame = 0;
    const progress = Math.max(0, Math.min(1, window.scrollY / Math.max(1, heroSection.offsetHeight)));
    const fadeProgress = Math.max(0, Math.min(1, (progress - 0.08) / 0.92));
    const easedFade = fadeProgress * fadeProgress * (3 - 2 * fadeProgress);
    heroArtScroll.style.filter = `blur(${(12 * progress).toFixed(1)}px)`;
    heroArtScroll.style.opacity = `${1 - easedFade}`;
  };
  const scheduleHeroArt = () => {
    if (!heroArtFrame) heroArtFrame = window.requestAnimationFrame(renderHeroArt);
  };
  renderHeroArt();
  window.addEventListener("scroll", scheduleHeroArt, { passive: true });
  window.addEventListener("resize", scheduleHeroArt, { passive: true });
}

// Make the preference store understandable to travelers while preserving the
// existing key/value/category API contract behind the scenes.
const preferencePanel = document.querySelector(".preferences-panel");
if (preferencePanel) {
  const preferenceStyles = document.createElement("link");
  preferenceStyles.rel = "stylesheet";
  preferenceStyles.href = "preferences.css";
  document.head.append(preferenceStyles);

  const heading = preferencePanel.querySelector("h3");
  if (heading) heading.textContent = "Your travel style";
  const helper = document.createElement("p");
  helper.className = "pref-help";
  helper.textContent = "Tell Travio what makes a trip feel right for you. Add interests, pace, budget, or stay preferences once and reuse them on future journeys.";
  heading?.after(helper);

  const prefLabels = {
    prefKey: ["What matters to you?", "e.g. interests, pace, accommodation"],
    prefValue: ["Your preference", "e.g. museums, local food, shopping"],
    prefCategory: ["Trip area", "e.g. activities, stay, budget"],
  };
  for (const [id, [labelText, placeholder]] of Object.entries(prefLabels)) {
    const input = $(id);
    if (!input) continue;
    const label = document.createElement("label");
    label.className = "pref-field";
    const caption = document.createElement("span");
    caption.textContent = labelText;
    input.placeholder = placeholder;
    if (id === "prefKey" && input.value === "pace") input.value = "interests";
    if (id === "prefValue" && input.value === "relaxed") input.value = "museums, local food";
    if (id === "prefCategory" && input.value === "planning") input.value = "activities";
    input.parentElement?.replaceChild(label, input);
    label.append(caption, input);
  }

  const suggestions = document.createElement("div");
  suggestions.className = "pref-suggestions";
  ["Museums", "Local food", "Shopping", "Adventure", "Relaxed pace", "Comfortable stay"].forEach((text) => {
    const chip = document.createElement("button");
    chip.type = "button";
    chip.className = "pref-suggestion";
    chip.textContent = `+ ${text}`;
    chip.addEventListener("click", () => {
      const current = $("prefValue").value.trim();
      const values = current ? current.split(",").map((value) => value.trim()).filter(Boolean) : [];
      if (!values.some((value) => value.toLowerCase() === text.toLowerCase())) values.push(text.toLowerCase());
      $("prefValue").value = values.join(", ");
      $("prefValue").focus();
    });
    suggestions.append(chip);
  });
  preferencePanel.querySelector(".pref-inputs")?.after(suggestions);
}
