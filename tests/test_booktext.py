import json
import tempfile
import unittest
from pathlib import Path

from booknest.ai import Assistant
from booknest.booktext import parse_chapters
from booknest.services import BookNest
from booknest.seed import add_demo_assets, populate

PROSE = ('The fog lay thick over the town while the lamps burned low and every window stayed dark, '
         'and nobody in the narrow street could say where the stranger had gone that night.')


def gutenberg(body, title='A TEST BOOK'):
    """Wrap body the way a raw Project Gutenberg download is wrapped."""
    return ('﻿The Project Gutenberg eBook of Test\r\n\r\nThis eBook is for the use of anyone.\r\n\r\n'
            f'*** START OF THE PROJECT GUTENBERG EBOOK {title} ***\r\n\r\n'
            + body.replace('\n', '\r\n') +
            f'\r\n\r\n*** END OF THE PROJECT GUTENBERG EBOOK {title} ***\r\n\r\n'
            'Section 1. General Terms of Use and Redistributing Project Gutenberg electronic works.\r\n')


def prose(tag):
    return f'{tag} {PROSE}\nIt wrapped onto a second line, as old e-texts do.'


class ParseChaptersTests(unittest.TestCase):
    def test_licence_contents_and_wrapping_are_removed(self):
        body = ('ALICE IN TESTLAND\n\nContents\n\n CHAPTER I.     Down the Hole\n CHAPTER II.    The Pool\n\n\n'
                f'CHAPTER I.\nDown the Hole\n\n{prose("one-a")}\n\n[Illustration]\n\n{prose("one-b")}\n\n'
                f'CHAPTER II.\nThe Pool\n\n{prose("two-a")}\n\nTHE END')
        chapters = parse_chapters(gutenberg(body))
        self.assertEqual([c['title'] for c in chapters], ['CHAPTER I. Down the Hole', 'CHAPTER II. The Pool'])
        self.assertEqual(len(chapters[0]['paragraphs']), 2)
        text = json.dumps(chapters)
        for leftover in ('Gutenberg', 'Contents', 'Illustration', 'THE END', '\\n'):
            self.assertNotIn(leftover, text)
        self.assertIn('night. It wrapped onto a second line', chapters[0]['paragraphs'][0])

    def test_story_collection_headings_ignore_inner_section_numbers(self):
        body = (f'I. A SCANDAL IN BOHEMIA\n\n\nI.\n\n{prose("a1")}\n\nII.\n\n{prose("a2")}\n\n'
                f'II. THE RED-HEADED LEAGUE\n\n{prose("b1")}')
        chapters = parse_chapters(gutenberg(body))
        self.assertEqual([c['title'] for c in chapters], ['I. A SCANDAL IN BOHEMIA', 'II. THE RED-HEADED LEAGUE'])
        self.assertEqual(len(chapters[0]['paragraphs']), 2)

    def test_letters_staves_and_word_numbers_are_chapters(self):
        body = (f'Letter 1\n\n_To Mrs. Saville, England._\n\n{prose("l1")}\n\nChapter 1\n\n{prose("c1")}\n\n'
                f'STAVE II: THE FIRST SPIRIT\n\n{prose("s2")}\n\nChapter the Third\n\n{prose("c3")}')
        titles = [c['title'] for c in parse_chapters(gutenberg(body))]
        self.assertEqual(titles, ['Letter 1 · To Mrs. Saville, England.', 'Chapter 1',
                                  'STAVE II: THE FIRST SPIRIT', 'Chapter the Third'])

    def test_contents_made_of_separate_heading_lines_is_skipped(self):
        toc = '\n\n'.join(f'CHAPTER {n}. Title {n}.' for n in range(1, 6))
        real = '\n\n'.join(f'CHAPTER {n}. Title {n}.\n\n{prose(str(n))}' for n in range(1, 6))
        chapters = parse_chapters(gutenberg(f'{toc}\n\nETYMOLOGY.\n\n{prose("front matter")}\n\n{real}'))
        self.assertEqual(len(chapters), 5)
        self.assertTrue(chapters[0]['paragraphs'][0].startswith('1 '))

    def test_adverts_after_the_end_are_dropped(self):
        body = f'Chapter 1\n\n{prose("x")}\n\n[Illustration:\n\nTHE\nEND\n]\n\nCHISWICK PRESS: PRINTERS, LONDON.'
        chapters = parse_chapters(gutenberg(body))
        self.assertNotIn('CHISWICK', json.dumps(chapters))

    def test_text_without_headings_is_split_into_sections(self):
        chapters = parse_chapters('\n\n'.join(prose(str(n)) for n in range(70)))
        self.assertEqual([c['title'] for c in chapters], ['Section 1', 'Section 2', 'Section 3'])

    def test_empty_file_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_chapters(gutenberg('\n\n'))


