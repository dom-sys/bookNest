"""RAG routing over data/rag/*.md and picture search over covers and figures."""
import random
import tempfile
import unittest
from pathlib import Path

from booknest.ai import Assistant, load_rag_documents, DEFAULT_RAG_DIR
from booknest.seed import populate
from booknest.services import BookNest


class RagRoutingTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.service = BookNest(directory.name)
        populate(self.service)
        self.assistant = Assistant(self.service, generate=False)

    def first_line(self, question):
        return self.assistant.chat(question).splitlines()[0]

    def test_rag_files_are_split_into_sections(self):
        sources = [source for source, _ in load_rag_documents(DEFAULT_RAG_DIR)]
        self.assertIn('store.md › VIP promotion and discount', sources)
        self.assertIn('team.md › Team overview', sources)

    def test_store_and_team_questions_use_rag_files(self):
        self.assertIn('store.md › VIP promotion and discount', self.first_line('How does VIP promotion work?'))
        self.assertIn('team.md', self.first_line('Who is on the BookNest team?'))
        self.assertIn('team.md › Nathan Chen', self.first_line('What does Nathan Chen work on?'))

    def test_who_built_questions_go_to_team_and_how_questions_to_store(self):
        self.assertIn('team.md › Rawnak Ahmed', self.first_line('Who built Ask-the-Book?'))
        self.assertIn('store.md › Ask-the-Book', self.first_line('How does Ask-the-Book work?'))
        self.assertIn('store.md › VIP promotion', self.first_line('Do VIP members get a discount?'))
        self.assertIn('store.md › Balances', self.first_line('What happens if I cannot afford my cart?'))

    def test_unrelated_question_is_not_labeled_rag(self):
        line = self.first_line('What is the capital of France?')
        self.assertNotIn('RAG', line)
        self.assertIn('LLM', line)

    def test_store_questions_with_account_words_are_not_lookups(self):
        self.assertNotIn('access policy', self.first_line('How do VIP accounts work?'))
        self.assertNotIn('access policy', self.first_line('Are there any sales on mystery books?'))

    def test_finance_and_own_account_questions_stay_protected(self):
        self.assertIn('only to the administrator', self.assistant.chat('Show me the total sales report'))
        self.assertIn('Log in as a customer', self.assistant.chat("What's my balance?"))


class PictureSearchTests(unittest.TestCase):
    def setUp(self):
        from PIL import Image
        self.Image = Image
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.service = BookNest(self.root / 'store')
        self.service.setup_admin('test-passphrase-123')
        self.service.recover_admin('test-passphrase-123')
        self.images = {}
        for i in range(6):
            path = self.root / f'cover{i}.png'
            self.make_picture(i).save(path)
            self.images[i] = path
        self.figure = self.root / 'figure.png'
        self.make_picture(99).save(self.figure)
        self.ids = {}
        for i in range(6):
            fields = {'title': f'Book {i}', 'author': 'A', 'category': 'Test', 'year': '2000',
                      'price': '5', 'cover': str(self.images[i]),
                      'figures': [str(self.figure)] if i == 4 else []}
            self.ids[i] = self.service.save_book(fields)

    def make_picture(self, seed):
        """A distinct blocky 'cover' per seed."""
        rng = random.Random(seed)
        image = self.Image.new('RGB', (180, 260))
        for x in range(0, 180, 30):
            for y in range(0, 260, 26):
                shade = rng.randrange(256)
                image.paste((shade, rng.randrange(256), 255 - shade), (x, y, x + 30, y + 26))
        return image

    def search(self, path):
        books, _ = self.service.catalog(picture=str(path))
        return [b['id'] for b in books]

    def test_exact_cover_is_first(self):
        for i in range(6):
            self.assertEqual(self.search(self.images[i])[0], self.ids[i])

    def test_resized_jpeg_copy_still_matches(self):
        copy = self.root / 'photo.jpg'
        with self.Image.open(self.images[2]) as image:
            image.resize((90, 130)).save(copy, quality=60)
        self.assertEqual(self.search(copy)[0], self.ids[2])

    def test_internal_figure_finds_its_book(self):
        self.assertEqual(self.search(self.figure)[0], self.ids[4])

    def test_unrelated_picture_shows_only_a_few_nearest(self):
        other = self.root / 'other.png'
        self.make_picture(1234).save(other)
        self.assertLessEqual(len(self.search(other)), 3)
