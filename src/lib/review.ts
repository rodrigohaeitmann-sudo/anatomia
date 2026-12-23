"use client";

import type { Landmark } from "@/lib/modelConfig";
import { createStore, useStore } from "@/lib/store";
import { importedReview, type Finding, type FindingAspect, type FindingState, type Review, type ReviewEntry, type ReviewedView } from "@/lib/reviewFile";

/**
 * Specialist review: the landmarks one by one (card of the landmark) and the packs view by view (tool "Revisão" of the
 * viewer). It stays in this browser; it is exported as JSON, and whoever keeps the model opens that file here, answers
 * each finding and exports it back.
 */
export type { Finding, FindingAspect, FindingState, Review, ReviewEntry, ReviewStatus } from "@/lib/reviewFile";
export { aspectLabel, aspects, findingStateLabel, reviewFile } from "@/lib/reviewFile";

const empty: Review = { by: "", landmarks: {}, views: {}, findings: [] };
const store = createStore<Review>("anatomia.review.v2", empty, () => ({ ...empty, landmarks: JSON.parse(window.localStorage.getItem("anatomia.review.v1") ?? "{}") as Review["landmarks"] }));

export const useReview = () => useStore(store);
export const readReview = () => store.get();

const now = () => new Date().toISOString();
const signed = (by: string) => (by.trim() ? { by: by.trim() } : {});

export const setReviewer = (by: string) => store.set((current) => ({ ...current, by }));

export const reviewLandmark = (id: string, entry: Partial<ReviewEntry> | null) =>
  store.set((current) => {
    const landmarks = { ...current.landmarks };
    if (entry === null) delete landmarks[id];
    else landmarks[id] = { ...(landmarks[id] ?? { status: "confirmado" }), ...entry, ...signed(current.by), at: now() };
    return { ...current, landmarks };
  });

export const viewKey = (packId: string, viewId: string) => `${packId}/${viewId}`;

/** A view was read through; `null` takes it back. */
export const reviewView = (packId: string, viewId: string, seen: true | null) =>
  store.set((current) => {
    const views: Record<string, ReviewedView> = { ...current.views };
    if (seen) views[viewKey(packId, viewId)] = { ...signed(current.by), at: now() };
    else delete views[viewKey(packId, viewId)];
    return { ...current, views };
  });

export type NewFinding = { packId: string; viewId: string; about: FindingAspect; text: string; point: Landmark | null; structure: string | null; breast: string | null; pose: string | null };

export function addFinding(finding: NewFinding) {
  const id = `${Date.now().toString(36)}${Math.random().toString(36).slice(2, 6)}`;
  store.set((current) => ({ ...current, findings: [{ ...finding, id, state: "aberto", ...signed(current.by), at: now() }, ...current.findings] }));
  return id;
}
export const updateFinding = (id: string, patch: Partial<Pick<Finding, "text" | "about" | "point" | "structure">>) =>
  store.set((current) => ({ ...current, findings: current.findings.map((item) => (item.id === id ? { ...item, ...patch, at: now() } : item)) }));
export const answerFinding = (id: string, state: FindingState, answer?: string) =>
  store.set((current) => ({
    ...current,
    findings: current.findings.map((item) => (item.id === id ? { ...item, state, answer: answer?.trim() || undefined, answeredAt: state === "aberto" && !answer?.trim() ? undefined : now() } : item)),
  }));
export const deleteFinding = (id: string) => store.set((current) => ({ ...current, findings: current.findings.filter((item) => item.id !== id) }));

/** Adds a review file to what is here; what was changed last wins. Throws when it is not one of our files. */
export function importReview(text: string) {
  const { review, added } = importedReview(store.get(), text);
  store.set(review);
  return added;
}

export type PackReview = { views: number; seen: number; open: number; closed: number };
/** How far the review of a pack is. */
export function packReview(review: Review, packId: string, viewIds: string[]): PackReview {
  const findings = review.findings.filter((item) => item.packId === packId);
  const open = findings.filter((item) => item.state === "aberto").length;
  return { views: viewIds.length, seen: viewIds.filter((id) => review.views[viewKey(packId, id)]).length, open, closed: findings.length - open };
}

export const reviewTone: Record<ReviewEntry["status"], string> = {
  confirmado: "text-sage-deep",
  ajustado: "text-[#6B4E8E]",
  incorreto: "text-danger",
};
