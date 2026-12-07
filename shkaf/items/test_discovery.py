from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework.test import APITestCase

from .models import Item, ItemType, ItemView

RECOMMENDED = '/api/v1/items/recommended'
HISTORY = '/api/v1/me/recently-viewed'


class ItemDiscoveryTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        user_model = get_user_model()
        cls.owner = user_model.objects.create_user(email='owner@example.test', username='owner')
        cls.viewer = user_model.objects.create_user(email='viewer@example.test', username='viewer')
        cls.books = ItemType.objects.get(title='Книги')
        cls.shoes = ItemType.objects.get(title='Обувь')

    def make_item(self, item_type, **kwargs):
        defaults = {
            'owner': self.owner,
            'title': item_type.title,
            'status': Item.Status.ACTIVE,
            'condition': Item.Condition.GOOD,
            'exchange_format': Item.ExchangeFormat.FREE,
        }
        return Item.objects.create(item_type=item_type, **(defaults | kwargs))

    def ids(self, response):
        self.assertEqual(response.status_code, 200, response.data)
        return [item['id'] for item in response.data['results']]

    def test_guest_gets_recent_active_items_with_pagination(self):
        old = self.make_item(self.books)
        new = self.make_item(self.shoes)
        for item_status in (Item.Status.DRAFT, Item.Status.RESERVED, Item.Status.GIVEN, Item.Status.ARCHIVED):
            self.make_item(self.books, status=item_status)
        self.make_item(self.shoes, deleted_at=timezone.now())

        first = self.client.get(RECOMMENDED, {'page_size': 1})
        second = self.client.get(RECOMMENDED, {'page_size': 1, 'page': 2})
        self.assertEqual(self.ids(first), [new.pk])
        self.assertEqual(self.ids(second), [old.pk])
        self.assertEqual(first.data['count'], 2)
        self.assertIn('no-store', first['Cache-Control'])

    def test_personalization_uses_own_history_and_excludes_own_listings(self):
        book = self.make_item(self.books)
        shoes = self.make_item(self.shoes)
        own = self.make_item(self.shoes, owner=self.viewer)
        self.client.force_authenticate(self.viewer)
        self.assertEqual(self.ids(self.client.get(RECOMMENDED)), [shoes.pk, book.pk])

        self.client.get(f'/api/v1/items/{book.pk}')
        self.assertEqual(self.ids(self.client.get(RECOMMENDED)), [book.pk, shoes.pk])
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.ids(self.client.get(RECOMMENDED)), [own.pk])

    def test_related_items_have_same_type_and_exclude_reference(self):
        reference = self.make_item(self.books)
        similar = self.make_item(self.books)
        self.make_item(self.shoes)
        draft = self.make_item(self.books, status=Item.Status.DRAFT)

        self.assertEqual(self.ids(self.client.get(RECOMMENDED, {'item_id': reference.pk})), [similar.pk])
        self.assertEqual(self.client.get(RECOMMENDED, {'item_id': 'bad'}).status_code, 400)
        self.assertEqual(self.client.get(RECOMMENDED, {'item_id': draft.pk}).status_code, 404)

    def test_history_is_private_deduplicated_and_ordered(self):
        book = self.make_item(self.books)
        shoes = self.make_item(self.shoes)
        self.client.get(f'/api/v1/items/{book.pk}')
        self.assertEqual(self.client.get(HISTORY).status_code, 401)
        self.assertFalse(ItemView.objects.exists())

        self.client.force_authenticate(self.viewer)
        self.client.head(f'/api/v1/items/{book.pk}')
        self.assertFalse(ItemView.objects.exists())
        for item in (book, shoes, book):
            self.assertEqual(self.client.get(f'/api/v1/items/{item.pk}').status_code, 200)
        history = self.client.get(HISTORY)
        self.assertEqual(self.ids(history), [book.pk, shoes.pk])
        self.assertEqual(history.data['count'], 2)
        self.assertIn('viewed_at', history.data['results'][0])
        self.assertIn('no-store', history['Cache-Control'])
        self.assertEqual(ItemView.objects.filter(user=self.viewer, item=book).count(), 1)

        another_viewer = get_user_model().objects.create_user(email='other@example.test', username='other')
        self.client.force_authenticate(another_viewer)
        self.assertEqual(self.ids(self.client.get(HISTORY)), [])
        self.client.get(f'/api/v1/items/{book.pk}')
        self.assertEqual(self.ids(self.client.get(HISTORY)), [book.pk])
        self.client.force_authenticate(self.viewer)
        self.assertEqual(self.ids(self.client.get(HISTORY)), [book.pk, shoes.pk])

    def test_history_hides_unpublished_items_and_skips_own_listings(self):
        book = self.make_item(self.books)
        own = self.make_item(self.shoes, owner=self.viewer)
        self.client.force_authenticate(self.viewer)
        self.client.get(f'/api/v1/items/{book.pk}')
        self.client.get(f'/api/v1/items/{own.pk}')
        self.assertEqual(ItemView.objects.filter(user=self.viewer).count(), 1)

        book.status = Item.Status.ARCHIVED
        book.save(update_fields=['status'])
        self.assertEqual(self.ids(self.client.get(HISTORY)), [])
        self.assertEqual(self.client.get(f'/api/v1/items/{book.pk}').status_code, 404)

    def test_deleting_account_removes_history(self):
        book = self.make_item(self.books)
        self.client.force_authenticate(self.viewer)
        self.client.get(f'/api/v1/items/{book.pk}')
        self.assertTrue(ItemView.objects.filter(user=self.viewer).exists())
        self.assertEqual(self.client.delete('/api/v1/me').status_code, 204)
        self.assertFalse(ItemView.objects.filter(user=self.viewer).exists())

        # Запрос мог пройти аутентификацию до удаления аккаунта.
        self.assertEqual(self.client.get(f'/api/v1/items/{book.pk}').status_code, 200)
        self.assertFalse(ItemView.objects.filter(user=self.viewer).exists())
