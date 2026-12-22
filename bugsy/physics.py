"""Gravity, landing and riding on windows. Pure Python: no Tk, easy to test."""

GRAVITY = 0.9
MAX_FALL = 26.0


class Body:
    """A point at the feet (bottom-centre) of a w x h sprite."""

    def __init__(self, x, y, w, h):
        self.x, self.y = float(x), float(y)
        self.w, self.h = w, h
        self.vx = self.vy = 0.0
        self.state = "air"          # air | ground | wall | ceiling | hang | drag
        self.on = None              # hwnd, or "floor"
        self.on_left = 0
        self.just_landed = False
        self.side = 0               # wall: -1 = wall on the pet's left, +1 = on its right
        self.anchor_y = 0           # window top when attached, to ride along vertically
        self.fall_from = 0.0        # y where the current fall started

    # -- transitions ------------------------------------------------------
    def fall(self, vx=0.0, vy=0.0):
        self.state, self.on = "air", None
        self.vx, self.vy = float(vx), float(vy)
        self.fall_from = self.y

    def attach_wall(self, x, y, side, anchor, anchor_y=0):
        """Cling to a vertical edge: the screen edge ("screen") or a window side (hwnd)."""
        self.state, self.on, self.side = "wall", anchor, side
        self.x, self.y = float(x), float(y)
        self.vx = self.vy = 0.0
        self.anchor_y = anchor_y

    def attach_ceiling(self, x, y):
        self.state, self.on, self.side = "ceiling", "screen", 0
        self.x, self.y = float(x), float(y)
        self.vx = self.vy = 0.0

    def hang_from(self, x, y, hwnd, side, anchor_y):
        """Hold on to a window's top corner. side: -1 right corner, +1 left corner."""
        self.state, self.on, self.side = "hang", hwnd, side
        self.x, self.y = float(x), float(y)
        self.vx = self.vy = 0.0
        self.anchor_y = anchor_y

    def land(self, target, surface_y, left=0):
        self.state, self.on, self.on_left = "ground", target, left
        self.y = float(surface_y)
        self.vx = self.vy = 0.0
        self.just_landed = True

    # -- air -------------------------------------------------------------
    def step_air(self, world, gravity=GRAVITY):
        """Advance one frame in the air. Returns True on landing."""
        vl, vt, vr, _ = world.bounds()
        half = self.w / 2
        self.vy = min(self.vy + gravity, MAX_FALL)
        self.vx *= 0.99
        nx, ny = self.x + self.vx, self.y + self.vy

        if nx < vl + half:
            nx, self.vx = vl + half, abs(self.vx) * 0.5
        elif nx > vr - half:
            nx, self.vx = vr - half, -abs(self.vx) * 0.5
        if ny < vt + self.h and self.vy < 0:
            ny, self.vy = vt + self.h, 0.0

        hit = world.landing(nx, self.y, ny) if self.vy > 0 else None
        self.x = nx
        if hit:
            self.land(*hit)
            return True
        self.y = ny
        return False

    # -- ground ----------------------------------------------------------
    def support(self, world, check_cover=False):
        """Keep standing on the current surface.

        Rides along when the window moves. Returns the walkable (lo, hi) range,
        or None after starting to fall (window gone, covered, maximised...).
        """
        half = self.w / 2
        if self.on == "floor":
            floor = world.floor_at(self.x, self.y - 5)
            if floor > self.y + 2:
                self.fall()
                return None
            self.y = float(floor)
            vl, _, vr, _ = world.bounds()
            return vl + half, vr - half

        w = world.find(self.on)
        if not w:
            self.fall()
            return None
        hwnd, left, top, right, _ = w
        self.x += left - self.on_left
        self.on_left = left
        self.y = float(top)
        if top <= world.screen_top_at(self.x, top + 5) + 2:
            self.fall()
            return None
        if check_cover and not world.visible_ledge(hwnd, self.x, top):
            self.fall()
            return None
        lo, hi = left + 6, right - 6
        if not lo <= self.x <= hi:
            self.fall()
            return None
        return lo, hi

    # -- walls, ceiling, corners --------------------------------------------
    def wall_support(self, world):
        """Keep clinging to the wall. Returns its (top, bottom) y range, or None after falling."""
        if self.on == "screen":
            left, top, right, bottom = world.work_area(self.x - self.side * 4, self.y)
            self.x = float(left if self.side < 0 else right)
            return top, bottom
        w = world.find(self.on)
        if not w:
            self.fall(vx=-self.side * 1.5)
            return None
        _, left, top, right, bottom = w
        self.y += top - self.anchor_y
        self.anchor_y = top
        self.x = float(right if self.side < 0 else left)
        return top, bottom

    def ceiling_support(self, world):
        """Keep walking upside down along the top of the screen. Returns the (left, right) range."""
        left, top, right, _ = world.work_area(self.x, self.y + 4)
        self.y = float(top)
        return left, right

    def hang_support(self, world):
        """Keep holding the window corner; follows the window. False after letting go."""
        w = world.find(self.on)
        if not w:
            self.fall()
            return False
        _, left, top, right, _ = w
        self.x = float(right if self.side < 0 else left)
        self.y = float(top)
        self.anchor_y = top
        return True
