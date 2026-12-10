"""Picture search: match a query image against stored book covers and internal figures.

Each image is reduced to a 64-bit difference hash (dHash): shrink to 9x8 grayscale and
record whether each pixel is brighter than its right neighbour. Resized, recompressed or
slightly recoloured copies of the same picture keep nearly the same bits, so similarity
is 1 - (differing bits / 64).
"""
from PIL import Image, ImageOps, UnidentifiedImageError

QUERY_FORMATS = ('JPEG', 'PNG', 'WEBP')
MATCH_SCORE = .80     # Hashes at least this similar are treated as the same picture.
NEAREST_FALLBACK = 3  # With no close match, still show this many nearest books.


def dhash(path, formats=None):
    with Image.open(path) as image:
        if formats and image.format not in formats:
            raise ValueError('Choose a JPG, PNG, or WEBP image.')
        image = ImageOps.exif_transpose(image)  # Phone photos may be stored rotated.
        image = image.convert('L').resize((9, 8), Image.Resampling.LANCZOS)
        pixels = image.tobytes()  # One byte per grayscale pixel.
    return sum((pixels[y*9+x] > pixels[y*9+x+1]) << (y*8+x) for y in range(8) for x in range(8))


def rank_images(path, books, root):
    """Return [(book_id, score)] best first, comparing covers and internal figures.

    Only close matches are returned; if none are close, the nearest few are returned
    so the user still sees something useful.
    """
    try:
        query = dhash(path, QUERY_FORMATS)
    except (OSError, UnidentifiedImageError):
        raise ValueError('Cannot read this image. Choose a JPG, PNG, or WEBP file.') from None
    ranks = []
    for book in books:
        best = None
        for stored in [book.get('cover')] + list(book.get('figures') or []):
            if not stored:
                continue
            try:
                score = 1 - (query ^ dhash(root / stored)).bit_count() / 64
            except (OSError, ValueError, UnidentifiedImageError):
                continue  # Skip an unreadable stored image; keep checking the others.
            best = score if best is None else max(best, score)
        if best is not None:
            ranks.append((book['id'], best))
    ranks.sort(key=lambda row: -row[1])
    close = [row for row in ranks if row[1] >= MATCH_SCORE]
    return close or ranks[:NEAREST_FALLBACK]
