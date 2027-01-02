"""morph -- a slow glowing line on black, for when nobody is looking.

A Tulip 2 screensaver. Save it in your drawer or on the SD card as
`morph.screensaver.py` and pick it in settings, Screensaver.

Change it and make your own. The machine hands you `self.img`, the whole
screen as an image, and calls `frame()`; whatever you draw is shown. This
one works its picture out at 256x150 in C, since Python cannot visit
every pixel, and scales it up.

The picture is the sum of a few slow waves. Where the sum is near zero
there is light, and everywhere else is black, so most of the panel is
resting at any moment and the lit part never stays put.
"""
import cc
import screensaver
import surfer

W, H = 256, 150

# ints only: isin() takes 65536 to the turn and answers -32767..32767
SOURCE = """
enum { N = 1024, GLOW = 5200 };

int draw(short *px, int w, int h, int stride, int t) {
    static int a[N]; static int b[N]; static int c[N]; static int d[N];
    for (int i = 0; i < N; i++) {
        a[i] = isin(i * 260 + t * 2);
        b[i] = isin(i * 410 - t * 3);
        c[i] = isin(i * 170 + t);
        d[i] = isin(i * 230 - t * 2 + 9000);
    }
    for (int y = 0; y < h; y++) {
        short *row = (short *)((char *)px + y * stride);
        int bend = (isin(y * 300 + t * 2) >> 10) + 40;
        for (int x = 0; x < w; x++) {
            int v = (a[x + bend] + b[y + (c[x] >> 11) + 20] + c[x + y]
                     + d[x - y + 400]) >> 2;
            if (v < 0) v = 0 - v;
            int out = 0;
            if (v < GLOW) {
                int k = (GLOW - v) * 255 / GLOW;
                k = k * k >> 8;                       // a soft edge
                int hue = (x + y) * 60 + t * 4;
                int r = k * (32768 + isin(hue)) >> 16;
                int g = k * (32768 + isin(hue + 21845)) >> 16;
                int u = k * (32768 + isin(hue + 43690)) >> 16;
                out = ((r >> 3) << 11) | ((g >> 2) << 5) | (u >> 3);
            }
            row[x] = out;
        }
    }
    return 0;
}
"""


class Morph(screensaver.Screensaver):
    fps = 20

    def build(self):
        self.prog = cc.compile(SOURCE)
        self.small = surfer.image_new(W, H)

    def frame(self):
        self.prog.call("draw", self.small, W, H, self.small.stride, int(self.now * 1000))
        self.small.flush()
        surfer.image_scale(self.img, self.small)

    def closing(self):
        self.small.destroy()
        self.prog.close()
