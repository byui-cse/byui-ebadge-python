"""Cycle through raw RGB565 photos stored in ``photos_badge``.

Prepare photos with ``resize_image.py photos/`` and deploy the resulting
``photos_badge/`` directory to the badge before running this program.
"""

import os

import byui_ebadge


PHOTO_DIRECTORY = "photos_badge"
DISPLAY_DURATION_MS = 3000


def list_photos(directory):
    """Return sorted RGB565 paths found directly inside ``directory``."""
    filenames = os.listdir(directory)
    photos = []
    for filename in filenames:
        if filename.lower().endswith((".rgb565", ".raw", ".bin")):
            photos.append(directory + "/" + filename)
    photos.sort()
    return photos


def main():
    """Display each photo in a repeating slideshow."""
    byui_ebadge.initialize()
    try:
        photos = list_photos(PHOTO_DIRECTORY)
        if not photos:
            raise ValueError(
                "No RGB565 photos found in {}".format(PHOTO_DIRECTORY)
            )

        while True:
            for photo in photos:
                byui_ebadge.display_image(photo)
                byui_ebadge.pause(DISPLAY_DURATION_MS)
    except KeyboardInterrupt:
        pass
    finally:
        byui_ebadge.shutdown()


if __name__ == "__main__":
    main()
