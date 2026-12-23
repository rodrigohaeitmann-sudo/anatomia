import type { PackView } from "@/data/packs";
import { stepFramesOf } from "@/lib/mammaplastySteps";

/** What is on the model in a step-by-step sequence: it changes in every frame of an animation. */
export type StepMoment = {
  /** technique whose pieces are on the model; null while they are not */
  technique: string | null;
  /** key frame shown; a fraction lies between two */
  level: number;
  /** the tissue is moving by itself, or about to */
  moving: boolean;
};

/** What may be asked of the viewer: it registers itself. */
export type StepRemote = {
  /** puts a level on at once and stops what was moving; `from` and `to` are the stages it lies between */
  seek: (level: number, from: number, to: number) => void;
  /** the finger is off the timeline: the labels come back if a stage was reached */
  settle: () => void;
  /** stops where it is, and the camera may be turned */
  pause: () => void;
  /** brings the camera back, and goes on to the stage of the view if it stopped before it */
  resume: () => void;
  /** plays the step of the view again */
  replay: () => void;
};

/**
 * Player of the step-by-step sequences, between the viewer that moves the tissue and the timeline that shows and commands
 * it. It lives outside React's state: only what reads it is drawn again while the tissue moves.
 */
export class StepPlayer {
  moment: StepMoment = { technique: null, level: 0, moving: false };
  remote: StepRemote | null = null;
  private listeners = new Set<() => void>();

  subscribe = (listener: () => void) => {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  };

  now = () => this.moment;

  tell(next: Partial<StepMoment>) {
    const moment = { ...this.moment, ...next };
    if (moment.technique === this.moment.technique && moment.level === this.moment.level && moment.moving === this.moment.moving) return;
    this.moment = moment;
    this.listeners.forEach((listener) => listener());
  }
}

/** A stop of the sequence: the first view of the pack that shows its key frame. */
export type StepStage = { index: number; frame: number; title: string };

/** share of a step taken by an in-between key frame ("transposicao:1"), which only shapes the way to the next stage */
const BETWEEN = 0.5;
export const frameWeight = (id: string) => (id.includes(":") ? BETWEEN : 1);

/** The line of time of a technique: its stages in order, and where every key frame lies on it (0 to 1). */
export class StepTrack {
  readonly technique: string;
  readonly stages: StepStage[] = [];
  /** time of every key frame */
  private readonly times: number[];
  /** stages reached at once: the way to them shows nothing */
  private readonly instant = new Set<number>();

  constructor(technique: string, views: PackView[]) {
    this.technique = technique;
    views.forEach((view, index) => {
      const step = view.surgery;
      if (!step || step.technique !== technique || this.stages.some((stage) => stage.frame === step.frame)) return;
      this.stages.push({ index, frame: step.frame, title: view.title });
      if (step.instant) this.instant.add(step.frame);
    });
    this.stages.sort((a, b) => a.frame - b.frame);
    let sum = 0;
    const sums = stepFramesOf(technique).map((frame, k) => (sum += k ? frameWeight(frame.id) : 0));
    this.times = sums.map((time) => time / (sum || 1));
  }

  timeOf(level: number) {
    const k = Math.max(0, Math.min(this.times.length - 1, Math.floor(level)));
    const next = this.times[k + 1] ?? this.times[k];
    return this.times[k] + (next - this.times[k]) * (level - k);
  }

  levelAt(time: number) {
    const last = this.times.length - 1;
    if (time >= 1) return last;
    let k = 0;
    while (k < last - 1 && this.times[k + 1] <= time) k++;
    const level = k + (Math.max(0, time) - this.times[k]) / (this.times[k + 1] - this.times[k] || 1);
    // (between a stage and one reached at once there is nothing to see)
    const to = this.stageAt(level);
    return this.instant.has(to.frame) ? (this.timeOf(to.frame) + this.timeOf(this.before(to).frame) < 2 * time ? to.frame : this.before(to).frame) : level;
  }

  /** the stage a level belongs to: the one it is on the way to, or has reached */
  stageAt(level: number) {
    return this.stages.find((stage) => stage.frame >= level - 1e-6) ?? this.stages[this.stages.length - 1];
  }

  before(stage: StepStage) {
    return this.stages[Math.max(0, this.stages.indexOf(stage) - 1)];
  }

  after(stage: StepStage) {
    return this.stages[Math.min(this.stages.length - 1, this.stages.indexOf(stage) + 1)];
  }
}
