const JAPAN_CENTER = { lat: 36.2048, lng: 138.2529 };

const state = {
  map: null,
  markers: [],
  infoWindow: null,
  places: [],
  filteredPlaces: [],
  nextPageToken: "",
  lastSearch: null,
  loading: false,
  apiTesting: false
};

const elements = {
  navItems: document.querySelectorAll(".nav-item"),
  scrapperView: document.querySelector("#scrapper-view"),
  connectApiView: document.querySelector("#connect-api-view"),
  form: document.querySelector("#search-form"),
  query: document.querySelector("#query"),
  type: document.querySelector("#type"),
  minRating: document.querySelector("#min-rating"),
  openNow: document.querySelector("#open-now"),
  loadMore: document.querySelector("#load-more"),
  clearResults: document.querySelector("#clear-results"),
  exportCsv: document.querySelector("#export-csv"),
  exportJson: document.querySelector("#export-json"),
  status: document.querySelector("#status"),
  resultsBody: document.querySelector("#results-body"),
  filter: document.querySelector("#filter"),
  mapEmpty: document.querySelector("#map-empty"),
  statCount: document.querySelector("#stat-count"),
  statRating: document.querySelector("#stat-rating"),
  apiKey: document.querySelector("#api-key"),
  toggleApiKey: document.querySelector("#toggle-api-key"),
  testApiKey: document.querySelector("#test-api-key"),
  apiCurrentStatus: document.querySelector("#api-current-status"),
  apiStatusPill: document.querySelector("#api-status-pill"),
  apiMaskedKey: document.querySelector("#api-masked-key"),
  apiConnectedDate: document.querySelector("#api-connected-date"),
  apiCallCount: document.querySelector("#api-call-count"),
  apiUsageFill: document.querySelector("#api-usage-fill"),
  apiUsageNote: document.querySelector("#api-usage-note"),
  apiMessage: document.querySelector("#api-message")
};

document.addEventListener("DOMContentLoaded", init);

async function init() {
  lucide.createIcons();
  bindEvents();
  await refreshApiStatus();
  await loadGoogleMap();
}

function bindEvents() {
  elements.navItems.forEach(item => {
    item.addEventListener("click", () => setActiveView(item.dataset.view));
  });

  elements.form.addEventListener("submit", event => {
    event.preventDefault();
    search(false);
  });

  elements.loadMore.addEventListener("click", () => search(true));
  elements.clearResults.addEventListener("click", clearResults);
  elements.filter.addEventListener("input", applyFilter);
  elements.exportCsv.addEventListener("click", exportCsv);
  elements.exportJson.addEventListener("click", exportJson);
  elements.toggleApiKey.addEventListener("click", toggleApiKeyVisibility);
  elements.testApiKey.addEventListener("click", testAndSaveApiKey);
}

async function loadGoogleMap() {
  try {
    const config = await fetchJson("/api/config");
    if (!config.mapsBrowserKey) {
      setStatus("Missing Google Maps key. Open Connect API and test your key.", true);
      initFallbackMap();
      return;
    }

    await loadScript(
      `https://maps.googleapis.com/maps/api/js?key=${encodeURIComponent(config.mapsBrowserKey)}&v=weekly&loading=async&callback=initMap`
    );
  } catch (error) {
    setStatus(error.message, true);
    initFallbackMap();
  }
}

function setActiveView(viewName) {
  elements.navItems.forEach(item => {
    item.classList.toggle("active", item.dataset.view === viewName);
  });

  const isScrapper = viewName === "scrapper";
  elements.scrapperView.hidden = !isScrapper;
  elements.scrapperView.classList.toggle("active", isScrapper);
  elements.connectApiView.hidden = isScrapper;
  elements.connectApiView.classList.toggle("active", !isScrapper);
}

