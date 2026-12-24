import { useEffect, useState } from "react";

type DayMark = { id: string; title: string; at: Date };

type DayArcProps = { marks?: DayMark[] };

const HOURS = [0, 6, 12, 18, 24];

// La altura sigue al sol: mínima a medianoche, máxima a mediodía.
function heightAt(hour: number): number {
  return 50 + 30 * Math.cos((hour / 24) * 2 * Math.PI);
}

function pathBetween(from: number, to: number): string {
  const points: string[] = [];
  for (let hour = from; hour < to; hour += 0.25) {
    points.push(`${(hour / 24) * 100} ${heightAt(hour)}`);
  }
  points.push(`${(to / 24) * 100} ${heightAt(to)}`);

  return `M${points.join("L")}`;
}

function hourOf(date: Date): number {
  return date.getHours() + date.getMinutes() / 60;
}

function formatHour(date: Date): string {
  return new Intl.DateTimeFormat("es-ES", { timeStyle: "short" }).format(date);
}

function position(hour: number) {
  return { left: `${(hour / 24) * 100}%`, top: `${heightAt(hour)}%` };
}

// Las etiquetas van hacia el lado libre de la curva para no cruzarla.
function sunLabelShift(hour: number) {
  if (hour >= 3 && hour < 9) {
    return { transform: "translateX(-100%)" };
  }
  if (hour >= 15 && hour < 21) {
    return { transform: "translateX(0)" };
  }
  return { transform: `translateX(-${(hour / 24) * 100}%)` };
}

function markLabelShift(hour: number) {
  return { transform: `translateX(${hour < 12 ? 0 : -100}%)` };
}

export default function DayArc({ marks = [] }: DayArcProps) {
  const [now, setNow] = useState(() => new Date());

  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 30_000);
    return () => window.clearInterval(timer);
  }, []);

  const currentHour = hourOf(now);
  const isDay = currentHour >= 6 && currentHour < 18;
  const summary = marks
    .map((mark) => `${mark.title} a las ${formatHour(mark.at)}`)
    .join(", ");

  return (
    <figure
      className="day-arc"
      role="img"
      aria-label={`Son las ${formatHour(now)}. ${
        summary ? `Hoy: ${summary}.` : ""
      }`}
    >
      <div className="day-arc-sky">
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
          <path className="day-arc-path" d={pathBetween(0, 24)} />
          <path className="day-arc-flown" d={pathBetween(0, currentHour)} />
        </svg>

        {marks.map((mark, index) => {
          const hour = hourOf(mark.at);
          return (
            <div key={mark.id} className="day-arc-mark" style={position(hour)}>
              {index === 0 && (
                <span className="day-arc-label is-below" style={markLabelShift(hour)}>
                  {formatHour(mark.at)} {mark.title}
                </span>
              )}
            </div>
          );
        })}

        <div
          className={isDay ? "day-arc-sun" : "day-arc-sun is-night"}
          style={position(currentHour)}
        >
          <span className="day-arc-label" style={sunLabelShift(currentHour)}>
            {formatHour(now)}
          </span>
        </div>
      </div>
      <div className="day-arc-hours" aria-hidden="true">
        {HOURS.map((hour) => (
          <span key={hour} style={{ left: `${(hour / 24) * 100}%` }}>
            {hour}:00
          </span>
        ))}
      </div>
    </figure>
  );
}
