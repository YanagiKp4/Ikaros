import { useEffect, useRef } from "react";

export type OrbState = "idle" | "listening" | "thinking" | "speaking";

type OrbProps = { state: OrbState; level: () => number };

const POINTS = 420;
const GOLDEN_ANGLE = Math.PI * (3 - Math.sqrt(5));
const SPIN = { idle: 0.15, listening: 0.3, thinking: 1.4, speaking: 0.4 };

// Puntos repartidos por igual sobre una esfera.
const sphere = Array.from({ length: POINTS }, (_, index) => {
  const y = 1 - (2 * (index + 0.5)) / POINTS;
  const radius = Math.sqrt(1 - y * y);
  const angle = index * GOLDEN_ANGLE;
  return { x: Math.cos(angle) * radius, y, z: Math.sin(angle) * radius };
});

// Cuánto se agita la esfera, de 0 a 1.
function energyOf(state: OrbState, level: number, time: number): number {
  if (state === "listening") {
    return Math.min(1, level * 9);
  }
  if (state === "speaking") {
    // El navegador no deja medir su propia voz: el ritmo es solo un adorno.
    return 0.35 + 0.25 * Math.sin(time * 9) * Math.sin(time * 3.7);
  }
  return state === "thinking" ? 0.2 : 0.04;
}

export default function Orb({ state, level }: OrbProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const latest = useRef({ state, level });
  latest.current = { state, level };

  useEffect(() => {
    const canvas = canvasRef.current;
    const context = canvas?.getContext("2d");
    if (!canvas || !context) {
      return;
    }

    const still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const colors = getComputedStyle(canvas);
    const wax = colors.getPropertyValue("--wax");
    const bright = colors.getPropertyValue("--wax-bright");
    const size = canvas.clientWidth * Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = size;
    canvas.height = size;
    let energy = 0;
    let turn = 0;
    let before = performance.now();
    let frame = 0;

    function draw(now: number) {
      if (!context) {
        return;
      }
      const { state: current, level: measure } = latest.current;
      const time = still ? 0 : now / 1000;
      const elapsed = Math.min((now - before) / 1000, 0.1);
      before = now;
      energy += (energyOf(current, measure(), time) - energy) * 0.18;
      turn += still ? 0 : elapsed * SPIN[current];

      const center = size / 2;
      const base = size * (0.3 + energy * 0.06);
      context.clearRect(0, 0, size, size);
      const glow = context.createRadialGradient(
        center, center, 0, center, center, size / 2,
      );
      glow.addColorStop(0, wax);
      glow.addColorStop(1, "transparent");
      context.globalAlpha = 0.12 + energy * 0.3;
      context.fillStyle = glow;
      context.fillRect(0, 0, size, size);

      context.fillStyle = current === "idle" ? wax : bright;
      for (const point of sphere) {
        const x = point.x * Math.cos(turn) + point.z * Math.sin(turn);
        const z = point.z * Math.cos(turn) - point.x * Math.sin(turn);
        const wave = Math.sin(point.y * 5 + x * 4 + time * 5) * energy * 0.22;
        const reach = base * (1 + wave) * (1 + z * 0.12);
        const near = (z + 1) / 2;
        context.globalAlpha = 0.18 + near * 0.8;
        context.beginPath();
        context.arc(
          center + x * reach,
          center + point.y * reach,
          size * (0.003 + near * 0.0055),
          0,
          2 * Math.PI,
        );
        context.fill();
      }
      frame = requestAnimationFrame(draw);
    }

    frame = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(frame);
  }, []);

  return <canvas ref={canvasRef} aria-hidden="true" />;
}
