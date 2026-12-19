/** Geolocation wrapper with optional demo-mode location simulation. */

import { getDemoLocationChoice } from "./state.js";

export function getDevicePosition({ outletLat, outletLon, neighbourLat, neighbourLon } = {}) {
  const demoChoice = getDemoLocationChoice();
  if (demoChoice) {
    if (demoChoice === "exact" && outletLat != null) {
      return Promise.resolve({ lat: outletLat, lon: outletLon, accuracy_m: 12, demo: true });
    }
    if (demoChoice === "neighbour" && neighbourLat != null) {
      return Promise.resolve({ lat: neighbourLat, lon: neighbourLon, accuracy_m: 15, demo: true });
    }
    if (demoChoice === "far" && outletLat != null) {
      // ~0.0058 deg lat ≈ 640 m north
      return Promise.resolve({ lat: outletLat + 0.0058, lon: outletLon, accuracy_m: 18, demo: true });
    }
    if (demoChoice === "denied") {
      return Promise.resolve({ lat: null, lon: null, accuracy_m: null, denied: true, demo: true });
    }
  }

  if (!navigator.geolocation) {
    return Promise.resolve({ lat: null, lon: null, accuracy_m: null, denied: true, demo: false });
  }

  return new Promise((resolve) => {
    navigator.geolocation.getCurrentPosition(
      (pos) =>
        resolve({
          lat: pos.coords.latitude,
          lon: pos.coords.longitude,
          accuracy_m: Math.round(pos.coords.accuracy || 25),
          demo: false,
        }),
      () => resolve({ lat: null, lon: null, accuracy_m: null, denied: true, demo: false }),
      { enableHighAccuracy: true, timeout: 10000, maximumAge: 0 }
    );
  });
}