async function refreshApiStatus() {
  try {
    const status = await fetchJson("/api/key-status");
    elements.apiCurrentStatus.textContent = status.hasApiKey
      ? "A Google Maps API key is configured."
      : "No API key is connected yet.";
    elements.apiStatusPill.textContent = status.hasApiKey ? "Connected" : "Missing";
    elements.apiStatusPill.className = `pill ${status.hasApiKey ? "success" : "error"}`;
    elements.apiMaskedKey.textContent = status.maskedApiKey || "-";
    elements.apiConnectedDate.textContent = formatConnectedDate(status.connectedAt);
    updateUsageBar(status.callCount ?? 0, status.usageLimit ?? 5000);
    if (status.hasApiKey && !status.connectedAt) {
      elements.apiCurrentStatus.textContent =
        "A key is connected. Test it again to start date and call tracking.";
    }
  } catch (error) {
    elements.apiCurrentStatus.textContent = error.message;
    elements.apiStatusPill.textContent = "Error";
    elements.apiStatusPill.className = "pill error";
    elements.apiMaskedKey.textContent = "-";
    elements.apiConnectedDate.textContent = "-";
    updateUsageBar(0, 5000);
  }
}

function toggleApiKeyVisibility() {
  const isHidden = elements.apiKey.type === "password";
  elements.apiKey.type = isHidden ? "text" : "password";
  elements.toggleApiKey.title = isHidden ? "Hide API key" : "Show API key";
  elements.toggleApiKey.innerHTML = `<i data-lucide="${isHidden ? "eye-off" : "eye"}"></i>`;
  lucide.createIcons();
}

async function testAndSaveApiKey() {
  const apiKey = elements.apiKey.value.trim();
  if (!apiKey) {
    setApiMessage("Enter your Google Maps API key first.", true);
    elements.apiKey.focus();
    return;
  }

  state.apiTesting = true;
  elements.testApiKey.disabled = true;
  setApiMessage("Testing key with Google Places API...");

  try {
    const result = await fetchJson("/api/key/test", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ apiKey })
    });

    elements.apiKey.value = "";
    setApiMessage(
      `${result.message} Reloading map...`,
      false,
      true
    );
    await refreshApiStatus();

    window.setTimeout(() => {
      window.location.reload();
    }, 900);
  } catch (error) {
    setApiMessage(error.message, true);
  } finally {
    state.apiTesting = false;
    elements.testApiKey.disabled = false;
  }
}

function setApiMessage(message, isError = false, isSuccess = false) {
  elements.apiMessage.textContent = message;
  elements.apiMessage.classList.toggle("error", isError);
  elements.apiMessage.classList.toggle("success", isSuccess);
}

function formatConnectedDate(value) {
  if (!value) {
    return "-";
  }

  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return "-";
  }

  return date.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit"
  });
}

function updateUsageBar(callCount, usageLimit) {
  const safeLimit = Math.max(Number(usageLimit) || 5000, 1);
  const safeCount = Math.max(Number(callCount) || 0, 0);
  const percent = Math.min((safeCount / safeLimit) * 100, 100);
  const isFull = safeCount >= safeLimit;

  elements.apiCallCount.textContent = `${safeCount} / ${safeLimit}`;
  elements.apiUsageFill.style.width = `${percent}%`;
  elements.apiUsageFill.classList.toggle("full", isFull);
  elements.apiUsageNote.textContent = isFull
    ? "Usage reference limit reached"
    : `${Math.round(percent)}% used`;
}

window.initMap = function initMap() {
  state.map = new google.maps.Map(document.querySelector("#map"), {
    center: JAPAN_CENTER,
    zoom: 5,
    mapTypeControl: false,
    streetViewControl: false,
    fullscreenControl: true,
    clickableIcons: false
  });
  state.infoWindow = new google.maps.InfoWindow();
  setStatus("Ready. Try a search like pizza in Japan.");
};

function initFallbackMap() {
  document.querySelector("#map").innerHTML =
    '<div class="map-empty"><span>Map needs a Google Maps JavaScript API key.</span></div>';
}

