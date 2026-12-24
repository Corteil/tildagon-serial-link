"""The main page's picture: the badge, the computer, and the two wires between them."""

import math


def path(ctx, points, close=False):
    ctx.begin_path()
    ctx.move_to(*points[0])
    for p in points[1:]:
        ctx.line_to(*p)
    if close:
        ctx.close_path()
    ctx.stroke()


def wire(ctx, x, y, to_x, to_y):
    """With an arrow head at its far end."""
    path(ctx, ((x, y), (to_x, to_y)))
    along = math.atan2(to_y - y, to_x - x)
    path(ctx, [(to_x - 8 * math.cos(along + a), to_y - 8 * math.sin(along + a)) if a else (to_x, to_y)
               for a in (0.6, 0, -0.6)])


def draw(ctx, wires, swapped):
    """In the middle of the screen. wires: their colour. They cross when the pins are swapped."""
    ctx.save()
    ctx.line_width = 3
    ctx.rgb(0.8, 0.85, 1.0)
    path(ctx, [(-54 + 29 * math.sin(n * math.pi / 3), -29 * math.cos(n * math.pi / 3))
               for n in range(6)], True)  # the first corner is at the top
    ctx.begin_path()
    ctx.arc(-54, 0, 15, 0, math.pi * 2, False)
    ctx.stroke()
    path(ctx, ((32, -19), (80, -19), (80, 15), (32, 15)), True)
    path(ctx, ((56, 15), (56, 23)))
    path(ctx, ((44, 24), (68, 24)))
    path(ctx, ((39, -10), (46, -3), (39, 4)))  # a prompt
    path(ctx, ((50, 5), (60, 5)))
    ctx.rgb(*wires)
    if swapped:  # the badge sends from the lower one, HS_G
        wire(ctx, -18, 8, 26, -10)
        wire(ctx, 26, 8, -18, -10)
    else:
        wire(ctx, -18, -10, 26, -10)
        wire(ctx, 26, 8, -18, 8)
    ctx.restore()
