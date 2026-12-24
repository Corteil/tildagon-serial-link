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
    """wires: their colour. They cross when the pins are swapped."""
    ctx.save()
    ctx.line_width = 3
    ctx.rgb(0.8, 0.85, 1.0)
    path(ctx, [(-56 + 29 * math.cos(n * math.pi / 3), -66 + 29 * math.sin(n * math.pi / 3))
               for n in range(6)], True)
    ctx.begin_path()
    ctx.arc(-56, -66, 15, 0, math.pi * 2, False)
    ctx.stroke()
    path(ctx, ((28, -85), (76, -85), (76, -51), (28, -51)), True)
    path(ctx, ((52, -51), (52, -43)))
    path(ctx, ((40, -42), (64, -42)))
    path(ctx, ((35, -76), (42, -69), (35, -62)))  # a prompt
    path(ctx, ((46, -61), (56, -61)))
    ctx.rgb(*wires)
    if swapped:  # the badge sends from the lower one, HS_G
        wire(ctx, -22, -58, 22, -76)
        wire(ctx, 22, -58, -22, -76)
    else:
        wire(ctx, -22, -76, 22, -76)
        wire(ctx, 22, -58, -22, -58)
    ctx.restore()