async function search(loadMore) {
  if (state.loading) {
    return;
  }

  const searchPayload = loadMore ? state.lastSearch : buildSearchPayload();
  if (!searchPayload) {
    return;
  }

  if (loadMore && !state.nextPageToken) {
    return;
  }

  const payload = {
    ...searchPayload,
    pageToken: loadMore ? state.nextPageToken : ""
  };

  setLoading(true);
  setStatus(loadMore ? "Loading more places..." : "Searching Google Places...");

  try {
    const data = await fetchJson("/api/search", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });

    const existingIds = new Set(state.places.map(place => place.id));
    const incoming = (data.places || []).filter(place => !existingIds.has(place.id));

    state.places = loadMore ? state.places.concat(incoming) : incoming;
    state.nextPageToken = data.nextPageToken || "";
    state.lastSearch = searchPayload;

    applyFilter();
    renderMarkers();
    setStatus(
      state.nextPageToken
        ? `Loaded ${state.places.length} places. More results are available.`
        : `Loaded ${state.places.length} places. No more pages returned.`
    );
    await refreshApiStatus();
  } catch (error) {
    setStatus(error.message, true);
  } finally {
    setLoading(false);
  }
}

function buildSearchPayload() {
  const query = elements.query.value.trim();
  if (!query) {
    setStatus("Enter a search query.", true);
    elements.query.focus();
    return null;
  }

  return {
    query,
    pageSize: 20,
    languageCode: "en",
    regionCode: "JP",
    includedType: elements.type.value,
    minRating: elements.minRating.value,
    openNow: elements.openNow.checked,
    restrictToJapan: false
  };
}

function applyFilter() {
  const needle = elements.filter.value.trim().toLowerCase();
  state.filteredPlaces = needle
    ? state.places.filter(place =>
        [
          place.name,
          place.address,
          place.phone,
          place.primaryType,
          (place.types || []).join(" ")
        ]
          .join(" ")
          .toLowerCase()
          .includes(needle)
      )
    : [...state.places];

  renderResults();
  updateStats();
}

function renderResults() {
  if (!state.filteredPlaces.length) {
    elements.resultsBody.innerHTML = `<tr class="empty-row"><td colspan="6">${
      state.places.length ? "No visible results match the filter." : "No places loaded yet."
    }</td></tr>`;
    return;
  }

  elements.resultsBody.innerHTML = state.filteredPlaces
    .map((place, index) => {
      const rating = place.rating ? Number(place.rating).toFixed(1) : "-";
      const reviews = place.reviewCount ?? "-";
      const links = [
        place.googleMapsUrl
          ? `<a href="${escapeAttribute(place.googleMapsUrl)}" target="_blank" rel="noreferrer">Map</a>`
          : "",
        place.website
          ? `<a href="${escapeAttribute(place.website)}" target="_blank" rel="noreferrer">Website</a>`
          : ""
      ]
        .filter(Boolean)
        .join("");

      return `
        <tr data-place-index="${index}">
          <td class="name-cell">
            <strong>${escapeHtml(place.name || "Unnamed place")}</strong>
            <span>${escapeHtml(formatType(place.primaryType))}</span>
          </td>
          <td>${rating}</td>
          <td>${reviews}</td>
          <td>${escapeHtml(place.phone || "-")}</td>
          <td>${escapeHtml(place.address || "-")}</td>
          <td><div class="link-list">${links || "-"}</div></td>
        </tr>
      `;
    })
    .join("");

  elements.resultsBody.querySelectorAll("tr[data-place-index]").forEach(row => {
    row.addEventListener("click", () => {
      const place = state.filteredPlaces[Number(row.dataset.placeIndex)];
      focusPlace(place);
    });
  });
}

function renderMarkers() {
  clearMarkers();

  if (!state.map || !window.google) {
    return;
  }

  const bounds = new google.maps.LatLngBounds();
  let markerCount = 0;

  for (const place of state.places) {
    if (!Number.isFinite(place.latitude) || !Number.isFinite(place.longitude)) {
      continue;
    }

    const marker = new google.maps.Marker({
      map: state.map,
      position: { lat: place.latitude, lng: place.longitude },
      title: place.name
    });

    marker.addListener("click", () => focusPlace(place));
    state.markers.push(marker);
    bounds.extend(marker.getPosition());
    markerCount += 1;
  }

  elements.mapEmpty.hidden = markerCount > 0;

  if (markerCount === 1) {
    state.map.setCenter(bounds.getCenter());
    state.map.setZoom(14);
  } else if (markerCount > 1) {
    state.map.fitBounds(bounds, 80);
  }
}