class FullTextStorageTests(unittest.TestCase):
    def test_raw_upload_is_stored_outside_the_journal_and_spoiler_safe(self):
        root = Path(tempfile.mkdtemp())
        service = BookNest(root / 'store')
        populate(service)
        service.setup_admin('test-passphrase-123')
        service.recover_admin('test-passphrase-123')
        body = '\n\n'.join(f'CHAPTER {n}.\n\n{prose("secret" + str(n) if n == 3 else "clue" + str(n))} lantern'
                           for n in (1, 2, 3))
        source = root / 'raw.txt'
        raw = gutenberg(body.replace('lantern', 'lantern café', 1)).lstrip('﻿')
        source.write_bytes(raw.encode('cp1252'))   # Older downloads are not UTF-8.
        bid = service.save_book({'title': 'Lantern', 'author': 'A. Writer', 'category': 'Mystery',
                                 'year': '1900', 'price': '5.00', 'full_text': str(source)})
        book = service._book(service.store.snapshot(), bid)
        self.assertEqual([c['number'] for c in book['chapters']], [1, 2, 3])
        self.assertNotIn('paragraphs', book['chapters'][0])
        self.assertNotIn('lantern', (root / 'store' / 'journal.jsonl').read_text(encoding='utf-8'))

        answer = Assistant(service, generate=False).ask_book(bid, 2, 'Where is the lantern?')
        self.assertIn('clue2', answer)
        self.assertIn('café', json.dumps(service.book_chapters(book), ensure_ascii=False))
        self.assertNotIn('secret3', answer)

        first = book['text']
        service.save_book({'title': 'Lantern', 'author': 'A. Writer', 'category': 'Mystery',
                           'year': '1900', 'price': '5.00', 'full_text': str(source)}, bid)
        self.assertFalse((root / 'store' / first).exists())


class ReaderTests(unittest.TestCase):
    def setUp(self):
        root = Path(tempfile.mkdtemp())
        self.service = BookNest(root / 'store')
        populate(self.service)
        self.service.setup_admin('test-passphrase-123')
        self.service.recover_admin('test-passphrase-123')
        body = ('ACT I\n\nTHE NURSERY\n\n' + prose('act one') + '\n\nACT II\n\nSCENE 1\n\nTHE SHIP\n\n'
                + prose('act two') + '\n\nScene 2\n\n' + prose('scene two') + '\n\n_The End_\n\n'
                'Transcriber’s note\n\nPage 48: “the tidings has leaked” changed to “the tidings have leaked”.')
        source = root / 'play.txt'
        source.write_text(gutenberg(body), encoding='utf-8')
        self.bid = self.service.save_book({'title': 'Play', 'author': 'A. Writer', 'category': 'Drama',
                                           'year': '1904', 'price': '5.00', 'full_text': str(source)})

    def test_play_acts_and_scenes_become_titled_chapters(self):
        book = self.service._book(self.service.store.snapshot(), self.bid)
        self.assertEqual([c['title'] for c in book['chapters']],
                         ['ACT I · THE NURSERY', 'ACT II · SCENE 1 · THE SHIP', 'Scene 2'])
        self.assertNotIn('tidings', json.dumps(self.service.book_chapters(book)))

    def test_admin_reads_every_chapter_and_progress_only_moves_forward(self):
        chapter = self.service.read_chapter(self.bid, 3)
        self.assertEqual(chapter['title'], 'Scene 2')
        self.assertTrue(chapter['paragraphs'][0].startswith('scene two'))
        self.assertEqual(self.service.finish_chapter(self.bid, 2), 2)
        self.assertEqual(self.service.finish_chapter(self.bid, 1), 2)

    def test_visitors_get_chapter_one_as_a_preview(self):
        self.service.session.logout()
        self.assertEqual(self.service.read_chapter(self.bid, 1)['number'], 1)
        with self.assertRaisesRegex(ValueError, 'preview'):
            self.service.read_chapter(self.bid, 2)
        with self.assertRaises(ValueError):
            self.service.finish_chapter(self.bid, 2)


class DemoAssetTests(unittest.TestCase):
    def test_seed_gives_demo_books_bundled_covers_and_texts_once(self):
        service = BookNest(Path(tempfile.mkdtemp()) / 'store')
        populate(service)
        self.assertEqual(add_demo_assets(service), 32)
        books = {b['id']: b for b in service.store.snapshot()['books']}
        self.assertTrue(all(b['cover'] and '\\' not in b['cover'] for b in books.values()))
        self.assertEqual(sum(bool(b.get('text')) for b in books.values()), 14)
        self.assertEqual(len(books['book-3']['chapters']), 12)          # Sherlock Holmes stories
        self.assertEqual(add_demo_assets(service), 0)                    # Nothing left to fill in.
        populate(service)
        self.assertEqual(len(service.store.snapshot()['books']), 32)     # No duplicates on re-seed.


if __name__ == '__main__':
    unittest.main()
