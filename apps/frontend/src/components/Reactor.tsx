import { useEffect, useRef } from "react";

import {
  advance,
  drawReactor,
  startMotion,
  type Day,
  type ReactorState,
} from "../lib/reactor";

type ReactorProps = { state: ReactorState; level?: () => number; day?: Day };

export default function Reactor({ state, level, day }: ReactorProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const latest = useRef({ state, level, day });
  latest.current = { state, level, day };

  useEffect(() => {
    const canvas = canvasRef.current;
    const context = canvas?.getContext("2d");
    if (!canvas || !context) {
      return;
    }

    const still = window.matchMedia("(prefers-reduced-motion: reduce)");
    const motion = startMotion(latest.current.state);
    let before = performance.now();
    let frame = 0;

    function draw(now: number) {
      if (!canvas || !context) {
        return;
      }
      const { state: current, level: measure, day: today } = latest.current;
      advance(
        motion, current, measure?.() ?? 0, Math.min((now - before) / 1000, 0.1), still.matches,
      );
      before = now;

      const density = Math.min(window.devicePixelRatio || 1, 2);
      const width = Math.round(canvas.clientWidth * density);
      const height = Math.round(canvas.clientHeight * density);
      if (canvas.width !== width || canvas.height !== height) {
        canvas.width = width;
        canvas.height = height;
      }
      context.setTransform(density, 0, 0, density, 0, 0);
      context.clearRect(0, 0, canvas.clientWidth, canvas.clientHeight);
      drawReactor(
        context, canvas.clientWidth, canvas.clientHeight, motion, current === "thinking", today,
      );
      frame = requestAnimationFrame(draw);
    }

    frame = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(frame);
  }, []);

  return <canvas ref={canvasRef} className="reactor" aria-hidden="true" />;
}
