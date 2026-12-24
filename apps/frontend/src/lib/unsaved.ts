import { useEffect } from "react";

let unsaved = false;

// Mientras `dirty` sea cierto, avisa antes de cerrar o recargar la página.
export function useUnsavedChanges(dirty: boolean): void {
  useEffect(() => {
    if (!dirty) {
      return;
    }

    function warn(event: BeforeUnloadEvent) {
      event.preventDefault();
    }

    unsaved = true;
    window.addEventListener("beforeunload", warn);

    return () => {
      unsaved = false;
      window.removeEventListener("beforeunload", warn);
    };
  }, [dirty]);
}

// Pregunta solo si hay algo sin guardar. Devuelve si se puede continuar.
export function confirmLeaving(): boolean {
  return (
    !unsaved ||
    window.confirm("Tienes una nota sin guardar. ¿Quieres salir y perder los cambios?")
  );
}
