"""A snack dropped from the cursor. Falls and lands on windows like the pets do."""
import random

from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QWidget

from . import renderer
from .bubble import floating
from .config import FPS
from .physics import Body

LIFETIME_S = 180


class Food(QWidget):
    def __init__(self, x, y, scale=1.0):
        super().__init__()
        floating(self)
        self.kind = random.choice(("apple", "berry", "leaf"))
        self.scale = scale
        self.resize(int(renderer.FOOD_W * scale), int(renderer.FOOD_H * scale))
        self.foot = int(3 * scale)
        self.body = Body(x, y, self.width(), self.height() - self.foot)
        self.body.fall(vx=random.uniform(-1, 1), vy=-2)
        self.frames = int(LIFETIME_S * FPS)
        self.eaten = False
        self.claimed_by = None
        self.place()
        self.show()

    @property
    def alive(self):
        return not self.eaten and self.frames > 0

    def place(self):
        b = self.body
        self.move(int(b.x - self.width() / 2), int(b.y - self.height() + self.foot))

    def tick(self, world):
        self.frames -= 1
        was = self.body.state
        if self.body.state == "air":
            self.body.step_air(world)
        elif self.body.state == "ground":
            self.body.support(world)
        self.place()
        if was != self.body.state:
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        renderer.draw_food(p, self.kind, self.scale, self.body.state == "ground")

    def consume(self):
        self.eaten = True
        self.close()
