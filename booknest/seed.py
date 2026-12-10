from datetime import datetime, timedelta, timezone
from pathlib import Path

from .booktext import outline, parse_chapters, read_book_text

# Bundled demo assets, named by seed id: covers/book-N.jpg (Open Library) and
# texts/book-N.txt (raw Project Gutenberg downloads of the public-domain titles).
ASSETS = Path(__file__).resolve().parent / 'assets'

BOOKS = [
    ('Pride and Prejudice', 'Jane Austen', 'Literature', 1813, '12.50',
     'Family, first impressions, and changing judgments in English society.'),
    ('Alice in Wonderland', 'Lewis Carroll', "Children's", 1865, '9.95',
     'A curious girl explores a strange world of puzzles and imagination.'),
    ('The Adventures of Sherlock Holmes', 'Arthur Conan Doyle', 'Mystery', 1892, '14.00',
     'A detective and his friend investigate mysteries through observation.'),
    ('Frankenstein', 'Mary Shelley', 'Science Fiction', 1818, '13.25',
     'An ambitious scientist confronts the consequences of creating life.'),
    ('The Time Machine', 'H. G. Wells', 'Science Fiction', 1895, '11.00',
     'A traveler examines society, time, and an unfamiliar future.'),
    ('Moby-Dick', 'Herman Melville', 'Adventure', 1851, '13.50',
     'A whaling voyage turns into one captain\'s relentless hunt for a white whale.'),
    ('Jane Eyre', 'Charlotte Bronte', 'Literature', 1847, '11.75',
     'An orphaned governess holds to her independence through hardship and love.'),
    ('Dracula', 'Bram Stoker', 'Horror', 1897, '12.00',
     'Letters and diaries trace a group\'s struggle against an ancient count.'),
    ('Little Women', 'Louisa May Alcott', 'Literature', 1868, '10.50',
     'Four sisters grow up, chase ambitions, and stay close through hard times.'),
    ('Treasure Island', 'Robert Louis Stevenson', 'Adventure', 1883, '9.50',
     'A boy joins a voyage for buried gold and learns whom to trust.'),
    ('The War of the Worlds', 'H. G. Wells', 'Science Fiction', 1898, '10.25',
     'Ordinary people face a sudden invasion from another planet.'),
    ('The Picture of Dorian Gray', 'Oscar Wilde', 'Literature', 1890, '11.25',
     'A young man stays unchanged while a hidden portrait records his choices.'),
    ('The Hound of the Baskervilles', 'Arthur Conan Doyle', 'Mystery', 1902, '12.75',
     'A detective investigates a family legend on a lonely moor.'),
    # Harry Potter series
    ("Harry Potter and the Sorcerer's Stone", 'J. K. Rowling', 'Fantasy', 1997, '10.99',
     'A boy learns he is a wizard and begins his first year at a school of magic.'),
    ('Harry Potter and the Chamber of Secrets', 'J. K. Rowling', 'Fantasy', 1998, '10.99',
     'A second school year brings warnings, strange attacks, and a hidden room.'),
    ('Harry Potter and the Prisoner of Azkaban', 'J. K. Rowling', 'Fantasy', 1999, '11.99',
     'An escaped prisoner puts the school on edge during a third year of magic.'),
    ('Harry Potter and the Goblet of Fire', 'J. K. Rowling', 'Fantasy', 2000, '12.99',
     'A dangerous tournament tests students in a fourth year of school.'),
    ('Harry Potter and the Order of the Phoenix', 'J. K. Rowling', 'Fantasy', 2003, '12.99',
     'Students organize in secret while officials deny a growing threat.'),
    ('Harry Potter and the Half-Blood Prince', 'J. K. Rowling', 'Fantasy', 2005, '12.99',
     'Lessons about the past help prepare for a coming conflict.'),
    ('Harry Potter and the Deathly Hallows', 'J. K. Rowling', 'Fantasy', 2007, '14.99',
     'Three friends leave school behind for a final, dangerous search.'),
    # Diary of a Wimpy Kid series (books 1-10)
    ('Diary of a Wimpy Kid', 'Jeff Kinney', "Children's", 2007, '8.99',
     'A middle schooler records his schemes and mishaps in an illustrated journal.'),
    ('Diary of a Wimpy Kid: Rodrick Rules', 'Jeff Kinney', "Children's", 2008, '8.99',
     'Greg tries to keep an embarrassing summer secret away from school.'),
    ('Diary of a Wimpy Kid: The Last Straw', 'Jeff Kinney', "Children's", 2009, '8.99',
     'Greg\'s dad pushes him to toughen up, with unpredictable results.'),
    ('Diary of a Wimpy Kid: Dog Days', 'Jeff Kinney', "Children's", 2009, '8.99',
     'Summer vacation does not go the way Greg planned.'),
    ('Diary of a Wimpy Kid: The Ugly Truth', 'Jeff Kinney', "Children's", 2010, '8.99',
     'Growing up arrives faster than Greg would like.'),
    ('Diary of a Wimpy Kid: Cabin Fever', 'Jeff Kinney', "Children's", 2011, '8.99',
     "A snowstorm traps Greg's family at home right before the holidays."),
    ('Diary of a Wimpy Kid: The Third Wheel', 'Jeff Kinney', "Children's", 2012, '8.99',
     'Greg navigates a school dance and an awkward invitation.'),
    ('Diary of a Wimpy Kid: Hard Luck', 'Jeff Kinney', "Children's", 2013, '8.99',
     'Without his best friend around, Greg leaves decisions to chance.'),
    ('Diary of a Wimpy Kid: The Long Haul', 'Jeff Kinney', "Children's", 2014, '8.99',
     'A family road trip goes wrong one stop at a time.'),
    ('Diary of a Wimpy Kid: Old School', 'Jeff Kinney', "Children's", 2015, '8.99',
     'Greg faces a week of camp without screens or modern comforts.'),
    # Finance (priced at $200 to test the VIP spending rule: VIP needs MORE than $200)
    ('Rich Dad Poor Dad', 'Robert T. Kiyosaki', 'Personal Finance', 1997, '200.00',
     'Lessons on money and investing, framed through two contrasting father figures.'),
    # A play in five acts; tests the parser on acts and scenes.
    ('Peter Pan : or, The boy who would not grow up', 'J. M. Barrie', 'Fantasy', 1928, '15.59',
     'A boy who refuses to grow up leads the Darling children away to the Never Land.'),
]


