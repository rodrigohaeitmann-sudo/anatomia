import { useEffect, useRef, type KeyboardEvent as ReactKeyboardEvent, type RefObject } from "react";

const CAN_FOCUS = "button:not([disabled]), a[href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex='-1'])";
const inReach = (item: HTMLElement) => item.tabIndex >= 0 && item.getClientRects().length > 0;

/** The key goes to a field that takes text or a value: it is not a shortcut. */
export const typing = (target: EventTarget | null) => target instanceof HTMLElement && (target.isContentEditable || ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName));

/**
 * Keyboard of a window over the page: the focus goes in when it opens and back to where it was when it closes, Tab
 * stays inside and Esc closes it. The box needs `tabIndex={-1}`.
 */
export function useDialog(open: boolean, onClose: () => void): RefObject<HTMLDivElement> {
  const box = useRef<HTMLDivElement>(null);
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    const node = box.current;
    if (!node) return;
    // (a closed window may stay on the page to slide away: nobody walks into it)
    node.inert = !open;
    if (!open) return;
    const before = document.activeElement;
    if (!node.contains(before)) node.focus({ preventScroll: true });
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.stopPropagation();
        close.current();
        return;
      }
      if (event.key !== "Tab") return;
      const items = [...node.querySelectorAll<HTMLElement>(CAN_FOCUS)].filter(inReach);
      const at = document.activeElement;
      const edge = event.shiftKey ? items[0] : items[items.length - 1];
      if (items.length && at !== edge && at !== node) return;
      if (at === node && !event.shiftKey && items.length) return;
      (event.shiftKey ? items[items.length - 1] : items[0])?.focus();
      event.preventDefault();
    };
    node.addEventListener("keydown", onKey);
    return () => {
      node.removeEventListener("keydown", onKey);
      if (before instanceof HTMLElement && before.isConnected) before.focus({ preventScroll: true });
    };
  }, [open]);
  return box;
}

/**
 * A panel beside the model, which does not stop the rest of the page: the focus goes to it when `what` it shows changes,
 * and back to where it was when it closes, so that who uses the keyboard or a screen reader is not left at the top of
 * the page. The panel needs `tabIndex={-1}`.
 */
export function usePanelFocus<T extends HTMLElement>(what: string | null, ref?: RefObject<T>): RefObject<T> {
  const own = useRef<T>(null);
  const panel = ref ?? own;
  const before = useRef<Element | null>(null);
  const last = useRef(what);
  useEffect(() => {
    if (last.current === what) return;
    const was = last.current;
    last.current = what;
    const at = document.activeElement;
    const lost = !at || at === document.body;
    if (what) {
      if (panel.current?.contains(at)) return;
      if (!was) before.current = at;
      panel.current?.focus({ preventScroll: true });
    } else if (lost) {
      const back = before.current;
      (back instanceof HTMLElement && back.isConnected && back !== document.body ? back : panel.current)?.focus({ preventScroll: true });
    }
  }, [what, panel]);
  return panel;
}

/** Arrow keys, Home and End inside a group of radio buttons or tabs: they move the focus and choose. */
export function onGroupKeys(event: ReactKeyboardEvent<HTMLElement>) {
  const items = [...event.currentTarget.querySelectorAll<HTMLElement>("[role='radio']:not([disabled]), [role='tab']:not([disabled])")];
  const at = items.indexOf(document.activeElement as HTMLElement);
  if (at < 0) return;
  const to = {
    ArrowRight: at + 1,
    ArrowDown: at + 1,
    ArrowLeft: at - 1,
    ArrowUp: at - 1,
    Home: 0,
    End: items.length - 1,
  }[event.key];
  if (to === undefined) return;
  const next = items[(to + items.length) % items.length];
  next.focus();
  next.click();
  // (outside the group the arrows go from view to view)
  event.preventDefault();
  event.stopPropagation();
}
