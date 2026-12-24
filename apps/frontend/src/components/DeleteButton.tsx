import { useState } from "react";

type DeleteButtonProps = {
  question: string;
  disabled: boolean;
  onConfirm: () => void;
};

export default function DeleteButton({
  question,
  disabled,
  onConfirm,
}: DeleteButtonProps) {
  const [asking, setAsking] = useState(false);

  if (!asking) {
    return (
      <button
        type="button"
        className="button-quiet"
        disabled={disabled}
        onClick={() => setAsking(true)}
      >
        Borrar
      </button>
    );
  }

  return (
    <span className="confirm" role="group" aria-label={question}>
      <span>{question}</span>
      <button
        type="button"
        className="button-danger"
        disabled={disabled}
        onClick={() => {
          setAsking(false);
          onConfirm();
        }}
      >
        Sí, borrar
      </button>
      <button
        type="button"
        className="button-quiet"
        autoFocus
        onClick={() => setAsking(false)}
      >
        No
      </button>
    </span>
  );
}
