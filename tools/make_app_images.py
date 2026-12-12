"""Generate the Roku app's support images (gradients and 9-patch frames). Run it when the look changes.

  python tools/make_app_images.py
"""
import os

from PIL import Image, ImageDraw

IMAGES = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'roku-app', 'images')
BACKGROUND = (10, 16, 18)


def screen_gradient(name, strong):
    """Darken the left and the bottom of the backdrop, so the text over it stays readable.

    The left shade is light and ends past the middle: the backdrop shows across the whole screen.
    """
    w, h = 1280, 720
    left = [(0.0, 0.9 if not strong else 0.92), (0.32 if not strong else 0.36, 0.55 if not strong else 0.62),
            (0.62 if not strong else 0.68, 0.0 if not strong else 0.1), (1.0, 0.0 if not strong else 0.05)]
    bottom = [(0.0, 1.0), (0.06 if not strong else 0.30, 1.0), (0.38 if not strong else 0.48, 0.75 if not strong else 0.7),
              (0.66 if not strong else 0.72, 0.0), (1.0, 0.0)]

    def interp(points, t):
        for (a, va), (b, vb) in zip(points, points[1:], strict=False):
            if a <= t <= b:
                return va + (vb - va) * (t - a) / ((b - a) or 1)
        return points[-1][1]

    col = [interp(left, x / (w - 1)) for x in range(w)]
    row = [interp(bottom, 1 - y / (h - 1)) for y in range(h)]
    im = Image.new('RGBA', (w, h))
    px = im.load()
    for y in range(h):
        b = row[y]
        for x in range(w):
            a = col[x]
            alpha = 1 - (1 - a) * (1 - b)
            px[x, y] = BACKGROUND + (int(alpha * 255),)
    im.save(os.path.join(IMAGES, name), optimize=True)


def nine_patch(name, w, h, draw, margin):
    """Roku 9-patch: a 1 px border with black marks on the areas that stretch."""
    core = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    draw(ImageDraw.Draw(core))
    im = Image.new('RGBA', (w + 2, h + 2), (0, 0, 0, 0))
    im.paste(core, (1, 1))
    d = ImageDraw.Draw(im)
    d.line([(1 + margin, 0), (w - margin, 0)], fill=(0, 0, 0, 255))
    d.line([(0, 1 + margin), (0, h - margin)], fill=(0, 0, 0, 255))
    im.save(os.path.join(IMAGES, name))


def card_gradient():
    im = Image.new('RGBA', (8, 120))
    for y in range(120):
        t = y / 119
        a = 0 if t < 0.32 else min(1, (t - 0.32) / 0.6) ** 1.2 * 0.96
        for x in range(8):
            im.putpixel((x, y), (4, 7, 8, int(a * 255)))
    im.save(os.path.join(IMAGES, 'card_grad.png'))


def focus_ring(d):
    """Focus ring of the cards: white inside + teal halo."""
    d.rounded_rectangle([0, 0, 47, 47], radius=12, outline=(25, 181, 168, 110), width=5)
    d.rounded_rectangle([3, 3, 44, 44], radius=9, outline=(255, 255, 255, 255), width=3)


def footprint(d):
    """Mark of the chosen season when the list is not focused (teal bar + faint background)."""
    d.rounded_rectangle([0, 0, 39, 39], radius=8, fill=(255, 255, 255, 18))
    d.rounded_rectangle([2, 10, 5, 29], radius=2, fill=(25, 181, 168, 255))   # at the edge, away from the name


def main():
    screen_gradient('vela_inicio.png', False)
    screen_gradient('vela_serie.png', True)
    card_gradient()
    # white rounded rectangle (buttons; the colour comes from blendColor)
    nine_patch('ret.9.png', 40, 40,
               lambda d: d.rounded_rectangle([0, 0, 39, 39], radius=10, fill=(255, 255, 255, 255)), 12)
    nine_patch('foco.9.png', 48, 48, focus_ring, 14)
    nine_patch('pegada.9.png', 40, 40, footprint, 12)
    # white check mark (watched episode), drawn at 4x and shrunk to come out smooth
    check = Image.new('RGBA', (88, 88), (0, 0, 0, 0))
    ImageDraw.Draw(check).line([(22, 46), (38, 62), (66, 28)], fill=(255, 255, 255, 255), width=9, joint='curve')
    check.resize((22, 22), Image.LANCZOS).save(os.path.join(IMAGES, 'check.png'))
    print(sorted(os.listdir(IMAGES)))


if __name__ == '__main__':
    main()
