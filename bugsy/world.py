"""What the pets can stand on: window top edges and the taskbar line ("floor")."""
from . import winapi


class World:
    def __init__(self, api=winapi):
        self.api = api
        self.windows = []          # (hwnd, left, top, right, bottom), front to back
        self.own = frozenset()     # our own window handles, never surfaces

    def refresh(self):
        self.windows = self.api.list_windows(self.own)

    def find(self, hwnd):
        for w in self.windows:
            if w[0] == hwnd:
                return w
        return None

    def bounds(self):
        return self.api.virtual_screen()

    def work_area(self, x, y):
        return self.api.work_area(x, y)

    def floor_at(self, x, y):
        return self.api.work_area(x, y)[3]

    def screen_top_at(self, x, y):
        return self.api.work_area(x, y)[1]

    def visible_ledge(self, hwnd, x, top):
        """True when the strip just under this window's top edge is not covered."""
        return self.api.top_window_at(x, top + 4) == hwnd

    def landing(self, x, y0, y1):
        """First surface crossed when falling from y0 to y1 at x: (target, y, left) or None."""
        top_limit = self.screen_top_at(x, y0)
        floor = self.floor_at(x, y0)
        best = None
        for hwnd, left, top, right, _ in self.windows:
            if left + 6 <= x <= right - 6 and y0 <= top <= y1 and top > top_limit + 2:
                if (best is None or top < best[1]) and self.visible_ledge(hwnd, x, top):
                    best = (hwnd, top, left)
        if y1 >= floor and (best is None or floor < best[1]):
            best = ("floor", floor, 0)
        return best

    def title(self, hwnd):
        if hwnd in (None, "floor"):
            return ""
        try:
            return self.api.window_title(hwnd)
        except Exception:
            return ""
