// The player of the three "How it works" tabs: one clock, the same buttons, and the same scrolling.
import { type ReactNode, useEffect, useRef, useState } from "react";

export const motionOff = () => matchMedia("(prefers-reduced-motion: reduce)").matches;

// In braces, because newer browsers return a promise, and an effect must not.
export const show = (target?: Element | null) => {
  target?.scrollIntoView({ block: "nearest", behavior: motionOff() ? "auto" : "smooth" });
};

/** `times` has the length of each step in milliseconds. */
export function usePlayer(times: number[]) {
  const [{ step, on, frozen, turn }, set] = useState({
    step: 0, // 0 is the first frame, and the one after the last step is the result
    on: false,
    frozen: false, // stopped in the middle of a step
    turn: 0, // a new number starts the movement of a step again
  });
  const [pace, setPace] = useState(1);
  const flow = useRef<HTMLDivElement>(null);
  const ended = step > times.length;
  const ms = times[step - 1] ?? 0;

  const goTo = (step: number, on = false) => set((was) => ({ step, on, frozen: false, turn: was.turn + 1 }));
  const stop = () => set((was) => (was.on ? { ...was, on: false, frozen: true } : was));
  const play = () => {
    if (on) stop();
    else if (step === 0 || ended) goTo(1, true);
    else set((was) => ({ ...was, on: true, frozen: false }));
  };

  // The clock of a step starts again after a pause.
  useEffect(() => {
    if (!on) return;
    const timer = setTimeout(
      () => set((was) => (ended ? { ...was, on: false } : { ...was, step: step + 1, turn: was.turn + 1 })),
      ms * pace,
    );
    return () => clearTimeout(timer);
  }, [on, turn, pace, step, ended, ms]);

  // Nothing plays where nobody sees it.
  useEffect(() => {
    const hide = () => document.hidden && stop();
    document.addEventListener("visibilitychange", hide);
    return () => document.removeEventListener("visibilitychange", hide);
  }, []);

  useEffect(() => {
    if (step) show(flow.current?.querySelector(".box.now"));
  }, [step, turn]);

  return { step, last: times.length, on, frozen, turn, ended, pace, setPace, flow, goTo, stop, play };
}

export type Player = ReturnType<typeof usePlayer>;

export function Speed({ player: { pace, setPace } }: { player: Player }) {
  return (
    <div className="buttons speed" role="group" aria-label="Speed">
      <button type="button" aria-pressed={pace === 2} onClick={() => setPace(2)}>
        Slow
      </button>
      <button type="button" aria-pressed={pace === 1} onClick={() => setPace(1)}>
        Normal
      </button>
    </div>
  );
}

/** The sentence of the step, and the buttons. */
export function Controls({ player, say, children }: { player: Player; say: ReactNode; children?: ReactNode }) {
  const { step, last, on, ended, goTo, play } = player;
  return (
    <div className="player" data-start={step === 0 || undefined} data-ended={ended || undefined}>
      <p className="say" aria-live="polite" aria-atomic="true">
        {step > 0 && <span>{ended ? "Result" : `Step ${step} of ${last}`} </span>}
        {say}
      </p>
      <div className="buttons">
        <button type="button" className="back" aria-disabled={step < 2} onClick={() => step > 1 && goTo(step - 1)}>
          Back
        </button>
        <button type="button" className="main play" onClick={play}>
          <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
            <path d={on ? "M3 2h3.5v12H3zM9.5 2H13v12H9.5z" : "M4 1.5v13L14.5 8z"} />
          </svg>
          {on ? "Pause" : ended ? "Replay" : "Play"}
        </button>
        <button type="button" aria-disabled={ended} onClick={() => !ended && goTo(step + 1)}>
          Next step
        </button>
      </div>
      {children}
    </div>
  );
}