def populate(service):
    """Add any demo books that are missing. Safe to run on existing data."""
    with service.store.transaction() as s:
        fresh = not s['books']
        existing = {b['id'] for b in s['books']}
        titles = {b['title'] for b in s['books']}
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        for n, (title, author, category, year, price, description) in enumerate(BOOKS, 1):
            bid = f'book-{n}'
            if bid in existing or title in titles:
                continue
            s['books'].append({
                'id': bid, 'title': title, 'author': author, 'category': category,
                'year': year, 'price': service.money(price), 'description': description,
                'tags': category, 'active': True,
                'created': (start + timedelta(days=n - 1)).isoformat(),
                'cover': '', 'figures': [], 'list_override': '',
                'chapters': [
                    {'number': 1, 'paragraphs': [f'Demonstration passage for {title}. '
                     f'{description} This is sample text, not the original book.']},
                    {'number': 2, 'paragraphs': ['Demonstration chapter two: new questions arise and '
                     'the characters reconsider their first impressions. This is sample text.']},
                ],
            })
        if fresh:
            s['taboo_words'] = [{'word': 'idiot'}, {'word': 'stupid'}]

def add_demo_assets(service):
    """Give demo books their bundled cover and full text. Returns how many books changed.

    Only blanks are filled, so a cover or text the admin uploaded is never replaced.
    Files are prepared first and the books are updated in one transaction.
    """
    updates = {}
    for book in service.store.snapshot()['books']:
        bid, change = book['id'], {}
        cover = ASSETS / 'covers' / f'{bid}.jpg'
        if not book.get('cover') and cover.exists():
            change['cover'] = service._copy_asset(str(cover), 'covers')
        text = ASSETS / 'texts' / f'{bid}.txt'
        if not book.get('text') and text.exists():
            chapters = parse_chapters(read_book_text(text))
            change.update(text=service._save_text(chapters), chapters=outline(chapters))
        if change:
            updates[bid] = change
    if updates:
        with service.store.transaction() as s:
            for book in s['books']:
                book.update(updates.get(book['id'], {}))
    return len(updates)
