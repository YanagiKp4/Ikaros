/** El dibujo de Ikaros: un reactor de anillos de luz con alas de energía. */
export type ReactorState =
  | "home"
  | "off"
  | "idle"
  | "listening"
  | "thinking"
  | "speaking";

/** Cómo está el dibujo ahora mismo. Se acerca poco a poco a la postura del estado. */
export type Motion = { open: number; heat: number; turn: number; time: number };

/** El anillo de 24 horas: la hora actual y las de los recordatorios. */
export type Day = { now: number; marks: number[] };

type Pose = { open: number; heat: number; spin: number };

const TAU = Math.PI * 2;
const FEATHERS = [15, 12, 9];
const LAYER_LENGTH = [1, 0.62, 0.34];

// open: cuánto se abren las alas. heat: cuánta luz hay. spin: giro de los anillos.
const POSES: Record<ReactorState, Pose> = {
  home: { open: 0.92, heat: 0.5, spin: 0.12 },
  off: { open: 0.12, heat: 0.1, spin: 0 },
  idle: { open: 0.5, heat: 0.35, spin: 0.15 },
  listening: { open: 1, heat: 0.45, spin: 0.35 },
  thinking: { open: 0.12, heat: 0.6, spin: 1.7 },
  speaking: { open: 0.8, heat: 0.9, spin: 0.4 },
};

function mix(from: number, to: number, amount: number): number {
  return from + (to - from) * amount;
}

export function startMotion(state: ReactorState): Motion {
  return { open: POSES[state].open, heat: POSES[state].heat, turn: 0.3, time: 0 };
}

/** Con `still` (menos movimiento) solo cambia la postura, sin animarla. */
export function advance(
  motion: Motion,
  state: ReactorState,
  level: number,
  elapsed: number,
  still: boolean,
): void {
  const pose = POSES[state];
  let { open, heat } = pose;
  if (state === "listening") {
    heat += Math.min(1, level * 9) * 0.55;
  }
  if (still) {
    Object.assign(motion, { open, heat, time: 0 });
    return;
  }

  motion.time += elapsed;
  const { time } = motion;
  if (state === "speaking") {
    // El navegador no deja medir su propia voz: el ritmo es solo un adorno.
    open += 0.16 * Math.sin(time * 5) * Math.sin(time * 1.7);
    heat += 0.25 * Math.sin(time * 9) * Math.sin(time * 3.7);
  }
  if (state === "idle" || state === "home") {
    open += 0.05 * Math.sin(time * 1.1);
  }
  const pace = Math.min(1, elapsed * 6);
  motion.open = mix(motion.open, open, pace);
  motion.heat = mix(motion.heat, heat, pace);
  motion.turn += elapsed * pose.spin;
}

// Una pluma del ala derecha, medida en radios del reactor.
// `along` va de 0, junto al cuerpo, a 1, en la punta del ala.
function feather(along: number, open: number, layer: number) {
  const elbow = { x: mix(1, 1.35, open), y: mix(-0.9, -1, open) };
  const wrist = { x: mix(1.35, 2.15, open), y: mix(-0.75, -0.85, open) };
  const back = 1 - along;
  const folded = mix(1.75, 1.25, along);
  const spread = mix(1.45, -0.62, along ** 1.25);
  return {
    x: back * back * 0.95 + 2 * back * along * elbow.x + along * along * wrist.x,
    y: back * back * 0.12 + 2 * back * along * elbow.y + along * along * wrist.y,
    angle: mix(folded, spread, open),
    length: mix(0.95, 2.15, along ** 0.8) * LAYER_LENGTH[layer] * mix(0.86, 1, open),
  };
}

function glow(
  context: CanvasRenderingContext2D,
  radius: number,
  color: string,
  strength: number,
): void {
  const light = context.createRadialGradient(0, 0, 0, 0, 0, radius);
  light.addColorStop(0, `rgb(${color} / ${strength})`);
  light.addColorStop(0.35, `rgb(${color} / ${strength * 0.35})`);
  light.addColorStop(1, `rgb(${color} / 0)`);
  context.fillStyle = light;
  context.fillRect(-radius, -radius, 2 * radius, 2 * radius);
}

