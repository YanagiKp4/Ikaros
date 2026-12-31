import { useState } from "react";

import { PC_INSTALLER } from "../../lib/pc";

export default function PcSettings() {
  const [copied, setCopied] = useState(false);
  const address = window.location.origin;

  async function copy() {
    try {
      await navigator.clipboard.writeText(address);
      setCopied(true);
    } catch {
      // Sin permiso para copiar, la dirección sigue a la vista.
      setCopied(false);
    }
  }

  return (
    <section className="settings-group" aria-labelledby="pc-title">
      <div>
        <h2 id="pc-title">Ikaros en tu PC</h2>
        <p className="muted">
          Un programa para Windows que atiende cuando dices “Ikaros”. Abre programas,
          cambia el volumen y busca archivos. Con el modo piloto también mueve el mouse y
          escribe por ti: pídele “abre YouTube y pon música”.
        </p>
      </div>
      <div className="settings-body">
        <p>Al abrirlo por primera vez te pedirá esta dirección:</p>
        <p><code>{address}</code></p>
        <div className="actions">
          <button type="button" onClick={() => void copy()}>
            {copied ? "Copiada" : "Copiar dirección"}
          </button>
          <a href={PC_INSTALLER}>Descargar para Windows</a>
        </div>
      </div>
    </section>
  );
}
