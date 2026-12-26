"use client";

import { useEffect } from "react";

/**
 * Registers the service worker (public/sw.js). It keeps what it sees pass; what this page had asked for before the worker
 * took it over (the first visit, or the first one with a new version) is told to it, and then the app opens without a
 * network from that visit on.
 */
export function ServiceWorkerRegistration() {
  useEffect(() => {
    if (!("serviceWorker" in navigator) || process.env.NODE_ENV !== "production") return;
    const basePath = process.env.NEXT_PUBLIC_BASE_PATH ?? "";
    const worker = navigator.serviceWorker;
    let observer: PerformanceObserver | undefined;
    const taken = () => {
      const since = performance.now();
      observer?.disconnect();
      observer = new PerformanceObserver((list) => {
        const keep = list.getEntries().filter((entry) => entry.startTime < since).map((entry) => entry.name);
        if (keep.length) worker.controller?.postMessage({ keep });
      });
      observer.observe({ type: "resource", buffered: true });
    };
    worker.addEventListener("controllerchange", taken);
    worker.register(`${basePath}/sw.js`, { scope: `${basePath}/` }).catch(() => undefined);
    return () => {
      worker.removeEventListener("controllerchange", taken);
      observer?.disconnect();
    };
  }, []);
  return null;
}
