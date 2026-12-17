"""Targeted X11 input with its own pointer, separate from the physical desktop pointer."""

from time import monotonic, sleep

from Xlib import XK, X
from Xlib.protocol import event

from module.game_and_screen import screen
from module.logger import log

_KEY_NAMES = {
    "enter": "Return",
    "esc": "Escape",
    "space": "space",
    "backspace": "BackSpace",
    "left": "Left",
    "right": "Right",
    "up": "Up",
    "down": "Down",
    "tab": "Tab",
    "delete": "Delete",
    "home": "Home",
    "end": "End",
}


class X11MessageInput:
    def __init__(self):
        self._position = None
        self._pressed = False

    def position(self):
        left, top, right, bottom = screen.handle.rect(client=True)
        if self._position is not None:
            x, y = self._position
            if left <= x < right and top <= y < bottom:
                return self._position
        return left, top

    def _send(self, events, x=None, y=None, *, keysym=0):
        if x is None or y is None:
            x, y = self.position()
        sent = screen.handle.send_window_input(events, int(x), int(y), keysym=keysym)
        if sent:
            self._position = (int(x), int(y))
        return sent

    def moveTo(self, x, y, duration=0):
        start_x, start_y = self.position()
        start = monotonic()
        steps = min(120, max(1, int(30 * duration)))
        state = X.Button1Mask if self._pressed else 0
        mask = X.ButtonMotionMask | X.PointerMotionMask if self._pressed else X.PointerMotionMask
        for step in range(1, steps + 1):
            part = step / steps
            if duration > 0:
                sleep(max(0, start + part * duration - monotonic()))
            if not self._send(
                ((event.MotionNotify, mask, X.NotifyNormal, state),),
                start_x + (x - start_x) * part,
                start_y + (y - start_y) * part,
            ):
                return False
        return True

    @staticmethod
    def _button_event(button, pressed):
        if pressed:
            return (event.ButtonPress, X.ButtonPressMask, button, 0)
        state = 1 << (7 + button)
        return (event.ButtonRelease, X.ButtonReleaseMask, button, state)

    def click(self, x, y):
        if not self._send((self._button_event(1, True),), x, y):
            return False
        sleep(0.03)
        return self._send((self._button_event(1, False),), x, y)

    def mouseDown(self):
        self._pressed = self._send((self._button_event(1, True),))
        return self._pressed

    def mouseUp(self):
        self._pressed = False
        return self._send((self._button_event(1, False),))

    def scroll(self, direction):
        button = 4 if direction > 0 else 5
        return all(
            self._send((self._button_event(button, True), self._button_event(button, False)))
            for _ in range(abs(int(direction)))
        )

    def press(self, key):
        keysym = ord(key) if len(key) == 1 else XK.string_to_keysym(_KEY_NAMES.get(key, key))
        if not keysym or not self._send((), keysym=keysym):
            log.debug(f"X11 后台未能发送按键: {key!r}")
            return False
        return True

    def typewrite(self, text):
        if not text.isascii() or not text.isprintable():
            log.warning("X11 后台输入仅支持可打印 ASCII 文本")
            return False
        return all(self.press(key) for key in text)


x11_message_input = X11MessageInput()
