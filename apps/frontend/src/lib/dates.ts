export function formatDate(value: string | null): string | null {
  if (!value) {
    return null;
  }

  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return "Fecha no disponible";
  }

  return new Intl.DateTimeFormat("es-ES", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

export function formatTime(value: string): string {
  return new Intl.DateTimeFormat("es-ES", { timeStyle: "short" }).format(
    new Date(value),
  );
}

export function formatDay(value: Date): string {
  const text = new Intl.DateTimeFormat("es-ES", {
    weekday: "long",
    day: "numeric",
    month: "long",
  }).format(value);

  return text.charAt(0).toUpperCase() + text.slice(1);
}

export function isSameDay(left: Date, right: Date): boolean {
  return left.toDateString() === right.toDateString();
}

export function formatAgendaDay(value: string): string {
  const date = new Date(value);
  const today = new Date();
  const tomorrow = new Date(today);
  tomorrow.setDate(today.getDate() + 1);

  if (isSameDay(date, today)) {
    return "Hoy";
  }
  if (isSameDay(date, tomorrow)) {
    return "Mañana";
  }

  return new Intl.DateTimeFormat("es-ES", {
    day: "numeric",
    month: "short",
    ...(date.getFullYear() === today.getFullYear() ? {} : { year: "numeric" }),
  }).format(date);
}

export function describeDueDate(value: string | null): { text: string; late: boolean } {
  const text = formatDate(value);
  if (!value || !text) {
    return { text: "Sin fecha de vencimiento", late: false };
  }

  const late = new Date(value).getTime() < Date.now();
  return { text: `${late ? "Venció el" : "Vence el"} ${text}`, late };
}

// Valor para un campo datetime-local, en la hora local del navegador.
export function toLocalInput(value: string | Date | null): string {
  if (!value) {
    return "";
  }

  const date = new Date(value);
  const local = new Date(date.getTime() - date.getTimezoneOffset() * 60_000);
  return local.toISOString().slice(0, 16);
}

// El campo da la hora local sin zona; la API exige una zona horaria.
export function fromLocalInput(value: string): string {
  return new Date(value).toISOString();
}
