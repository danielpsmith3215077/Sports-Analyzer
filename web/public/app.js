/*
 * app.js — PWA bootstrap. Monetization is web-only Paddle checkout.
 */
const APP_URL = window.SPORTS_ANALYZER_APP_URL || "https://sportsanalyzer-web.vercel.app";
const MARKETING_URL =
  window.SPORTS_ANALYZER_MARKETING_URL || "https://sportsanalyzer-web.vercel.app";

function isNative() {
  return !!(window.Capacitor && typeof window.Capacitor.isNativePlatform === "function"
    && window.Capacitor.isNativePlatform());
}

if ("serviceWorker" in navigator && !isNative()) {
  window.addEventListener("load", () => {
    navigator.serviceWorker.register("/service-worker.js").catch(() => {});
  });
}

document.addEventListener("DOMContentLoaded", () => {
  const launch = document.getElementById("launch");
  if (launch) launch.href = APP_URL;
  const subscribe = document.getElementById("subscribe-web");
  if (subscribe) subscribe.href = `${MARKETING_URL}/#subscribe`;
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
