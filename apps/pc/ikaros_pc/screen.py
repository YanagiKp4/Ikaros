"""Los ojos y las manos del modo piloto en Windows.

Lee los nombres de botones y campos con la accesibilidad de Windows, como un lector de
pantalla. No toma capturas.
"""
import ctypes
import os
import time
from ctypes import wintypes
from pathlib import Path

from .rules import Action, Element, Window
from .wake import plain

KINDS = {
    50000: "button", 50002: "check", 50003: "choice", 50004: "field", 50005: "link",
    50007: "item", 50011: "menu", 50013: "check", 50019: "tab", 50020: "text",
    50024: "item", 50030: "document", 50031: "button",
}
WITH_VALUE = {"field", "address", "choice"}
BROWSERS = {"chrome.exe", "msedge.exe", "firefox.exe", "brave.exe", "opera.exe"}
# Del sistema: el escritorio, la barra de tareas y sus paneles.
SYSTEM_CLASSES = {
    "Progman", "WorkerW", "Shell_TrayWnd", "Shell_SecondaryTrayWnd",
    "Windows.UI.Core.CoreWindow",
}
RECTANGLE, TYPE, NAME, FOCUS, PASSWORD, OFFSCREEN, VALUE, READ_ONLY = (
    30001, 30003, 30005, 30008, 30019, 30022, 30045, 30046
)
DESCENDANTS = 4
MAX_ELEMENTS = 110
MAX_TEXTS = 30
KEY_CODES = {
    "enter": 0x0D, "escape": 0x1B, "tab": 0x09, "left": 0x25, "up": 0x26, "right": 0x27,
    "down": 0x28, "pageup": 0x21, "pagedown": 0x22,
}
CONTROL, LETTER_A = 0x11, 0x41
KEY_UP, UNICODE = 0x2, 0x4
MOUSE_DOWN, MOUSE_UP, WHEEL = 0x2, 0x4, 0x800
# Cuánto debe mover el mouse la persona para quitarle el control.
TAKE_OVER_PIXELS = 25
# Después de contestar con el mouse, lo que tarda en soltarlo.
LET_GO_SECONDS = 2
# Lo que puede tardar en aparecer un programa o un sitio.
OPENING_SECONDS = 12
MINIMIZE, RESTORE = 6, 9


class _Mouse(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG), ("dy", wintypes.LONG), ("data", wintypes.DWORD),
        ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
        ("extra", ctypes.c_size_t),
    ]


class _Key(ctypes.Structure):
    _fields_ = [
        ("code", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD), ("extra", ctypes.c_size_t),
    ]


class _Either(ctypes.Union):
    _fields_ = [("mouse", _Mouse), ("key", _Key)]


class _Input(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("either", _Either)]


