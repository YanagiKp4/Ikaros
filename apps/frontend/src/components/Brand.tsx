const WING =
  "M75 39 116 10 105 33 78.5 46.5zM79.5 51 109 39 99 54 78 58.5zM76 63 98 59.5 88 71 70.5 69z";

export default function Brand() {
  return (
    <p className="brand">
      <svg viewBox="2 8 116 66" aria-hidden="true">
        <path d={WING} />
        <path d={WING} transform="matrix(-1 0 0 1 120 0)" />
        <circle className="brand-ring" cx="60" cy="50" r="14" />
        <circle className="brand-core" cx="60" cy="50" r="5.5" />
      </svg>
      Ikaros
    </p>
  );
}
