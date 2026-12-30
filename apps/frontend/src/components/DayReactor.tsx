import { useEffect, useState } from "react";

import Reactor from "./Reactor";

type DayMark = { id: string; title: string; at: Date };

type DayReactorProps = { marks?: DayMark[] };

function hourOf(date: Date): number {
  return date.getHours() + date.getMinutes() / 60;
}

function formatHour(date: Date): string {
  return new Intl.DateTimeFormat("es-ES", { timeStyle: "short" }).format(date);
}

/** El reactor como reloj de 24 horas, con los recordatorios de hoy en su anillo. */
export default function DayReactor({ marks = [] }: DayReactorProps) {
  const [now, setNow] = useState(() => new Date());

  useEffect(() => {
    const timer = window.setInterval(() => setNow(new Date()), 30_000);
    return () => window.clearInterval(timer);
  }, []);

  const summary = marks
    .map((mark) => `${mark.title} a las ${formatHour(mark.at)}`)
    .join(", ");

  return (
    <figure
      className="day-reactor"
      role="img"
      aria-label={`Son las ${formatHour(now)}. ${
        summary ? `Hoy: ${summary}.` : ""
      }`}
    >
      <Reactor
        state="home"
        day={{ now: hourOf(now), marks: marks.map((mark) => hourOf(mark.at)) }}
      />
      <span className="day-reactor-time">{formatHour(now)}</span>
    </figure>
  );
}