class Screen:
    """Se crea y se usa en un solo hilo."""

    def __init__(self, make_room=lambda: None):
        import comtypes
        import comtypes.client

        comtypes.CoInitialize()
        self._user = ctypes.WinDLL("user32", use_last_error=True)
        self._kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self._dwm = ctypes.WinDLL("dwmapi")
        for name in ("GetAncestor", "WindowFromPoint", "GetForegroundWindow"):
            getattr(self._user, name).restype = wintypes.HWND
        self._user.WindowFromPoint.argtypes = [wintypes.POINT]
        self._user.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
        self._kernel.OpenProcess.restype = wintypes.HANDLE
        self._user.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
        # Las posiciones de la pantalla sin escalar, como las da la accesibilidad.
        self._user.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
        self._make_room = make_room
        self._mouse = (0, 0)
        self.forget_mouse()

        library = comtypes.client.GetModule("UIAutomationCore.dll")
        self._uia = comtypes.client.CreateObject(
            library.CUIAutomation, interface=library.IUIAutomation
        )
        self._cache = self._uia.CreateCacheRequest()
        for property_id in (RECTANGLE, TYPE, NAME, FOCUS, PASSWORD, VALUE, READ_ONLY):
            self._cache.AddProperty(property_id)
        wanted = None
        for kind in KINDS:
            one = self._uia.CreatePropertyCondition(TYPE, kind)
            wanted = self._uia.CreateOrCondition(wanted, one) if wanted else one
        self._wanted = self._uia.CreateAndCondition(
            wanted, self._uia.CreatePropertyCondition(OFFSCREEN, False)
        )

    # Mirar

    def read(self) -> Window | None:
        handle = self._front_window()
        if handle is None:
            return None
        title = self._title(handle)
        program = self._program(handle)
        elements: list[Element] = []
        # Los navegadores tardan un momento en describir la página la primera vez.
        for _ in range(8):
            elements = self._elements(handle, program)
            if program not in BROWSERS or any(e.kind == "document" for e in elements):
                break
            time.sleep(0.5)
        return Window(title, program, elements, handle)

    def _front_window(self) -> int | None:
        """La ventana de más adelante que no es de Ikaros."""
        found = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def look(handle, _):
            if (
                self._user.IsWindowVisible(handle) and not self._user.IsIconic(handle)
                and self._process(handle) != os.getpid() and not self._cloaked(handle)
                and self._class(handle) not in SYSTEM_CLASSES and self._title(handle)
            ):
                found.append(handle)
                return False
            return True

        self._user.EnumWindows(look, 0)
        return found[0] if found else None

    def _named_window(self, name: str) -> int | None:
        """La más cercana que tiene ese nombre en el título, aunque esté minimizada."""
        found = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def look(handle, _):
            if (
                self._user.IsWindowVisible(handle) and self._process(handle) != os.getpid()
                and not self._cloaked(handle)
                and self._class(handle) not in SYSTEM_CLASSES
                and plain(name) in plain(self._title(handle))
            ):
                found.append(handle)
                return False
            return True

        self._user.EnumWindows(look, 0)
        return found[0] if found else None

    def bring(self, name: str) -> bool:
        """Espera la ventana recién abierta y la trae adelante.

        Windows suele dejar detrás lo que abre un programa que no está en uso.
        """
        limit = time.monotonic() + OPENING_SECONDS
        handle = None
        while handle is None and time.monotonic() < limit:
            time.sleep(0.5)
            handle = self._named_window(name)
        if handle is None:
            return False
        raised = self._raise(handle)
        # El título aparece antes que el contenido.
        time.sleep(2.5)
        return raised

    def _raise(self, handle: int) -> bool:
        window = wintypes.HWND(handle)
        if self._user.IsIconic(window):
            self._user.ShowWindow(window, RESTORE)
        # Windows solo deja pasar una ventana adelante a quien recibió la última
        # entrada: este movimiento de cero píxeles cuenta como tal.
        self._send_mouse(0)
        self._user.SetForegroundWindow(window)
        time.sleep(0.2)
        if self._user.GetForegroundWindow() != handle:
            self._user.ShowWindow(window, MINIMIZE)
            self._user.ShowWindow(window, RESTORE)
            time.sleep(0.4)
        return self._user.GetForegroundWindow() == handle

    def _cloaked(self, handle) -> bool:
        cloaked = wintypes.DWORD()
        self._dwm.DwmGetWindowAttribute(
            wintypes.HWND(handle), 14, ctypes.byref(cloaked), 4
        )
        return bool(cloaked.value)

    def _class(self, handle) -> str:
        text = ctypes.create_unicode_buffer(256)
        self._user.GetClassNameW(wintypes.HWND(handle), text, 256)
        return text.value

    def _title(self, handle) -> str:
        text = ctypes.create_unicode_buffer(512)
        self._user.GetWindowTextW(wintypes.HWND(handle), text, 512)
        return text.value

    def _process(self, handle) -> int:
        process = wintypes.DWORD()
        self._user.GetWindowThreadProcessId(
            wintypes.HWND(handle), ctypes.byref(process)
        )
        return process.value

    def _program(self, handle) -> str:
        process = self._kernel.OpenProcess(0x1000, False, self._process(handle))
        if not process:
            # No deja ni mirar su nombre: corre con más permisos que Ikaros.
            return "consent.exe"
        path = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        self._kernel.QueryFullProcessImageNameW(
            wintypes.HANDLE(process), 0, path, ctypes.byref(size)
        )
        self._kernel.CloseHandle(wintypes.HANDLE(process))
        return Path(path.value).name.lower()

    def _elements(self, handle, program: str) -> list[Element]:
        from comtypes import COMError

        try:
            root = self._uia.ElementFromHandle(handle)
            found = root.FindAllBuildCache(DESCENDANTS, self._wanted, self._cache)
            total = found.Length
        except COMError:
            return []
        elements, texts = [], 0
        for index in range(total):
            try:
                item = found.GetElement(index)
                box = item.CachedBoundingRectangle
                name = " ".join((item.CachedName or "").split())
                kind = KINDS[item.CachedControlType]
                password = bool(item.CachedIsPassword)
                value = "" if password else item.GetCachedPropertyValue(VALUE)
                focused = bool(item.CachedHasKeyboardFocus)
            except (COMError, KeyError):
                continue
            if box.right <= box.left or box.bottom <= box.top:
                continue
            # Un buscador con sugerencias, como el de YouTube, se presenta como lista.
            if kind == "choice" and item.GetCachedPropertyValue(READ_ONLY) is False:
                kind = "field"
            if kind == "field" and program in BROWSERS and (
                "direccion" in plain(name) or "address" in plain(name)
            ):
                kind = "address"
            if kind == "text":
                if texts >= MAX_TEXTS or not any(map(str.isalnum, name)):
                    continue
                texts += 1
            elif not name and kind not in ("field", "document") and not password:
                continue
            elif (
                elements and kind == "button" and elements[-1].kind == "item"
                and name == elements[-1].name
            ):
                # Una fila y su botón: es el mismo sitio dos veces.
                continue
            # Los campos de contraseña siempre cuentan: detienen al piloto.
            if len(elements) < MAX_ELEMENTS or password:
                elements.append(Element(
                    len(elements) + 1, kind, name,
                    value if isinstance(value, str) and kind in WITH_VALUE else "",
                    focused, password, item,
                ))
        # El texto que ya nombra un botón o un enlace solo confundiría.
        named = {element.name for element in elements if element.kind != "text"}
        return [e for e in elements if e.kind != "text" or e.name not in named]

    # Comprobar que sigue siendo lo mismo

    def still_there(self, window: Window, action: Action) -> bool:
        """Entre mirar y tocar, la página pudo cambiar el botón de lugar o de nombre."""
        from comtypes import COMError

        if self._front_window() != window.handle:
            return False
        if action.name == "press" and action.text == "enter":
            now = next(
                (e for e in self._elements(window.handle, window.program) if e.focused),
                None,
            )
            before = window.focused
            return (now.name if now else None) == (before.name if before else None)
        element = window.element(action.number)
        if element is None:
            return True
        try:
            same = " ".join((element.handle.CurrentName or "").split()) == element.name
            return same and not element.handle.CurrentIsPassword
        except COMError:
            return False

    # Actuar

    def perform(self, action: Action, window: Window) -> bool:
        """Falso si no se pudo hacer sin riesgo de tocar otra cosa."""
        if action.name == "scroll":
            box = wintypes.RECT()
            self._user.GetWindowRect(wintypes.HWND(window.handle), ctypes.byref(box))
            self._move((box.left + box.right) // 2, (box.top + box.bottom) // 2)
            self._send_mouse(WHEEL, 360 if action.text == "up" else -360)
        elif action.name == "press":
            if not self._focus(window):
                return False
            self._press(KEY_CODES[action.text])
        else:
            element = window.element(action.number)
            if not self._click(element, window):
                return False
            if action.name != "write":
                return True
            time.sleep(0.3)
            focused = self._uia.GetFocusedElement()
            if focused.CurrentIsPassword or not self._focus(window):
                return False
            if element.kind != "document":
                self._send_key(CONTROL)
                self._press(LETTER_A)
                self._send_key(CONTROL, KEY_UP)
            # Un salto de línea podría enviar el mensaje a medias.
            letters = " ".join(action.text.split()).encode("utf-16-le", "ignore")
            for start in range(0, len(letters), 2):
                code = int.from_bytes(letters[start:start + 2], "little")
                self._send_key(0, UNICODE, code)
                self._send_key(0, UNICODE | KEY_UP, code)
                time.sleep(0.01)
        return True

    def _click(self, element: Element, window: Window) -> bool:
        box = element.handle.CurrentBoundingRectangle
        x, y = (box.left + box.right) // 2, (box.top + box.bottom) // 2
        self._focus(window)
        top = self._window_at(x, y)
        if self._process(top) == os.getpid():
            self._make_room()
            time.sleep(0.3)
            top = self._window_at(x, y)
        # Otra ventana encima, quizá la de Ikaros: el clic caería donde no debe.
        if top != window.handle and self._process(top) != self._process(window.handle):
            return False
        self._move(x, y)
        self._send_mouse(MOUSE_DOWN)
        self._send_mouse(MOUSE_UP)
        return True

    def _window_at(self, x: int, y: int) -> int | None:
        return self._user.GetAncestor(
            self._user.WindowFromPoint(wintypes.POINT(x, y)), 2
        )

    def _focus(self, window: Window) -> bool:
        """Lo que se teclea va a la ventana activa: tiene que ser esa."""
        if self._user.GetForegroundWindow() != window.handle:
            self._raise(window.handle)
        return self._user.GetForegroundWindow() == window.handle

    def _move(self, x: int, y: int):
        """Se ve moverse, para poder seguirlo con la vista."""
        now = self._cursor()
        for step in range(1, 16):
            self._user.SetCursorPos(
                now[0] + (x - now[0]) * step // 15, now[1] + (y - now[1]) * step // 15
            )
            time.sleep(0.012)
        self._mouse = self._cursor()

    def _cursor(self) -> tuple[int, int]:
        point = wintypes.POINT()
        self._user.GetCursorPos(ctypes.byref(point))
        return point.x, point.y

    def _press(self, code: int):
        self._send_key(code)
        self._send_key(code, KEY_UP)

    def _send_key(self, code: int, flags: int = 0, scan: int = 0):
        event = _Input(1, _Either(key=_Key(code, scan, flags, 0, 0)))
        self._user.SendInput(1, ctypes.byref(event), ctypes.sizeof(event))

    def _send_mouse(self, flags: int, data: int = 0):
        event = _Input(0, _Either(mouse=_Mouse(0, 0, data & 0xFFFFFFFF, flags, 0, 0)))
        self._user.SendInput(1, ctypes.byref(event), ctypes.sizeof(event))

    # Esperar y soltar

    def settle(self):
        time.sleep(1.2)

    def taken_over(self) -> bool:
        """La persona movió el mouse: quiere el control."""
        now = self._cursor()
        if time.monotonic() < self._ignore_until:
            self._mouse = now
        return max(abs(now[0] - self._mouse[0]), abs(now[1] - self._mouse[1])) > (
            TAKE_OVER_PIXELS
        )

    def forget_mouse(self):
        self._ignore_until = time.monotonic() + LET_GO_SECONDS
