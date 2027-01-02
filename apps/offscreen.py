"""offscreen -- a visualizer that only the computer sees.

    run("offscreen")

Plug the Tulip's USB port into a computer and open the camera called
`Tulip 2 Screen` in QuickTime, OBS or a video call. The picture there is
never drawn on this screen: it goes from the app's own images straight to
the camera (`tulip.usb_display(image=...)`), and this screen is just the
controls.

Why bother: drawing a picture on the screen costs time, about 24 ms of
every frame at 1024x600. Skip that and the time is the app's.

How it works, in four steps:

- `build()` makes TWO images the size of the camera and hands both over.
- `tulip.usb_image()` is the one to draw in. The other is being turned
  into a JPEG in the background.
- It changes when the camera has taken a frame, so `frame()` draws only
  then. Nobody watching means nothing drawn.
- The plasma is worked out at 160x120 and scaled up to 640x480 by the
  2D engine, since its cost is per pixel and the scaling is nearly free.

The frame rate is a ceiling: the computer picks its own, at or under it.
Tulip hardware only. On a desktop or in a browser there is no USB port to
be a camera on, and the line at the bottom says so.
"""
import sys
import time

import surfer

import c_shade
import ui

try:
    import c_usb
except ImportError:
    c_usb = None

W, H = ui.W, ui.APP_H
CAM_W, CAM_H = 640, 480                 # what the computer sees
SRC_W, SRC_H = 160, 120                 # what is worked out

C_BG = surfer.rgb(20, 22, 30)
C_PANEL = surfer.rgb(36, 39, 52)
C_INK = surfer.rgb(236, 236, 244)
C_DIM = surfer.rgb(150, 152, 172)

COL_W = (W - 24 * 3) // 2
TOP, ROW = 92, 74

# name, label, where it starts (every slider is 0..1)
PICTURE = (("scale", "Scale", 0.35), ("warp", "Warp", 0.5), ("speed", "Speed", 0.4),
           ("colour", "Colour", 0.0), ("bands", "Bands", 0.0))
CAMERA = (("fps", "Frames a second", 0.45), ("quality", "Quality", 0.72))


def _tulip():
    """the running machine, never imported -- that name BOOTS a Tulip"""
    return sys.modules.get("tulip")


def tint(v):
    """A slider to a tint: every colour at the left end, then round the
    wheel. The other two channels stay lit, or the plasma goes flat."""
    if v < 0.03:
        return surfer.rgb(255, 255, 255)
    h = (v - 0.03) / 0.97 * 6
    out = []
    for at in (0, 2, 4):
        d = abs(h - at)
        d = min(d, 6 - d)
        out.append(int(70 + 185 * max(0, min(1, 2 - d))))
    return surfer.rgb(*out)


