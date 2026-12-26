/** The device asks for less motion (accessibility setting of the system): what only takes from one place to another is shown at once. */
export const calm = () => typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