function focusPlace(place) {
  if (!state.map || !window.google || !Number.isFinite(place.latitude) || !Number.isFinite(place.longitude)) {
    return;
  }

  const position = { lat: place.latitude, lng: place.longitude };
  state.map.panTo(position);
  state.map.setZoom(Math.max(state.map.getZoom(), 14));
  state.infoWindow.setContent(`
    <strong>${escapeHtml(place.name || "Unnamed place")}</strong><br>
    ${escapeHtml(place.address || "")}<br>
    ${place.rating ? `Rating ${Number(place.rating).toFixed(1)}` : ""}
  `);
  state.infoWindow.setPosition(position);
  state.infoWindow.open(state.map);
}

function clearResults() {
  state.places = [];
  state.filteredPlaces = [];
  state.nextPageToken = "";
  state.lastSearch = null;
  elements.filter.value = "";
  clearMarkers();
  renderResults();
  updateStats();
  elements.mapEmpty.hidden = false;
  elements.loadMore.disabled = true;
  elements.exportCsv.disabled = true;
  elements.exportJson.disabled = true;
  setStatus("Results cleared.");
}

function clearMarkers() {
  for (const marker of state.markers) {
    marker.setMap(null);
  }
  state.markers = [];
}

function updateStats() {
  elements.statCount.textContent = String(state.filteredPlaces.length);
  const ratings = state.filteredPlaces
    .map(place => Number(place.rating))
    .filter(Number.isFinite);
  elements.statRating.textContent = ratings.length
    ? (ratings.reduce((sum, rating) => sum + rating, 0) / ratings.length).toFixed(1)
    : "-";

  const hasResults = state.places.length > 0;
  elements.exportCsv.disabled = !hasResults;
  elements.exportJson.disabled = !hasResults;
  elements.loadMore.disabled = state.loading || !state.nextPageToken;
}

function exportCsv() {
  const rows = [
    ["Name", "Rating", "Reviews", "Phone", "Address", "Website", "Google Maps URL", "Latitude", "Longitude"],
    ...state.filteredPlaces.map(place => [
      place.name,
      place.rating,
      place.reviewCount,
      place.phone,
      place.address,
      place.website,
      place.googleMapsUrl,
      place.latitude,
      place.longitude
    ])
  ];

  const csv = rows
    .map(row => row.map(value => `"${String(value ?? "").replaceAll('"', '""')}"`).join(","))
    .join("\n");
  downloadFile(csv, "places.csv", "text/csv");
}

function exportJson() {
  downloadFile(JSON.stringify(state.filteredPlaces, null, 2), "places.json", "application/json");
}

function downloadFile(content, filename, type) {
  const blob = new Blob([content], { type });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(url);
}

function setLoading(loading) {
  state.loading = loading;
  elements.form.querySelectorAll("button, input, select").forEach(element => {
    if (element.id !== "load-more") {
      element.disabled = loading;
    }
  });
  updateStats();
}

function setStatus(message, isError = false) {
  elements.status.textContent = message;
  elements.status.classList.toggle("error", isError);
}

async function fetchJson(url, options) {
  const response = await fetch(url, options);
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    throw new Error(data.detail || data.error || `Request failed with ${response.status}`);
  }
  return data;
}

function loadScript(src) {
  return new Promise((resolve, reject) => {
    const script = document.createElement("script");
    script.src = src;
    script.async = true;
    script.defer = true;
    script.onload = resolve;
    script.onerror = () => reject(new Error("Failed to load Google Maps JavaScript API."));
    document.head.appendChild(script);
  });
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function escapeAttribute(value) {
  return escapeHtml(value);
}

function formatType(type) {
  return type ? type.replaceAll("_", " ") : "place";
}