class Offscreen(ui.App):
    def build(self):
        self.v = {k: start for k, _, start in PICTURE + CAMERA}
        for k, x in self.ui.load_data({}).items():
            if k in self.v:
                self.v[k] = max(0.0, min(1.0, x))
        self.read = {}                  # the numbers beside the sliders
        self.phase = 0.0                # how far the plasma has moved
        self.drawn = None               # the image drawn in last
        self.took = 0                   # ms the last picture took
        self.seen = (0, 0)              # frames and bytes at the last look
        self.last = time.ticks_ms()

        self.src = surfer.image_new(SRC_W, SRC_H)
        self.flat = surfer.image_new(SRC_W, SRC_H)
        self.pair = (surfer.image_new(CAM_W, CAM_H), surfer.image_new(CAM_W, CAM_H))
        for img in (self.src, self.flat) + self.pair:
            self.ui.own(img)

        add = self.ui.add
        add(surfer.rect(0, 0, W, H, C_BG))
        add(surfer.label("offscreen", 24, 12, C_INK, ui.FONT_BIG))
        add(surfer.label("the picture is only on the USB camera: open 'Tulip 2 Screen' "
                         "on the computer", 24, 52, C_DIM, ui.FONT_SMALL))
        self._column(24, "Picture", PICTURE, 5)
        self._column(24 * 2 + COL_W, "Camera", CAMERA, 2)

        x, y = 24 * 2 + COL_W, TOP + 48 + 2 * ROW + 24
        self.note = surfer.label("", x + 16, y, C_INK, ui.FONT_MID)
        self.note2 = surfer.label("", x + 16, y + 30, C_DIM, ui.FONT_SMALL)
        add(self.note)
        add(self.note2)
        for k in self.v:
            self._say(k)
        self.ui.every(1000, self.tell)

    def _column(self, x, title, rows, room):
        add = self.ui.add
        add(surfer.rect(x, TOP, COL_W, 48 + room * ROW, C_PANEL))
        add(surfer.label(title, x + 16, TOP + 10, C_INK, ui.FONT_MID))
        for i, (key, text, _) in enumerate(rows):
            y = TOP + 44 + i * ROW
            add(surfer.label(text, x + 16, y, C_DIM, ui.FONT_SMALL))
            self.read[key] = surfer.label("", x + COL_W - 110, y, C_INK, ui.FONT_SMALL)
            add(self.read[key])
            s = surfer.slider(x + 16, y + 20, COL_W - 32, 44)
            s.value = self.v[key]
            s.callback = lambda v, key=key: self.moved(key, v)
            add(s)

    # -- the sliders ---------------------------------------------------------

    def fps(self):
        return 5 + int(self.v["fps"] * 55 + 0.5)

    def quality(self):
        return 10 + int(self.v["quality"] * 85 + 0.5)

    def bands(self):
        """colours per channel, 0 for a smooth picture"""
        return 0 if self.v["bands"] < 0.05 else 13 - int(self.v["bands"] * 10)

    def moved(self, key, v):
        self.v[key] = v
        self._say(key)
        # both of these are live: the computer sees no new camera
        if c_usb and key == "fps":
            c_usb.video_rate(self.fps())
        elif c_usb and key == "quality":
            c_usb.video_quality(self.quality())

    def _say(self, key):
        if key == "fps":
            t = "up to %d" % self.fps()
        elif key == "quality":
            t = str(self.quality())
        elif key == "bands":
            t = str(self.bands() or "smooth")
        elif key == "colour" and self.v[key] < 0.03:
            t = "all"
        else:
            t = "%d%%" % int(self.v[key] * 100 + 0.5)
        self.read[key].set_text(t)

    # -- the camera ----------------------------------------------------------

    def mine(self):
        """Still ours? Another app may have asked for the one camera."""
        have = getattr(_tulip(), "_usb_display", None)
        return have is not None and have[0] is self.ui

    def activate(self):
        self.last = time.ticks_ms()
        t = _tulip()
        if t and not self.mine():
            # offered at 60 and held to the slider, so moving the slider
            # does not make the computer find the camera again
            if t.usb_display(image=self.pair, quality=self.quality(), fps=60):
                c_usb.video_rate(self.fps())
        self.tell()

    def frame(self):
        now = time.ticks_ms()
        self.phase += time.ticks_diff(now, self.last) / 1000 * self.v["speed"] * 8
        self.last = now
        img = _tulip().usb_image() if self.mine() else None
        if img is not None and img is not self.drawn:
            self.draw(img)
            self.drawn = img
            self.took = time.ticks_diff(time.ticks_ms(), now)
        return True

    def draw(self, img):
        v = self.v
        c_shade.render(self.src, c_shade.PLASMA, self.phase, 0.03 + v["scale"] * 0.9,
                       v["warp"], 0.5, 0.5, tint(v["colour"]))
        src = self.src
        n = self.bands()
        if n:
            c_shade.filter(self.flat, src, c_shade.GRADE, (n - 0.5) / 14, 0.5, 0.0)
            src = self.flat
        surfer.image_scale(img, src)

    def tell(self):
        """once a second: what is really going out"""
        if c_usb is None or not self.mine():
            self.note.set_text("no camera")
            self.note2.set_text("this needs Tulip hardware" if c_usb is None
                                else "another app has it")
            return True
        s = c_usb.stats()
        n, b = s["uvc_frames"] - self.seen[0], s["uvc_bytes"] - self.seen[1]
        self.seen = (s["uvc_frames"], s["uvc_bytes"])
        if not c_usb.status()["video"]:
            self.note.set_text("nobody is watching")
            self.note2.set_text("open 'Tulip 2 Screen' in a video app")
        else:
            self.note.set_text("sending %d frames a second" % n)
            self.note2.set_text("%d ms to draw one, %d KB each; the computer asked for %d a second"
                                % (self.took, b // max(1, n) // 1024,
                                   c_usb.config()["host_fps"]))
        return True

    def closing(self):
        self.ui.save_data(self.v)
        if self.mine():
            _tulip().usb_display()


Offscreen().present()
