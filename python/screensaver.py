"""screensaver -- what the panel shows when nobody is using the machine.

An LCD left on one still picture keeps a ghost of it for hours, and a
prompt is a still picture. So after ten minutes with no touch, key, mouse
or gamepad the screen goes to a screensaver; any of those brings it back,
and the one that does is not passed on to the app. The app on screen
keeps running underneath, sound included.

`Blanker` is built in: black, with the backlight off. Any other is ONE
FILE, `<name>.screensaver.py`, in your drawer or on the SD card, and is
picked on settings' Screensaver page. Writing one:

    import screensaver, surfer

    class Drift(screensaver.Screensaver):
        fps = 20                          # how often frame() runs, at most

        def build(self):
            self.colour = surfer.rgb(0, 90, 160)

        def frame(self):
            x = int(self.now * 40) % self.w
            self.img.fill(0, 0, 0, self.w, self.h)
            self.img.fill(self.colour, x, 200, 40, 40)

`self.img` is the whole screen, `self.w` by `self.h`, task bar and all: an
RGB565 surfer Image that starts black and is shown after every frame().
`self.now` is seconds since it started. Keep it mostly dark and keep it
moving, or it is the thing it is there to prevent. `closing()`, if there
is one, is for whatever build() made.

    screensaver.start()                   # now: the chosen one
    screensaver.start("drift.screensaver.py")
    self.ui.keep_awake = True             # an app that must not be covered

It comes up by itself only on Tulip hardware. A laptop's screen has the
laptop's own screensaver.
"""
import io
import sys
import time

import surfer

import panel
import prefs
import ui

SUFFIX = ".screensaver.py"
BLANKER = "Blanker"

error = None                 # why the last one stopped, for settings to show
_live = None                 # the Screensaver that is up
_layer = None                # its group, over everything
_lit = None                  # the brightness to put back
_waking = False              # seen input, waiting for the finger to lift
_broken = None               # a file that threw: not tried again on its own
_last = None                 # when somebody last did something
_ticked = None               # when tick() last ran
_drawn = 0
_mouse_at = None


class Screensaver:
    """Subclass this in a .screensaver.py file."""

    fps = 30
    full = True              # wants the image; Blanker does not

    def __init__(self):
        self.w, self.h = ui.W, ui.H
        self.now = 0.0
        self.img = surfer.image_new(self.w, self.h) if self.full else None

    def build(self):
        pass

    def frame(self):
        pass

    def closing(self):
        pass


class Blanker(Screensaver):
    full = False


# -- which ones there are ----------------------------------------------------

def is_screensaver(name):
    return str(name).lower().endswith(SUFFIX) and not ui.hidden_name(name)


def title(name):
    """"morph.screensaver.py" -> "morph" """
    name = name.rstrip("/").split("/")[-1]
    return name[:-len(SUFFIX)] if is_screensaver(name) else name


def find():
    """Every screensaver file: {file name: path}, the drawer before the card."""
    import fs
    out = {}
    for d in fs.roots():
        for fn in ui.listdir(d):
            if is_screensaver(fn) and fn not in out:
                out[fn] = d + fn
    return out


def _make(name):
    """The screensaver called that: Blanker, a file's name, or a path."""
    if not name or name == BLANKER:
        return Blanker()
    path = name if "/" in name else find().get(name)
    if path is None:
        raise OSError("%s is not here" % name)
    with open(path, "rb") as f:
        src = ui.utf8_text(f.read())[0]
    ns = {"__name__": "screensaver_file", "__file__": path}
    exec(compile(src, path, "exec"), ns)
    for v in ns.values():
        if (isinstance(v, type) and issubclass(v, Screensaver)
                and v not in (Screensaver, Blanker)):
            return v()
    raise ValueError("no Screensaver class in it")


def _free(s):
    try:
        s.closing()
    except Exception as e:          # noqa: BLE001 -- it is going either way
        sys.print_exception(e)
    if s.img is not None:
        s.img.destroy()
        s.img = None


# -- up and down -------------------------------------------------------------

def running():
    return _live is not None


def _failed(name, e):
    global error
    buf = io.StringIO()
    sys.print_exception(e, buf)
    print("screensaver %s:\n%s" % (name, buf.getvalue()))
    error = "%s stopped: %s: %s" % (title(name), type(e).__name__, e)


