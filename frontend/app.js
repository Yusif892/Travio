const $ = (id) => document.getElementById(id);
let tripId = null;
let currentItinerary = null;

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
let busy = false;

function setBusy(on) {
  busy = on;
  for (const id of ACTION_IDS) {
    const el = $(id);
    if (el) el.disabled = on;
  }
}

function headers() {
  const result = { "Content-Type": "application/json" };
  const user = $("userId").value.trim();
  const key = $("apiKey").value.trim();
  if (user) result["X-User-Id"] = user;
  if (key) result["X-API-Key"] = key;
  return result;
}

async function api(path, options = {}) {
  setBusy(true);
  try {
    const response = await fetch(`/api/v1${path}`, {
      ...options,
      headers: { ...headers(), ...(options.headers || {}) },
    });
    const text = await response.text();
    let body = null;
    try {
      body = text ? JSON.parse(text) : null;
    } catch {
      body = text;
    }
    if (!response.ok) {
      const detail = body && body.detail ? body.detail : body;
      throw new Error(`${response.status}: ${JSON.stringify(detail)}`);
    }
    return body;
  } finally {
    setBusy(false);
  }
}

function setStatus(text, isError = false) {
  const node = $("status");
  node.textContent = text;
  node.classList.toggle("error", isError);
}

function show(value) {
  $("output").textContent = JSON.stringify(value, null, 2);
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

function renderItinerary(itinerary) {
  const container = $("itinerary");
  container.replaceChildren();
  if (!itinerary) return;
  for (const day of itinerary.days || []) {
    const section = document.createElement("div");
    section.className = "day";
    const title = document.createElement("h3");
    title.textContent = day.date;
    section.append(title);
    for (const item of day.items || []) {
      const row = document.createElement("div");
      row.className = "item";
      const when = document.createElement("span");
      when.textContent = `${String(item.start).slice(11, 16)} - ${String(item.end).slice(11, 16)}`;
      const name = document.createElement("span");
      name.textContent = item.title;
      const price = document.createElement("span");
      price.textContent = `${item.amount} ${item.currency || itinerary.currency || ""}`;
      row.append(when, name, price);
      section.append(row);
    }
    container.append(section);
  }
  const cost = document.createElement("div");
  cost.className = "cost";
  cost.textContent = `Total: ${itinerary.cost.total} ${itinerary.cost.currency} · budget ${
    itinerary.cost.within_budget ? "ok" : "exceeded"
  }`;
  container.append(cost);
}

async function loadItinerary() {
  if (!tripId) throw new Error("Create or load a trip first.");
  currentItinerary = await api(`/trips/${tripId}/itinerary`);
  renderItinerary(currentItinerary);
  setStatus(`Trip ${tripId} · itinerary v${currentItinerary.version}`);
  return currentItinerary;
}

async function loadTripDetail() {
  if (!tripId) return null;
  const detail = await api(`/trips/${tripId}`);
  if (detail.itinerary) {
    currentItinerary = detail.itinerary;
    renderItinerary(currentItinerary);
  }
  setStatus(`Trip ${tripId} · ${detail.status}`);
  show(detail);
  return detail;
}

$("createTrip").addEventListener("click", async () => {
  try {
    const created = await api("/trips", {
      method: "POST",
      body: JSON.stringify({
        request: requestBody(),
        message: $("message").value,
        user_id: $("userId").value.trim() || null,
      }),
    });
    tripId = created.trip_id;
    show(created);
    if (created.status === "accepted") {
      await loadItinerary();
    } else {
      setStatus(`${created.status}: ${created.message}`);
      renderItinerary(null);
    }
  } catch (error) {
    setStatus(error.message, true);
    show({ error: error.message });
  }
});

$("listTrips").addEventListener("click", async () => {
  try {
    const trips = await api("/trips");
    $("tripList").textContent = JSON.stringify(trips, null, 2);
    setStatus(`Loaded ${trips.length} trip(s).`);
  } catch (error) {
    setStatus(error.message, true);
  }
});

$("approve").addEventListener("click", async () => {
  try {
    if (!currentItinerary) await loadItinerary();
    const approval = await api(`/trips/${tripId}/approval`, {
      method: "POST",
      body: JSON.stringify({
        decision: "approved",
        expected_version: currentItinerary.version,
      }),
    });
    show(approval);
    await loadTripDetail();
  } catch (error) {
    setStatus(error.message, true);
  }
});

$("reject").addEventListener("click", async () => {
  try {
    if (!currentItinerary) await loadItinerary();
    const approval = await api(`/trips/${tripId}/approval`, {
      method: "POST",
      body: JSON.stringify({
        decision: "rejected",
        comment: $("feedback").value || null,
        expected_version: currentItinerary.version,
      }),
    });
    show(approval);
    await loadTripDetail();
  } catch (error) {
    setStatus(error.message, true);
  }
});

$("book").addEventListener("click", async () => {
  try {
    const booking = await api(`/trips/${tripId}/bookings`, { method: "POST" });
    show(booking);
    await loadTripDetail();
  } catch (error) {
    setStatus(error.message, true);
  }
});

$("sendFeedback").addEventListener("click", async () => {
  try {
    const message = $("feedback").value.trim();
    if (!message) throw new Error("Enter feedback first.");
    const result = await api(`/trips/${tripId}/feedback`, {
      method: "POST",
      body: JSON.stringify({
        message,
        expected_version: currentItinerary ? currentItinerary.version : null,
      }),
    });
    show(result);
    await loadItinerary();
  } catch (error) {
    setStatus(error.message, true);
  }
});

$("sendMessage").addEventListener("click", async () => {
  try {
    const message = $("feedback").value.trim() || "Update my trip";
    const result = await api(`/trips/${tripId}/messages`, {
      method: "POST",
      body: JSON.stringify({ message, request: requestBody() }),
    });
    show(result);
    await loadItinerary();
  } catch (error) {
    setStatus(error.message, true);
  }
});

$("savePreference").addEventListener("click", async () => {
  try {
    const entry = await api("/preferences", {
      method: "PUT",
      body: JSON.stringify({
        key: $("prefKey").value.trim(),
        value: $("prefValue").value,
        category: $("prefCategory").value.trim() || "general",
        trip_id: tripId,
      }),
    });
    show(entry);
    setStatus("Preference saved.");
  } catch (error) {
    setStatus(error.message, true);
  }
});

$("loadPreferences").addEventListener("click", async () => {
  try {
    const query = tripId ? `?trip_id=${encodeURIComponent(tripId)}` : "";
    const entries = await api(`/preferences${query}`);
    $("preferencesOutput").textContent = JSON.stringify(entries, null, 2);
    setStatus(`Loaded ${entries.length} preference(s).`);
  } catch (error) {
    setStatus(error.message, true);
  }
});
