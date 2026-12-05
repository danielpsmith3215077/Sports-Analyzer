/*
 * app.js
 * PWA bootstrap for Sports Analyzer.
 *
 * Monetization is organization invoicing on the marketing web site — not
 * in-app purchase or Stripe checkout.
 */

// The app's real dashboard host (Streamlit / Vercel). Override at build time.
const APP_URL = window.SPORTS_ANALYZER_APP_URL || "https://sportsanalyzer-web.vercel.app";
const MARKETING_URL =
  window.SPORTS_ANALYZER_MARKETING_URL || "https://sportsanalyzer-web.vercel.app";

function isNative() {
  return !!(window.Capacitor && typeof window.Capacitor.isNativePlatform === "function"
    && window.Capacitor.isNativePlatform());
}

// Register the service worker (web/PWA only).
if ("serviceWorker" in navigator && !isNative()) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/service-worker.js").catch(() => {});
  });
}

document.addEventListener("DOMContentLoaded", () => {
  const launch = document.getElementById("launch");
  if (launch) launch.href = APP_URL;

  const request = document.getElementById("request-invoice");
  if (request) request.href = `${MARKETING_URL}/#enterprise`;

  if (isNative()) {
    const openExternal = (url) => {
      if (window.Capacitor?.Plugins?.Browser) {
        window.Capacitor.Plugins.Browser.open({ url });
      } else {
        window.open(url, "_system");
      }
    };
    document.querySelectorAll("a[href^='http']").forEach((a) => {
      a.addEventListener("click", (e) => {
        e.preventDefault();
        openExternal(a.href);
      });
    });
  }
});
