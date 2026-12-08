from django.conf import settings
from django.contrib.gis.geos import Point
from django.urls import reverse
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import AccessToken

from exchange_points.models import Address, ExchangePoint
from items.models import ItemType
from users.models import User

from .models import PointApplication, PointMember

APPLICATIONS = '/api/v1/organizer/point-applications'
ME = '/api/v1/me'
POINTS = '/api/v1/exchangePoints'


class PointApplicationTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.organizer = User.objects.create_user(
            email='organizer@example.test', username='organizer', role=User.Role.ORGANIZER,
        )
        cls.volunteer = User.objects.create_user(email='volunteer@example.test', username='volunteer')
        cls.member = User.objects.create_user(email='member@example.test', username='member')
        cls.admin = User.objects.create_superuser(
            email='staff@example.test', username='staff', password='Password-12345', role=User.Role.ADMIN,
        )
        address = Address.objects.create(
            city='Екатеринбург', street='Первая', building='1', location=Point(60.6, 56.8, srid=4326),
        )
        cls.point = ExchangePoint.objects.create(title='Первый пункт', address=address)
        PointMember.objects.create(point=cls.point, user=cls.volunteer, role=PointMember.Role.VOLUNTEER)
        cls.item_type = ItemType.objects.get(title='Детская одежда')
        cls.proposed_point = {
            'title': 'Пункт на второй улице',
            'address': {'city': 'Екатеринбург', 'street': 'Вторая', 'building': '2',
                        'latitude': 56.8, 'longitude': 60.6},
            'opening_hours': {'mon': [{'from': '10:00', 'to': '18:00'}]},
            'formats': ['free'],
            'item_type_ids': [cls.item_type.pk],
        }

    def authenticate(self, actor):
        self.client.cookies[settings.AUTH_COOKIE_ACCESS] = str(AccessToken.for_user(actor))

    def submit(self):
        self.authenticate(self.organizer)
        response = self.client.post(APPLICATIONS, self.proposed_point, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        return response.data

    def review_in_admin(self, application, action):
        self.client.force_login(self.admin)
        response = self.client.post(reverse('admin:organizer_pointapplication_changelist'), {
            'action': action,
            '_selected_action': [application],
        }, format='multipart')
        self.assertEqual(response.status_code, 302)

    def test_me_shows_account_and_point_roles_and_prevents_self_promotion(self):
        self.authenticate(self.volunteer)
        profile = self.client.get(ME).data
        self.assertEqual(profile['role'], 'user')
        self.assertEqual(profile['point_roles'], [{'point': self.point.pk, 'role': 'volunteer'}])
        response = self.client.patch(ME, {'role': 'organizer', 'point_roles': []}, format='json')
        self.assertEqual(response.data['role'], 'user')
        self.assertEqual(response.data['point_roles'], profile['point_roles'])

        self.authenticate(self.organizer)
        profile = self.client.get(ME).data
        self.assertEqual(profile['role'], 'organizer')
        self.assertEqual(profile['point_roles'], [])

    def test_only_organizer_account_can_apply_using_auth_cookie(self):
        self.assertEqual(self.client.post(APPLICATIONS, self.proposed_point, format='json').status_code, 401)
        for actor in (self.member, self.volunteer, self.admin):
            with self.subTest(role=actor.role, email=actor.email):
                self.authenticate(actor)
                self.assertEqual(self.client.post(APPLICATIONS, self.proposed_point, format='json').status_code, 403)
        self.assertEqual(self.submit()['status'], 'pending')

        User.objects.filter(pk=self.organizer.pk).update(role=User.Role.USER)
        self.assertEqual(self.client.post(APPLICATIONS, self.proposed_point, format='json').status_code, 403)

    def test_pending_application_stays_private_and_input_is_validated(self):
        result = self.submit()
        self.assertIsNone(result['point'])
        self.assertEqual(result['point_data']['address']['latitude'], 56.8)
        self.assertFalse(ExchangePoint.objects.filter(title=self.proposed_point['title']).exists())
        applications = self.client.get(APPLICATIONS)
        self.assertEqual(applications.data['count'], 1)
        self.assertIn('no-store', applications['Cache-Control'])
        response = self.client.post(APPLICATIONS, {'title': 'Пункт без адреса'}, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(PointApplication.objects.count(), 1)

        self.authenticate(self.member)
        self.assertEqual(self.client.get(APPLICATIONS).data['results'], [])

    def test_admin_approval_publishes_one_point_and_grants_its_membership(self):
        application_id = self.submit()['id']
        self.review_in_admin(application_id, 'approve_applications')
        self.review_in_admin(application_id, 'approve_applications')

        application = PointApplication.objects.get(pk=application_id)
        self.assertEqual(application.status, PointApplication.Status.APPROVED)
        point = application.point
        self.assertEqual(point.verified_by, self.admin)
        self.assertEqual(point.status, ExchangePoint.Status.ACTIVE)
        self.assertEqual(point.opening_hours, self.proposed_point['opening_hours'])
        self.assertEqual(list(point.item_types.all()), [self.item_type])
        self.assertEqual(ExchangePoint.objects.filter(title=point.title).count(), 1)
        self.assertEqual(self.client.get(f'{POINTS}/{point.pk}').status_code, 200)
        self.assertEqual(self.client.get(APPLICATIONS).data['results'][0]['point'], point.pk)
        self.assertEqual(self.client.get(ME).data['point_roles'], [{'point': point.pk, 'role': 'organizer'}])
        self.assertEqual(self.client.get(f'/api/v1/organizer/points/{point.pk}/inventory').status_code, 200)
        self.assertEqual(self.client.get(f'/api/v1/organizer/points/{self.point.pk}/inventory').status_code, 403)

    def test_admin_rejection_leaves_point_unpublished(self):
        application_id = self.submit()['id']
        self.review_in_admin(application_id, 'reject_applications')

        application = PointApplication.objects.get(pk=application_id)
        self.assertEqual(application.status, PointApplication.Status.REJECTED)
        self.assertEqual(application.reviewed_by, self.admin)
        self.assertIsNotNone(application.reviewed_at)
        self.assertIsNone(application.point)
        self.assertEqual(ExchangePoint.objects.count(), 1)
