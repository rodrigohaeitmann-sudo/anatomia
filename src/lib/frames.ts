/**
 * The next frame that is drawn: of the page or, while an AR session is on, of the session. (The browser may stop the frames
 * of the page behind the camera, and an animation that waits for them would never end.)
 */
type Waiting = { call: (now: number) => void; drop: () => void };

const waiting = new Map<number, Waiting>();
let session: XRSession | null = null;
let last = 0;

function ask(id: number, call: Waiting["call"]): Waiting["drop"] {
  const run = () => {
    if (waiting.delete(id)) call(performance.now());
  };
  if (session) {
    const own = session;
    const frame = own.requestAnimationFrame(run);
    return () => own.cancelAnimationFrame(frame);
  }
  const frame = requestAnimationFrame(run);
  return () => cancelAnimationFrame(frame);
}

/** As requestAnimationFrame: calls back once, before the next frame. */
export function nextFrame(call: Waiting["call"]) {
  const id = ++last;
  waiting.set(id, { call, drop: ask(id, call) });
  return id;
}

/** As cancelAnimationFrame. */
export function dropFrame(id: number) {
  waiting.get(id)?.drop();
  waiting.delete(id);
}

/** The frames are those of this session from now on (null: of the page again); what waits for one goes on waiting there. */
export function drawnBy(next: XRSession | null) {
  if (session === next) return;
  waiting.forEach((item) => item.drop());
  session = next;
  waiting.forEach((item, id) => (item.drop = ask(id, item.call)));
}
