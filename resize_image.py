"""Prepare PNG or JPEG artwork as raw RGB565 for the eBadge display.

The output is a 320 x 240, headerless RGB565 image (153,600 bytes). Images
keep their aspect ratio, are not enlarged, and are centered on a black canvas.
"""

import argparse
from pathlib import Path


DISPLAY_SIZE = (320, 240)
SUPPORTED_SUFFIXES = (".png", ".jpg", ".jpeg")


def _rgb565_bytes(image):
    """Return image pixels as high-byte-first RGB565 data."""
    output = bytearray(image.width * image.height * 2)
    offset = 0
    for red, green, blue in image.getdata():
        value = ((red & 0xF8) << 8) | ((green & 0xFC) << 3) | (blue >> 3)
        output[offset] = value >> 8
        output[offset + 1] = value & 0xFF
        offset += 2
    return output


def resize_image(source, destination=None):
    """Resize and center a PNG/JPEG as a full-screen raw RGB565 image.

    The output extension may be ``.rgb565``, ``.raw``, or ``.bin``. By
    default ``<source-name>_badge.rgb565`` is written beside the source.
    """
    source = Path(source)
    if source.suffix.lower() not in SUPPORTED_SUFFIXES:
        raise ValueError("input must be a PNG, JPG, or JPEG image")
    destination = (source.with_name(source.stem + "_badge.rgb565")
                   if destination is None else Path(destination))
    if destination.suffix.lower() not in (".rgb565", ".raw", ".bin"):
        raise ValueError("output filename must end in .rgb565, .raw, or .bin")

    try:
        from PIL import Image
    except ImportError as error:
        raise ImportError("Image conversion requires Pillow. Install it with 'python -m pip install pillow'.") from error

    resampling = getattr(Image, "Resampling", Image).LANCZOS
    with Image.open(source) as source_image:
        rgba = source_image.convert("RGBA")
        background = Image.new("RGBA", rgba.size, (0, 0, 0, 255))
        image = Image.alpha_composite(background, rgba).convert("RGB")
        image.thumbnail(DISPLAY_SIZE, resampling)
        canvas = Image.new("RGB", DISPLAY_SIZE, (0, 0, 0))
        position = ((DISPLAY_SIZE[0] - image.width) // 2,
                    (DISPLAY_SIZE[1] - image.height) // 2)
        canvas.paste(image, position)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(_rgb565_bytes(canvas))
    return destination


def resize_directory(source_directory, destination_directory=None):
    """Convert supported images in a directory tree to raw RGB565 files."""
    source_directory = Path(source_directory).expanduser().resolve()
    if not source_directory.is_dir():
        raise ValueError("source must be a directory")
    destination_directory = (source_directory.with_name(source_directory.name + "_badge")
                             if destination_directory is None else
                             Path(destination_directory).expanduser().resolve())
    try:
        destination_directory.relative_to(source_directory)
    except ValueError:
        pass
    else:
        raise ValueError("output directory must be outside the source directory")
    sources = sorted(path for path in source_directory.rglob("*")
                     if path.is_file() and path.suffix.lower() in SUPPORTED_SUFFIXES)
    if not sources:
        raise ValueError("directory contains no PNG, JPG, or JPEG images")
    pairs = [(path, destination_directory / path.relative_to(source_directory).with_name(
        path.stem + "_badge.rgb565")) for path in sources]
    if len({output for _, output in pairs}) != len(pairs):
        raise ValueError("multiple images map to the same output filename")
    for source, output in pairs:
        resize_image(source, output)
    return destination_directory, tuple(output for _, output in pairs)


def main():
    """Run the image converter from the command line."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", help="source PNG/JPG/JPEG image or directory")
    parser.add_argument("-o", "--output", help="output file (default: <source-name>_badge.rgb565)")
    parser.add_argument("--output-directory", help="output directory when the input is a directory")
    args = parser.parse_args()
    try:
        source = Path(args.image)
        if source.is_dir():
            if args.output:
                parser.error("--output is for a single image; use --output-directory")
            directory, outputs = resize_directory(source, args.output_directory)
            print("Saved {} RGB565 images to {}".format(len(outputs), directory))
            return 0
        if args.output_directory:
            parser.error("--output-directory requires a directory input")
        output = resize_image(source, args.output)
    except (ImportError, OSError, ValueError) as error:
        parser.error(str(error))
    print("Saved {} (320 x 240 RGB565)".format(output))
    return 0


if __name__ == "__main__":
    main()
