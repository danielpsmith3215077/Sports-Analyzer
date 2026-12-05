"use client";

import { useState } from "react";
import { apiUrl, SITE_URL } from "@/lib/api";
import { isNativeApp, openExternal } from "@/lib/openExternal";

type Plan = "individual" | "enterprise";

type PaddleCheckoutConfig = {
  configured: boolean;
  environment: "sandbox" | "production";
  client_token: string | null;
  price_id_individual: string | null;
  price_id_enterprise: string | null;
};

declare global {
  interface Window {
    Paddle?: {
      Environment: { set: (env: "sandbox" | "production") => void };
      Initialize: (opts: { token: string }) => void;
      Checkout: { open: (opts: Record<string, unknown>) => void };
    };
  }
}

let paddleScriptPromise: Promise<void> | null = null;

function loadPaddleScript(): Promise<void> {
  if (typeof window === "undefined") {
    return Promise.reject(new Error("Paddle.js requires a browser"));
  }
  if (window.Paddle) return Promise.resolve();
  if (paddleScriptPromise) return paddleScriptPromise;
  paddleScriptPromise = new Promise((resolve, reject) => {
    const existing = document.querySelector<HTMLScriptElement>(
      'script[src="https://cdn.paddle.com/paddle/v2/paddle.js"]',
    );
    if (existing) {
      existing.addEventListener("load", () => resolve());
      existing.addEventListener("error", () =>
        reject(new Error("Failed to load Paddle.js")),
      );
      if (window.Paddle) resolve();
      return;
    }
    const script = document.createElement("script");
    script.src = "https://cdn.paddle.com/paddle/v2/paddle.js";
    script.async = true;
    script.onload = () => resolve();
    script.onerror = () => reject(new Error("Failed to load Paddle.js"));
    document.head.appendChild(script);
  });
  return paddleScriptPromise;
}

function priceIdFromEnv(plan: Plan): string {
  return plan === "enterprise"
    ? process.env.NEXT_PUBLIC_PADDLE_PRICE_ID_ENTERPRISE?.trim() || ""
    : process.env.NEXT_PUBLIC_PADDLE_PRICE_ID_INDIVIDUAL?.trim() || "";
}

function clientTokenFromEnv(): string {
  return process.env.NEXT_PUBLIC_PADDLE_CLIENT_TOKEN?.trim() || "";
}

function environmentFromEnv(): "sandbox" | "production" {
  const raw = (process.env.NEXT_PUBLIC_PADDLE_ENVIRONMENT || "sandbox").toLowerCase();
  return raw === "production" || raw === "live" ? "production" : "sandbox";
}

export default function CheckoutButton({
  plan,
  label,
  className = "sa-btn sa-btn-primary",
}: {
  plan: Plan;
  label: string;
  className?: string;
}) {
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const startCheckout = async () => {
    setLoading(true);
    setError(null);
    try {
      const native = await isNativeApp();
      const origin = native ? SITE_URL : window.location.origin;
      const successUrl = `${origin}/?checkout=success`;
      const cancelUrl = `${origin}/?checkout=cancel`;

      if (!native) {
        const overlayOk = await tryPaddleOverlay(plan, successUrl);
        if (overlayOk) {
          setLoading(false);
          return;
        }
      }

      const res = await fetch(apiUrl(`/checkout/${plan}`), {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ success_url: successUrl, cancel_url: cancelUrl }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || !data.checkout_url) {
        const detail =
          typeof data.detail === "string"
            ? data.detail
            : `Checkout unavailable (HTTP ${res.status})`;
        throw new Error(detail);
      }
      await openExternal(data.checkout_url, { replace: true });
      if (native) setLoading(false);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Checkout failed. Please try again.");
      setLoading(false);
    }
  };

  return (
    <div className="flex flex-col gap-2">
      <button
        type="button"
        onClick={startCheckout}
        disabled={loading}
        className={`disabled:cursor-not-allowed disabled:opacity-60 ${className}`}
      >
        {loading ? "Opening secure checkout…" : label}
      </button>
      {error && <p className="text-xs text-[var(--danger)]">{error}</p>}
    </div>
  );
}

async function tryPaddleOverlay(plan: Plan, successUrl: string): Promise<boolean> {
  let token = clientTokenFromEnv();
  let priceId = priceIdFromEnv(plan);
  let environment = environmentFromEnv();
  if (!token || !priceId) {
    try {
      const res = await fetch(apiUrl("/checkout/config"), { cache: "no-store" });
      if (res.ok) {
        const cfg = (await res.json()) as PaddleCheckoutConfig;
        token = token || cfg.client_token || "";
        environment = cfg.environment || environment;
        priceId =
          priceId ||
          (plan === "enterprise" ? cfg.price_id_enterprise : cfg.price_id_individual) ||
          "";
      }
    } catch {
      /* hosted fallback */
    }
  }
  if (!token || !priceId) return false;
  await loadPaddleScript();
  if (!window.Paddle) return false;
  if (environment === "sandbox") window.Paddle.Environment.set("sandbox");
  window.Paddle.Initialize({ token });
  window.Paddle.Checkout.open({
    settings: { displayMode: "overlay", theme: "dark", successUrl },
    items: [{ priceId, quantity: 1 }],
    customData: { plan_type: plan },
  });
  return true;
}
