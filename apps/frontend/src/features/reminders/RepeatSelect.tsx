import { repeatLabels, type ReminderRepeat } from "../../api/models";

export type RepeatValue = ReminderRepeat | "";

// Con la zona horaria, el aviso conserva la hora local de cada día.
export function repeatFields(repeat: RepeatValue) {
  return repeat
    ? {
        repeat,
        time_zone: Intl.DateTimeFormat().resolvedOptions().timeZone,
      }
    : { repeat: null };
}

type RepeatSelectProps = {
  value: RepeatValue;
  onChange: (value: RepeatValue) => void;
  "aria-label"?: string;
};

export default function RepeatSelect({
  value,
  onChange,
  ...rest
}: RepeatSelectProps) {
  return (
    <select
      {...rest}
      value={value}
      onChange={(event) => onChange(event.target.value as RepeatValue)}
    >
      <option value="">No se repite</option>
      {Object.entries(repeatLabels).map(([repeat, label]) => (
        <option key={repeat} value={repeat}>{label}</option>
      ))}
    </select>
  );
}
