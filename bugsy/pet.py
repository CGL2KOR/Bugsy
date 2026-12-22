"""One pet: its window, behaviour, feelings, speech and look.

It walks on window tops and the taskbar, climbs the screen edges and the sides
of windows, walks upside down along the top of the screen, hangs from window
corners and jumps down with a somersault.
"""
import logging
import math
import random
import time

from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QWidget

from . import avatar, avatar3d, phrases, renderer, winapi
from .bubble import Bubble, ReminderCard, floating
from .config import FPS
from .emotions import Feelings
from .needs import Needs
from .physics import Body

WALK_SPEED = 1.6
CHASE_SPEED = 2.4
CLIMB_SPEED = 1.3
TURN_SPEED = 6.0          # degrees per frame for 3D avatars


def build_sprite(path, style, scale, remove_bg, front_yaw, ai):
    """Runs in a worker thread: only Pillow / numpy work here, no Qt objects."""
    if style == "3d" or avatar3d.is_model_file(path):
        return avatar3d.TurningSprite(path, scale, remove_bg, front_yaw, ai)
    return avatar.FlatSprite(path, scale, remove_bg)


class PetWindow(QWidget):
    def __init__(self, pet):
        super().__init__()
        floating(self)
        self.pet = pet
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, _):
        p = QPainter(self)
        self.pet.paint(p)

    def mousePressEvent(self, e):
        g = e.globalPosition()
        if e.button() == Qt.LeftButton:
            self.pet.on_press(g.x(), g.y())
        elif e.button() == Qt.RightButton:
            self.pet.app.show_menu(self.pet)

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            g = e.globalPosition()
            self.pet.on_motion(g.x(), g.y())

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.pet.on_release()

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.pet.jump()


