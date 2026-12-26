import { useState, useRef, useEffect } from "react";
export function useSimulation(rate: number, paused: boolean) {
  const time = useRef(0),
    start = useRef(0);
  const [clock, setClock] = useState({ now: 0, elapsed: 0 });
  useEffect(() => {
    if (!start.current) start.current = Date.now();
    let prev = performance.now(),
      frame = 0,
      last = -1;
    function tick(t: number) {
      if (!paused) time.current += (Math.max(0, t - prev) * rate) / 1000;
      prev = t;
      if (Math.floor(time.current) !== last) {
        last = Math.floor(time.current);
        setClock({
          now: start.current + time.current * 1000,
          elapsed: time.current,
        });
      }
      if (!paused) frame = requestAnimationFrame(tick);
    }
    tick(prev);
    return () => cancelAnimationFrame(frame);
  }, [rate, paused]);
  return { time, ...clock };
}