def start(name=None):
    """Put one up now. -> True if it is the one asked for; one that will
    not start leaves the Blanker up and the reason in `error`.

    Not from a touch handler: it goes over the screen being touched."""
    global _live, _layer, _lit, _waking, _drawn, error
    if _live is not None:
        stop()
    name = name or prefs.get("screensaver") or BLANKER
    error = None
    s = None
    try:
        s = _make(name)
        s.name = name
        s.build()
    except Exception as e:          # noqa: BLE001 -- somebody's file
        _failed(name, e)
        if s is not None:
            _free(s)
        s = Blanker()
        s.name = BLANKER
    # a clipped group with a handler, so the touch that wakes the machine
    # stops here and presses nothing underneath
    _layer = surfer.group(0, 0)
    _layer.set_clip(ui.W, ui.H)
    _layer.on_touch = lambda *_a: None
    if s.img is None:
        _layer.add(surfer.rect(0, 0, ui.W, ui.H, 0))
        s.spr = None
        if panel.supported():
            _lit = panel.brightness()
            panel.brightness(0)
    else:
        s.spr = surfer.sprite(s.img, 0, 0)
        _layer.add(s.spr)
    surfer.screen().add(_layer)
    surfer.keys()                   # nobody typed these at the screensaver
    s.t0 = time.ticks_ms()
    s.due = s.t0
    _live, _waking, _drawn = s, False, 0
    return error is None


def _light():
    global _lit
    if _lit is not None:
        panel.brightness(_lit)
        _lit = None


def stop():
    """Take it down and give the screen back."""
    global _live, _layer, _waking, _last
    _light()
    s, _live = _live, None
    if _layer is not None:
        _layer.destroy()            # the sprite first, then its image
        _layer = None
    if s is not None:
        _free(s)
    _waking = False
    _last = time.ticks_ms()


# -- the host's tick ---------------------------------------------------------

def _pads():
    for i in range(4):
        p = surfer.pad(i)
        if p.buttons or p.dpad or max(abs(p.lx), abs(p.ly), abs(p.rx), abs(p.ry)) > 0.4:
            return True
    return False


def _input(mouse):
    """Did anybody do anything since the last tick?"""
    global _mouse_at
    at = mouse and tuple(mouse)
    moved = at is not None and _mouse_at is not None and at != _mouse_at
    _mouse_at = at
    keys = ui.keys_seen()
    return bool(moved or keys or surfer.touches() or _pads())


def _allowed(casting):
    """May it come up by itself?"""
    scr = ui.current()
    return not (casting or getattr(scr, "keep_awake", False))


def tick(mouse=None, casting=False):
    """Every frame, from tulip.py, last before ui.tick().
    `casting` is that the screen itself is going out as a USB camera."""
    global _last, _ticked, _waking, _broken, _drawn
    now = time.ticks_ms()
    # A gap is a machine that was busy elsewhere (an exclusive program, a
    # long import), not one nobody was using.
    if _last is None or time.ticks_diff(now, _ticked) > 2000:
        _last = now
    _ticked = now
    if _live is None:
        if _input(mouse):
            _last = now
            return
        mins = prefs.get("screensaver_mins")
        if (mins and panel.supported() and _allowed(casting)
                and time.ticks_diff(now, _last) >= mins * 60000):
            want = prefs.get("screensaver")
            if not start(BLANKER if want == _broken else want):
                _broken = want
        return

    # up: every key is ours, so the one that wakes the machine types nothing
    hit = bool(surfer.keys())
    if _input(mouse) or hit:
        if not _waking:
            _waking = True
            _light()
    if _waking:
        # a finger still down belongs to the layer; wait for it
        if not surfer.touches():
            stop()
        return
    s = _live
    if s.img is None or time.ticks_diff(now, s.due) < 0:
        return
    s.due = time.ticks_add(now, 1000 // max(1, s.fps))
    s.now = time.ticks_diff(now, s.t0) / 1000
    try:
        s.frame()
        s.img.flush()
        s.spr.damage()
        _drawn += 1
    except Exception as e:          # noqa: BLE001 -- somebody's file
        _failed(s.name, e)
        why = error
        _broken = s.name
        start(BLANKER)
        globals()["error"] = why


def shot(path, seconds=6):
    """Run a file by itself and photograph it: PNG bytes. Nothing goes on
    the screen. For an upload to TULIP WORLD."""
    s = _make(path)
    try:
        s.build()
        for i in range(seconds + 1):
            s.now = float(i)
            s.frame()
        return surfer.write_png(s.img)
    finally:
        _free(s)