function drawWing(
  context: CanvasRenderingContext2D,
  unit: number,
  { open, heat, time }: Motion,
  thinking: boolean,
): void {
  FEATHERS.forEach((count, layer) => {
    const width = unit * (0.085 - layer * 0.012);
    for (let index = 0; index < count; index += 1) {
      const { x, y, angle, length } = feather(index / (count - 1), open, layer);
      const reach = length * unit;
      // Una onda de luz recorre las plumas; al pensar va más rápido.
      const wave =
        0.5 + 0.5 * Math.sin(time * (thinking ? 6 : 2.2) - index * 0.55 - layer);

      context.save();
      context.translate(x * unit, y * unit);
      context.rotate(angle);
      context.beginPath();
      context.moveTo(0, 0);
      context.bezierCurveTo(
        reach * 0.3, -width * 1.5, reach * 0.75, -width * 1.7, reach, -width * 1.2,
      );
      context.bezierCurveTo(reach * 0.8, width * 0.7, reach * 0.35, width * 1.1, 0, 0);
      const fill = context.createLinearGradient(0, 0, reach, 0);
      fill.addColorStop(0, `rgb(180 240 255 / ${0.42 + 0.2 * heat})`);
      fill.addColorStop(0.5, `rgb(50 170 255 / ${0.13 + 0.14 * wave * heat})`);
      fill.addColorStop(1, "rgb(30 110 255 / 0.03)");
      context.fillStyle = fill;
      context.fill();
      context.lineWidth = Math.max(0.7, unit * 0.011);
      context.strokeStyle = `rgb(130 225 255 / ${0.4 + 0.4 * wave * heat})`;
      context.stroke();
      context.fillStyle = `rgb(225 250 255 / ${0.35 + 0.6 * wave})`;
      context.beginPath();
      context.arc(reach, -width * 1.2, Math.max(0.8, unit * 0.017), 0, TAU);
      context.fill();
      context.restore();
    }
  });
}

/** Dibuja el reactor centrado en un espacio de `width` por `height`. */
export function drawReactor(
  context: CanvasRenderingContext2D,
  width: number,
  height: number,
  motion: Motion,
  thinking: boolean,
  day?: Day,
): void {
  const unit = Math.min(width / 9, height / 4.7);
  const middle = 0.6;
  const { heat, turn, time } = motion;

  function ring(radius: number, thick: number, from: number, to: number, color: string) {
    context.beginPath();
    context.arc(0, 0, radius * unit, from, to);
    context.lineWidth = thick * unit;
    context.strokeStyle = color;
    context.stroke();
  }

  context.save();
  context.translate(width / 2, height * middle);
  context.globalCompositeOperation = "lighter";
  glow(context, Math.min(unit * 3.4, height * (1 - middle)), "40 170 255", 0.2 + heat * 0.18);
  for (const side of [-1, 1]) {
    context.save();
    context.scale(side, 1);
    context.translate(unit * 0.28, 0);
    drawWing(context, unit, motion, thinking);
    context.restore();
  }

  // El disco tapa el nacimiento de las alas para que el reactor se lea limpio.
  context.globalCompositeOperation = "source-over";
  context.fillStyle = "rgb(3 12 22 / 0.9)";
  context.beginPath();
  context.arc(0, 0, unit * 1.2, 0, TAU);
  context.fill();
  context.globalCompositeOperation = "lighter";

  if (day) {
    // La medianoche queda abajo y el mediodía arriba, como el sol.
    const angleOf = (hour: number) => (hour / 24) * TAU + Math.PI / 2;
    for (let quarter = 0; quarter < 96; quarter += 1) {
      const angle = angleOf(quarter / 4);
      const main = quarter % 24 === 0;
      ring(
        main ? 1.13 : 1.15, main ? 0.11 : 0.05, angle - 0.006, angle + 0.006,
        quarter / 4 < day.now ? "rgb(150 230 255 / 0.95)" : "rgb(110 180 220 / 0.45)",
      );
    }
    ring(1.06, 0.025, angleOf(0), angleOf(day.now), "rgb(120 225 255 / 0.95)");
    context.fillStyle = "#ffc56b";
    for (const hour of day.marks) {
      const angle = angleOf(hour);
      context.beginPath();
      context.arc(
        Math.cos(angle) * unit * 1.15, Math.sin(angle) * unit * 1.15, unit * 0.055, 0, TAU,
      );
      context.fill();
    }
  } else {
    for (let index = 0; index < 72; index += 1) {
      const angle = (index / 72) * TAU - turn * 0.3;
      const main = index % 6 === 0;
      ring(
        1.12, main ? 0.11 : 0.05, angle - 0.008, angle + 0.008,
        `rgb(120 215 255 / ${main ? 0.85 : 0.4})`,
      );
    }
  }

  for (let index = 0; index < 3; index += 1) {
    const from = turn + (index * TAU) / 3;
    ring(0.94, 0.05, from, from + 1.5, `rgb(70 190 255 / ${0.55 + 0.4 * heat})`);
  }
  ring(0.83, 0.012, 0, TAU, "rgb(120 215 255 / 0.5)");
  for (let index = 0; index < 10; index += 1) {
    const from = -turn * 0.6 + (index * TAU) / 10;
    const pulse = 0.5 + 0.5 * Math.sin(time * 4 + index * 1.9);
    ring(
      0.69, 0.15, from + 0.07, from + TAU / 10 - 0.07,
      `rgb(90 205 255 / ${0.28 + 0.5 * heat * pulse})`,
    );
  }
  ring(0.52, 0.02, 0, TAU, "rgb(190 240 255 / 0.9)");

  if (day) {
    // El centro queda oscuro: encima va la hora.
    glow(context, unit * 0.62, "60 170 255", 0.35);
  } else {
    glow(context, unit * (0.62 + heat * 0.15), "190 240 255", 0.75 + 0.25 * heat);
    context.fillStyle = "#f2fcff";
    context.beginPath();
    context.arc(0, 0, unit * (0.15 + 0.07 * heat), 0, TAU);
    context.fill();
  }
  context.restore();
}
