"""Generate icon.ico for the app/EXE: a dark rounded tile with a glowing
6-segment RGB bar (the app's identity). Run: python make_icon.py
"""
from PIL import Image, ImageDraw, ImageFilter

S = 256
COLORS = [(255, 45, 70), (255, 150, 30), (70, 220, 95),
          (45, 205, 225), (60, 120, 255), (200, 70, 230)]
MARGIN, GAP, TOP, BOT, RAD = 34, 9, 98, 158, 13


def seg_boxes():
    total = S - 2 * MARGIN
    seg_w = (total - (len(COLORS) - 1) * GAP) / len(COLORS)
    boxes = []
    for i in range(len(COLORS)):
        x0 = MARGIN + i * (seg_w + GAP)
        boxes.append([x0, TOP, x0 + seg_w, BOT])
    return boxes


def main():
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([6, 6, S - 6, S - 6], radius=50, fill=(13, 13, 18, 255))

    glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    for box, c in zip(seg_boxes(), COLORS):
        gd.rounded_rectangle(box, radius=RAD, fill=c + (255,))
    glow = glow.filter(ImageFilter.GaussianBlur(15))
    img = Image.alpha_composite(img, glow)

    d = ImageDraw.Draw(img)
    for box, c in zip(seg_boxes(), COLORS):
        d.rounded_rectangle(box, radius=RAD, fill=c + (255,))

    img.save("icon.ico", sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
    print("Wrote icon.ico")


if __name__ == "__main__":
    main()
