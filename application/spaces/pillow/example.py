# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Chris <goabonga@pm.me>
"""The example of the advisory: without the correction, the processor stops this program."""

from importlib.metadata import version

from PIL import Image, ImageMath, features

lowest = Image.new("I", (1, 1), -(2**31))
minus = Image.new("I", (1, 1), -1)
rest = ImageMath.lambda_eval(lambda args: args["a"] % args["b"], a=lowest, b=minus)
part = ImageMath.lambda_eval(lambda args: args["a"] / args["b"], a=lowest, b=minus)
other = ImageMath.lambda_eval(lambda args: args["a"] / args["b"], a=minus, b=minus)
print(version("pillow"), *(one.getpixel((0, 0)) for one in (rest, part, other)))
# The libraries that the published wheel brings.
for library in ("jpg", "zlib", "webp", "littlecms2", "freetype2"):
    if not features.version(library):
        raise SystemExit(f"{library} is missing")