class Pet:
    def __init__(self, app, index, name, skin, needs=None):
        self.app = app
        self.index = index
        self.name = name
        self.skin = skin
        self.needs = needs or Needs()
        self.feel = Feelings(FPS)
        self.scale = app.pet_scale()
        self.loading = None

        self.win = PetWindow(self)
        self.bubble = Bubble()
        self.card = ReminderCard()
        self.sprite = None
        self.body = Body(0, 0, 10, 10)
        self.set_sprite(app.base_sprite(skin))

        vl, vt, vr, _ = app.world.bounds()
        self.body.x = random.uniform(vl + 200, max(vl + 201, vr - 200))
        self.body.y = vt + self.feet_h + 10
        self.body.fall()

        self.d = random.choice((-1, 1))
        self.yaw = 0.0
        self.mode, self.mode_t = "idle", 40
        self.phase = 0.0
        self.t = random.randint(0, 1000)
        self.blink = 0
        self.squash = 0
        self.spin = 0.0
        self.spinning = False
        self.hearts = []
        self.target_food = None
        self.friend = None
        self.meet_cooldown = 0
        self.talk_cooldown = int(FPS * random.uniform(20, 60))
        self.was_thrown = False
        self.was_dropped = False
        self.prop, self.prop_until = None, 0      # e.g. the morning coffee mug
        self.facepalm = 0                          # frame until which the head hangs low
        self.nervous = False                       # a pipeline is running
        self.headphones = False                    # in a meeting
        self.drag = None
        self.hidden = False
        self.pets_recent = []
        self.last_touch = time.time()
        self.last_cursor = winapi.cursor_pos()
        self.cursor_near = False

        st = app.store
        custom = st["avatar_style"] in ("flat", "3d") and st["avatar_path"]
        if custom:
            self.loading = app.workers.submit(
                build_sprite, st["avatar_path"], st["avatar_style"], self.scale,
                st["avatar_remove_bg"], st["avatar_front_yaw"], st["avatar_ai_depth"])

        self.place()
        self.win.show()

    # ---- look and size ----------------------------------------------------------
    def set_sprite(self, sprite):
        self.sprite = sprite
        self.feet_h = sprite.H - sprite.foot             # feet to top of the drawing
        reach = max(self.feet_h, sprite.W / 2) + 40 * self.scale
        self.S = int(reach * 2)                          # square window, feet at the centre
        self.win.resize(self.S, self.S)
        self.body.w, self.body.h = sprite.iw, sprite.ih

    def handles(self):
        return [winapi.root_hwnd(w) for w in (self.win, self.bubble, self.card)]

    def place(self):
        b = self.body
        self.win.move(int(b.x - self.S / 2), int(b.y - self.S / 2))

    def check_loading(self):
        if self.loading and self.loading.done():
            fut, self.loading = self.loading, None
            try:
                self.set_sprite(fut.result())
                self.say("idle", text="Ta-da! New look!")
                self.feel.feel("excited", force=True)
            except Exception:
                logging.exception("Could not build the avatar")
                self.say("idle", text="I couldn't use that file. Keeping my old look!")
            self.app.update_own_handles()

    # ---- speech and feelings ------------------------------------------------------
    def set_mode(self, mode, frames):
        if self.mode == "sleep" and mode != "sleep" and self.body.state == "ground":
            self.say("wake", chance=0.5)
        self.mode, self.mode_t = mode, int(frames)

    def say(self, kind, chance=1.0, text=None, **fmt):
        if self.hidden or self.card.sticky or random.random() > chance:
            return
        if text is None:
            if self.app.quiet() or (not self.app.store["chatty"] and kind != "hungry"):
                return
            text = phrases.say(kind, name=self.name, owner=self.app.store["owner_name"],
                               personality=self.app.character.personality, **fmt)
        self.bubble.show_text(text, fps=FPS)
        talk = self.app.character.traits()[0]
        self.talk_cooldown = int(FPS * random.uniform(45, 150) / talk)

    def emote(self, name, chance=0.6, seconds=None, force=False, talk=True):
        """Show a feeling; often says something fitting too."""
        if self.feel.feel(name, seconds, force) and talk:
            self.say(name, chance=chance)

    def alert(self, kind, text, actions, seconds=90):
        """A reminder: lets go of the wall, wakes up and shows a card, even when hidden."""
        if self.mode == "sleep":
            self.set_mode("idle", FPS * 3)
        if self.body.state in ("wall", "ceiling", "hang"):
            self.body.fall()
        self.jump()
        self.emote("surprised", talk=False, force=True)
        self.bubble.hide()
        self.card.present(kind, text, actions, seconds=seconds, fps=FPS)
        self.card.follow(*self.head_point())

    def add_hearts(self, n=3):
        for i in range(n):
            self.hearts.append([renderer.BASE_W / 2 + random.uniform(-14, 14),
                                renderer.FEET_Y - 44 - i * 7, 40])

    @property
    def sleeping(self):
        return self.body.state == "ground" and self.mode == "sleep"

    # ---- actions ------------------------------------------------------------------
    def jump(self):
        if self.body.state == "ground":
            self.body.fall(vx=self.d * 3.5 * self.scale ** 0.5, vy=-13 * self.scale ** 0.5)
            self.set_mode("idle", 30)

    def pet(self):
        self.needs.pet()
        self.app.store.bump("petted")
        self.app.character.on_petted(self)
        self.add_hearts()
        now = time.time()
        self.last_touch = now
        self.pets_recent = [t for t in self.pets_recent if now - t < 6] + [now]
        if self.body.state == "ground":
            self.set_mode("idle", 70)
        if len(self.pets_recent) >= 3:
            self.emote("love", chance=0.7, force=True)
        else:
            self.emote("happy", chance=0.6)

    def toggle_sleep(self):
        if self.mode == "sleep":
            self.set_mode("idle", 60)
        else:
            if self.body.state in ("wall", "ceiling", "hang"):
                self.body.fall()
            self.set_mode("sleep", FPS * 30)

    def hide(self):
        self.hidden = True
        self.bubble.hide()
        self.win.hide()

    def show(self):
        self.hidden = False
        self.win.show()

    # ---- mouse --------------------------------------------------------------------
    def on_press(self, gx, gy):
        b = self.body
        self.last_touch = time.time()
        self.drag = {"sx": gx, "sy": gy, "x": b.x, "y": b.y, "lx": gx, "ly": gy, "vx": 0, "vy": 0,
                     "moved": 0, "state": b.state, "on": b.on, "left": b.on_left, "side": b.side,
                     "ay": b.anchor_y}

    def on_motion(self, gx, gy):
        d = self.drag
        if not d:
            return
        dx, dy = gx - d["sx"], gy - d["sy"]
        d["moved"] = max(d["moved"], abs(dx) + abs(dy))
        if d["moved"] < 5:
            return
        b = self.body
        if b.state != "drag":
            self.emote("surprised", chance=0.3)
        b.state, b.on = "drag", None
        d["vx"], d["vy"] = gx - d["lx"], gy - d["ly"]
        d["lx"], d["ly"] = gx, gy
        b.x, b.y = d["x"] + dx, d["y"] + dy
        if d["vx"]:
            self.d = 1 if d["vx"] > 0 else -1
        self.place()

    def on_release(self):
        d, self.drag = self.drag, None
        if not d:
            return
        b = self.body
        if d["moved"] < 5:
            b.state, b.on, b.on_left, b.side, b.anchor_y = d["state"], d["on"], d["left"], d["side"], d["ay"]
            self.pet()
            return

        def clamp(v):
            return max(-25.0, min(25.0, v * 0.9))

        b.fall(vx=clamp(d["vx"]), vy=clamp(d["vy"]))
        speed = abs(d["vx"]) + abs(d["vy"])
        self.was_dropped = speed <= 12
        if speed > 12:
            self.was_thrown = True
            self.spinning = speed > 25
            self.app.store.bump("thrown")
            self.say("thrown", chance=0.7)

    # ---- behaviour on the ground --------------------------------------------------------
    def pick_mode(self):
        if self.app.character.in_meeting:          # stays parked in its corner
            self.set_mode("idle", FPS * 30)
            return
        mood = self.needs.mood
        mx, my = winapi.cursor_pos()
        near = abs(mx - self.body.x) < 500 and abs(my - self.body.y) < 150
        night = time.localtime().tm_hour >= 22 or time.localtime().tm_hour < 6
        r = random.random()
        if (mood == "sleepy" or night) and r < 0.5:
            self.set_mode("sleep", FPS * random.uniform(40, 90))
            self.emote("sleepy", chance=0.4)
        elif near and r < 0.12:
            self.set_mode("chase", FPS * 5)
            self.emote("curious", chance=0.3)
        elif r < 0.66:
            if random.random() < 0.4:
                self.d = random.choice((-1, 1))
            self.set_mode("walk", FPS * random.uniform(3, 9))
        elif r < 0.88 or mood == "sad":
            self.set_mode("idle", FPS * random.uniform(1, 3))
        elif r < 0.95:
            self.set_mode("sleep", FPS * random.uniform(8, 18))
        else:
            self.set_mode("idle", 20)
            self.jump()
        if mood == "happy" and random.random() < 0.08:
            self.jump()

    def find_food(self):
        if self.needs.hunger < 30:
            return None
        best, best_dist = None, None
        for f in self.app.foods:
            if not f.alive or f.body.state != "ground" or f.body.on != self.body.on:
                continue
            if f.claimed_by not in (None, self):
                continue
            dist = abs(f.body.x - self.body.x)
            if best is None or dist < best_dist:
                best, best_dist = f, dist
        return best

    def at_edge(self, world, nx, lo, hi):
        """Reached the end of a ledge or the floor: climb, hang, fall or turn round."""
        b = self.body
        going_right = nx > hi
        if self.mode != "walk":
            return                                       # chasing or seeking: just stop at the edge
        if b.on == "floor":
            if random.random() < 0.55:
                left, top, right, bottom = world.work_area(b.x, b.y - 5)
                side = 1 if going_right else -1
                b.attach_wall(right if going_right else left, b.y - 2, side, "screen")
                self.d = 1 if going_right else -1        # local direction that means "up"
                self.set_mode("climb", FPS * random.uniform(6, 14))
                self.emote("excited", chance=0.25)
                return
            self.d *= -1
            return
        w = world.find(b.on)
        r = random.random()
        if w and r < 0.25:                               # hang from the corner
            _, left, top, right, _ = w
            b.hang_from(right if going_right else left, top, b.on, -1 if going_right else 1, top)
            self.set_mode("hang", FPS * random.uniform(2.5, 5))
            self.emote("scared", chance=0.6, force=True)
        elif w and r < 0.55:                             # climb down the window's side
            _, left, top, right, _ = w
            side = -1 if going_right else 1
            b.attach_wall(right if going_right else left, top + 4, side, b.on, top)
            self.d = 1 if side < 0 else -1                # local direction that means "down"
            self.set_mode("climb", FPS * 20)
        elif r < 0.8:                                     # walk off and fall
            b.x = nx
            b.fall(vx=self.d * 1.5)
            self.emote("surprised", chance=0.3)
        else:
            self.d *= -1

    def step_ground(self, world):
        rng = self.body.support(world, check_cover=(self.t % 10 == 0))
        if rng is None:
            return
        lo, hi = rng
        speed_mul = self.app.store["speed"] * self.scale ** 0.5 * self.app.character.traits()[1]
        self.spin = 0.0

        food = self.find_food() if self.mode not in ("eat", "meet") else None
        if food and not (self.mode == "sleep" and self.needs.energy < 15):
            food.claimed_by = self
            self.target_food = food
            if self.mode != "seek":
                self.set_mode("seek", FPS * 20)
                self.emote("excited", chance=0.3)

        self.mode_t -= 1
        if self.app.store["follow_cursor"] and self.mode in ("walk", "idle"):
            self.mode = "chase"
        if self.mode == "sleep" and self.needs.energy >= 99 and self.mode_t > FPS:
            self.mode_t = FPS
        if self.mode in ("climb", "hang"):
            self.set_mode("idle", FPS)

        speed = 0.0
        if self.mode == "walk":
            speed = WALK_SPEED * (0.6 if self.feel.body == "droop" else 1.0)
        elif self.mode == "chase":
            mx, _ = winapi.cursor_pos()
            if abs(mx - self.body.x) > 14:
                self.d = 1 if mx > self.body.x else -1
                speed = CHASE_SPEED
        elif self.mode == "seek":
            f = self.target_food
            if not f or not f.alive or f.body.on != self.body.on:
                self.target_food = None
                self.set_mode("idle", FPS)
            elif abs(f.body.x - self.body.x) < max(20 * self.scale, self.sprite.iw * 0.45):
                self.set_mode("eat", FPS * 2)
            else:
                self.d = 1 if f.body.x > self.body.x else -1
                speed = CHASE_SPEED
        elif self.mode == "eat" and self.mode_t <= 1:
            f = self.target_food
            if f and f.alive:
                f.consume()
                self.needs.feed()
                self.app.store.bump("fed")
                self.app.character.on_fed()
                self.add_hearts()
                self.emote("happy", chance=0.0, force=True)
                self.say("fed", chance=0.8)
            self.target_food = None

        if speed:
            speed *= speed_mul
            self.phase += 0.32 * speed / WALK_SPEED / self.scale ** 0.5
            nx = self.body.x + self.d * speed
            if nx < lo or nx > hi:
                self.at_edge(world, nx, lo, hi)
                return
            self.body.x = nx

        self.small_talk()
        if self.mode_t <= 0:
            self.pick_mode()

    # ---- climbing --------------------------------------------------------------------------
    def step_wall(self, world):
        b = self.body
        rng = b.wall_support(world)
        if rng is None:
            return
        top, bottom = rng
        speed = CLIMB_SPEED * self.app.store["speed"] * self.scale ** 0.5
        self.phase += 0.3
        self.mode_t -= 1
        dy = (self.d if b.side < 0 else -self.d) * speed   # local +x is down on a left wall
        ny = b.y + dy
        margin = self.feet_h * 0.3
        if b.on == "screen":
            if ny <= top + margin:                          # over the top: onto the ceiling
                side = b.side
                b.attach_ceiling(b.x - side * margin, top)
                self.d = side                               # away from the wall (ceiling: dx = -d)
                self.set_mode("crawl", FPS * random.uniform(6, 16))
                return
            if ny >= bottom:                                # back on the floor
                b.land("floor", bottom)
                b.x -= b.side * (self.sprite.iw * 0.6)
                self.d = -b.side if b.side else self.d
                self.set_mode("walk", FPS * 3)
                return
            if self.mode_t <= 0 and random.random() < 0.02:    # get bored: jump off the wall
                b.fall(vx=-b.side * 4, vy=-4)
                self.spinning = True
                self.emote("excited", chance=0.5)
                return
        else:
            w = world.find(b.on)
            if ny <= top:                                   # climbed back on top of the window
                _, left, wtop, right, _ = w
                b.land(b.on, wtop, left)
                b.x = right - 10 if b.side < 0 else left + 10
                self.d = -1 if b.side < 0 else 1
                self.set_mode("walk", FPS * 3)
                return
            if ny >= bottom - margin * 0.5:                 # bottom of the window: let go
                b.fall(vx=-b.side * 1.5)
                self.emote("surprised", chance=0.3)
                return
            if self.mode_t <= 0:
                self.d = -self.d                            # change direction now and then
                self.mode_t = FPS * random.uniform(3, 8)
        b.y = ny

    def step_ceiling(self, world):
        b = self.body
        left, right = b.ceiling_support(world)
        speed = WALK_SPEED * self.app.store["speed"] * self.scale ** 0.5
        self.phase += 0.32 * self.scale ** -0.5
        self.mode_t -= 1
        nx = b.x - self.d * speed                           # upside down: local +x is screen left
        margin = self.feet_h * 0.3
        if nx <= left + margin or nx >= right - margin:     # corner: down the side
            side = -1 if nx <= left + margin else 1
            b.attach_wall(left if side < 0 else right, b.y + margin, side, "screen")
            self.d = 1 if side < 0 else -1                  # local direction that means "down"
            self.set_mode("climb", FPS * 20)
            return
        b.x = nx
        if self.mode_t <= 0 and random.random() < 0.03:      # jump down from the top!
            b.fall(vx=random.uniform(-2, 2), vy=1)
            self.spinning = True
            self.emote("excited", chance=0.7, force=True)

    def step_hang(self, world):
        b = self.body
        if not b.hang_support(world):
            return
        self.mode_t -= 1
        if self.mode_t <= 0:
            w = world.find(b.on)
            if w and random.random() < 0.5:                 # pull back up
                _, left, top, right, _ = w
                b.land(b.on, top, left)
                b.x = right - 12 if b.side < 0 else left + 12
                self.d = -1 if b.side < 0 else 1
                self.set_mode("idle", FPS)
                self.emote("proud", chance=0.4)
            else:                                           # let go
                b.fall(vy=1)
                self.emote("scared", chance=0.4, force=True)

    def small_talk(self):
        if self.app.character.user_busy():
            return
        self.talk_cooldown -= 1
        if self.talk_cooldown <= 0 and self.mode not in ("sleep", "eat"):
            kind = {"hungry": "hungry", "sleepy": "sleepy", "sad": "sad",
                    "happy": "happy"}.get(self.needs.mood, "idle")
            self.say(kind, chance=0.5 if kind == "idle" else 0.9)
            if self.talk_cooldown <= 0:
                self.talk_cooldown = int(FPS * random.uniform(30, 90))

    def on_landed(self, world):
        b = self.body
        self.squash = 6
        self.spin = 0.0
        drop = b.y - b.fall_from
        if self.mode not in ("sleep", "seek"):
            self.set_mode("idle", random.randint(20, 50))
        if self.spinning or (self.was_thrown and drop > 250):
            self.emote("dizzy", chance=0.5, force=True)
        elif drop > 500:
            self.emote("surprised", chance=0.3)
        elif not self.was_thrown and b.on not in (None, "floor"):
            title = world.title(b.on)
            if not self.app.character.on_landed(self, title, self.was_dropped) \
                    and title and random.random() < 0.15:
                self.say("landed_window", title=title)
        self.spinning = False
        self.was_thrown = False
        self.was_dropped = False

    def watch_cursor(self):
        """Notice a fast cursor nearby, and get bored when nobody plays."""
        mx, my = winapi.cursor_pos()
        lx, ly = self.last_cursor
        self.last_cursor = (mx, my)
        fast = math.hypot(mx - lx, my - ly) > 90
        near = math.hypot(mx - self.body.x, my - self.body.y) < 250
        hx, hy = self.head_tip()
        self.cursor_near = math.hypot(mx - hx, my - hy) < self.sprite.ih * 1.6 + 120
        if fast and near and self.mode != "sleep":
            self.emote("surprised", chance=0.15)
        if time.time() - self.last_touch > 600 and random.random() < 0.0008:
            self.emote("bored", chance=0.6)

    # ---- 3D facing ------------------------------------------------------------------
    def target_yaw(self):
        sp, b = self.sprite, self.body
        if b.state in ("wall", "ceiling") or (b.state == "ground" and self.mode in ("walk", "chase", "seek")):
            return self.d * sp.walk_yaw
        if b.state in ("air", "drag"):
            return self.d * sp.walk_yaw * 0.6
        if self.mode == "sleep" or b.state == "hang":
            return 0.0
        if self.app.character.sulking and getattr(sp, "is_model", False):
            return 180.0                                  # turns its back
        tx, _ = self.look_target()
        return max(-sp.look_yaw, min(sp.look_yaw, (tx - b.x) / 12.0))

    def turn_towards(self, target):
        diff = target - self.yaw
        if getattr(self.sprite, "is_model", False):
            diff = (diff + 180) % 360 - 180
        self.yaw += max(-TURN_SPEED, min(TURN_SPEED, diff))

    # ---- frame ------------------------------------------------------------------------
    def tick(self, world):
        self.t += 1
        self.check_loading()
        self.needs.tick(1 / FPS, sleeping=self.sleeping)
        self.feel.tick()
        self.feel.maybe_from_mood(self.needs.mood)
        if self.t % 4 == 0:
            self.watch_cursor()
        b = self.body
        if b.state == "air":
            if self.spinning:
                self.spin += 14 * (1 if b.vx >= 0 else -1)
            if b.step_air(world):
                self.on_landed(world)
        elif b.state == "ground":
            self.step_ground(world)
        elif b.state == "wall":
            self.step_wall(world)
        elif b.state == "ceiling":
            self.step_ceiling(world)
        elif b.state == "hang":
            self.step_hang(world)

        if self.sprite.turns:
            self.turn_towards(self.target_yaw())
        if self.blink > 0:
            self.blink -= 1
        elif random.random() < 1 / 160:
            self.blink = 5
        if self.squash > 0:
            self.squash -= 1
        if self.meet_cooldown > 0:
            self.meet_cooldown -= 1
        self.hearts = [[x, y - 0.8, life - 1] for x, y, life in self.hearts if life > 1]

        hx, hy = self.head_point()
        self.bubble.follow(hx, hy)
        self.card.follow(hx, hy)
        if self.hidden:
            return
        if b.state != "drag":
            self.place()
        self.win.update()

    # ---- drawing ------------------------------------------------------------------------
    def rotation(self):
        """Degrees to turn the whole figure around its feet."""
        b = self.body
        if b.state == "wall":
            return 90.0 if b.side < 0 else -90.0
        if b.state == "ceiling":
            return 180.0
        if b.state == "hang":
            return math.sin(self.t * 0.07) * 12
        if b.state == "air" and self.spinning:
            return self.spin
        return 0.0

    def head_tip(self):
        """Screen point at the top of the head, wherever the figure points."""
        b = self.body
        if b.state == "hang":
            return b.x - b.side * self.sprite.iw * 0.3, b.y + 6 * self.scale
        a = math.radians(self.rotation() if b.state in ("wall", "ceiling") else 0.0)
        h = self.sprite.ih * 0.97
        return b.x + math.sin(a) * h, b.y - math.cos(a) * h

    def head_point(self):
        """Where bubbles and cards point: above the figure, or beside it when upside down."""
        b = self.body
        if b.state == "wall":
            return b.x - b.side * self.sprite.ih * 0.5, b.y - self.sprite.iw * 0.55
        if b.state == "ceiling":
            return b.x + self.sprite.iw * 1.1, b.y + self.sprite.ih * 0.7
        if b.state == "hang":
            return b.x, b.y - 4 * self.scale
        return self.head_tip()

    def paint(self, p):
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        sp, b = self.sprite, self.body
        body = self.feel.body
        t = self.t
        if self.facepalm > t:
            body = "droop"
        elif self.nervous and body is None and self.mode == "idle" and b.state == "ground":
            body = "tremble"
        jx = jy = rot_extra = 0.0
        scale_extra = 1.0
        if body == "shake":
            jx = math.sin(t * 2.1) * 1.8 * self.scale
        elif body == "tremble":
            jx = math.sin(t * 3.3) * 1.2 * self.scale
        elif body == "wobble":
            rot_extra = math.sin(t * 0.25) * 9
        elif body == "droop":
            rot_extra = 4 * self.d
        elif body == "tilt":
            rot_extra = -7 * self.d
        elif body == "puff":
            scale_extra = 1.06
        elif body == "jolt":
            jy = -abs(math.sin(t * 0.5)) * 3 * self.scale
        elif body in ("hop", "bounce") and b.state == "ground" and self.mode not in ("walk", "chase", "seek"):
            jy = -abs(math.sin(t * (0.3 if body == "hop" else 0.18))) * (8 if body == "hop" else 4) * self.scale

        p.save()
        p.translate(self.S / 2, self.S / 2)
        p.rotate(self.rotation())
        if b.state == "hang":                             # hands at the corner, body below, outside
            p.translate(-b.side * sp.iw * 0.3, sp.ih * 0.92)
        p.translate(jx, jy)
        p.rotate(rot_extra)
        p.scale(scale_extra, scale_extra)
        p.translate(-sp.W / 2, -self.feet_h)
        v = self.view()
        if isinstance(sp, renderer.BugSprite):
            renderer.draw_bug(p, v, self.scale)
        else:
            renderer.draw_avatar(p, v, sp)
        p.restore()

        hx, hy = self.head_tip()
        es = self.scale * (1.0 if isinstance(sp, renderer.BugSprite) else 1.05)
        self.paint_props(p, hx - b.x + self.S / 2, hy - b.y + self.S / 2, es)
        if self.hearts:                                   # always upright, rising from the head
            renderer.draw_hearts(p, self.hearts, hx - b.x + self.S / 2,
                                 hy - b.y + self.S / 2 + 40 * es, es)
        name = self.feel.active
        sign_time = 2.5                                   # the sign shows briefly; body language stays
        # signs only while the pointer is near (you are looking at it), so they never sit
        # over text you are reading; the body language still shows the feeling
        show = (name and self.app.store["feeling_signs"] and self.cursor_near
                and self.feel.elapsed < sign_time and not (name == "sleepy" and self.sleeping))
        if show:
            fade = min(1.0, (sign_time - self.feel.elapsed) / 0.6)
            renderer.draw_emotion(p, name, hx - b.x + self.S / 2 + 4 * es,
                                  hy - b.y + self.S / 2 - 2 * es, t, es, 0.7 * fade)

    def paint_props(self, p, hx, hy, es):
        """Hats, the morning mug and festival lamps; only when upright on the ground."""
        b = self.body
        if b.state not in ("ground", "drag") or self.hidden:
            return
        hat, lamp, _ = self.app.character.today_props()
        if self.headphones:
            renderer.draw_headphones(p, hx, hy + 15 * es, es)
        elif hat:
            renderer.draw_hat(p, hat, hx, hy + 11 * es, es)
        cx, cy = self.S / 2, self.S / 2                    # the feet
        side = self.sprite.iw * 0.42
        if lamp:
            renderer.draw_diya(p, cx - self.d * side, cy, es, self.t)
        if self.prop == "coffee" and self.t < self.prop_until and self.mode != "walk":
            renderer.draw_mug(p, cx + self.d * side, cy, es, self.t)

    def view(self):
        lx, ly = self.look_target()
        dx, dy = lx - self.body.x, ly - (self.body.y - 24 * self.scale)
        n = math.hypot(dx, dy) or 1.0
        b = self.body
        state = "ground" if b.state in ("wall", "ceiling") else b.state
        mode = "walk" if b.state in ("wall", "ceiling") else ("idle" if b.state == "hang" else self.mode)
        if b.state == "hang":
            state = "ground"
        mood = "sad" if self.feel.active in ("sad", "scared", "hungry") else self.needs.mood
        return {"d": self.d, "t": self.t, "phase": self.phase, "state": state, "mode": mode,
                "blink": self.blink, "squash": self.squash, "look": (dx / n * 1.6, dy / n * 1.6),
                "skin": self.skin, "hearts": [], "mood": mood, "yaw": self.yaw,
                "shadow": b.state == "ground"}

    def look_target(self):
        if self.target_food and self.target_food.alive:
            return self.target_food.body.x, self.target_food.body.y
        if self.friend is not None and self.mode == "meet":
            return self.friend.body.x, self.friend.body.y - 20
        return winapi.cursor_pos()

    def destroy(self):
        for w in (self.bubble, self.card, self.win):
            w.close()
            w.deleteLater()
