from django.conf import settings
from django.contrib.gis.geos import Point
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import AccessToken

from exchange_points.models import Address, ExchangePoint
from users.models import User

from .models import PointAuditLog, PointMember

ME = '/api/v1/me'
APPLICATIONS = '/api/v1/organizer/point-applications'


class RoleAssignmentTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = User.objects.create_user(
            email='admin@example.test', username='admin', role=User.Role.ADMIN, is_staff=True,
        )
        cls.staff = User.objects.create_user(email='staff@example.test', username='staff', is_staff=True)
        cls.member = User.objects.create_user(email='member@example.test', username='member')
        cls.manager = User.objects.create_user(
            email='manager@example.test', username='manager', role=User.Role.ORGANIZER,
        )
        address = Address.objects.create(
            city='Екатеринбург', street='Первая', building='1', location=Point(60.6, 56.8, srid=4326),
        )
        cls.point = ExchangePoint.objects.create(title='Пункт', address=address)
        PointMember.objects.create(point=cls.point, user=cls.manager, role=PointMember.Role.ORGANIZER)
        cls.account_role = f'/api/v1/users/{cls.member.pk}/role'
        cls.inventory = f'/api/v1/organizer/points/{cls.point.pk}/inventory'
        cls.membership = f'/api/v1/organizer/points/{cls.point.pk}/members/{cls.member.pk}'

    def authenticate(self, actor):
        self.client.cookies[settings.AUTH_COOKIE_ACCESS] = str(AccessToken.for_user(actor))

    def test_role_management_requires_administrator(self):
        self.assertEqual(self.client.patch(self.account_role, {'role': 'organizer'}).status_code, 401)
        self.assertEqual(self.client.delete(self.membership).status_code, 401)

        for actor in (self.member, self.manager, self.staff):
            with self.subTest(actor=actor.username):
                self.authenticate(actor)
                self.assertFalse(self.client.get(ME).data['can_manage_roles'])
                self.assertEqual(self.client.patch(self.account_role, {'role': 'organizer'}).status_code, 403)
                self.assertEqual(self.client.put(self.membership, {'role': 'volunteer'}).status_code, 403)
                self.assertEqual(self.client.delete(self.membership).status_code, 403)

        self.authenticate(self.admin)
        self.assertTrue(self.client.get(ME).data['can_manage_roles'])

    def test_account_role_changes_application_permission_with_existing_cookie(self):
        self.authenticate(self.member)
        member_cookie = self.client.cookies[settings.AUTH_COOKIE_ACCESS].value
        self.assertEqual(self.client.post(APPLICATIONS, {}).status_code, 403)

        self.authenticate(self.admin)
        response = self.client.patch(self.account_role, {'role': 'organizer'})
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data, {'id': self.member.pk, 'role': 'organizer'})

        self.client.cookies[settings.AUTH_COOKIE_ACCESS] = member_cookie
        self.assertEqual(self.client.get(ME).data['role'], 'organizer')
        self.assertEqual(self.client.get(ME).data['point_roles'], [])
        self.assertEqual(self.client.post(APPLICATIONS, {}).status_code, 400)

        self.authenticate(self.admin)
        self.assertEqual(self.client.patch(self.account_role, {'role': 'user'}).status_code, 200)
        self.client.cookies[settings.AUTH_COOKIE_ACCESS] = member_cookie
        self.assertEqual(self.client.get(ME).data['role'], 'user')
        self.assertEqual(self.client.post(APPLICATIONS, {}).status_code, 403)

    def test_account_role_endpoint_rejects_privileged_roles_and_protects_staff(self):
        self.authenticate(self.admin)
        for role in ('admin', 'moderator', 'volunteer'):
            with self.subTest(role=role):
                self.assertEqual(self.client.patch(self.account_role, {'role': role}).status_code, 400)
        self.assertEqual(self.client.patch(self.account_role, {}).status_code, 400)
        staff_role = f'/api/v1/users/{self.staff.pk}/role'
        self.assertEqual(self.client.patch(staff_role, {'role': 'organizer'}).status_code, 400)
        self.member.anonymize()
        self.assertEqual(self.client.patch(self.account_role, {'role': 'organizer'}).status_code, 404)

    def test_user_list_marks_accounts_eligible_for_organizer_role_changes(self):
        superuser = User.objects.create_superuser(
            email='superuser@example.test', username='superuser', password=None,
        )
        moderator = User.objects.create_user(
            email='moderator@example.test', username='moderator', role=User.Role.MODERATOR,
        )
        inactive = User.objects.create_user(
            email='inactive@example.test', username='inactive', is_active=False,
        )

        self.authenticate(superuser)
        self.assertTrue(self.client.get(ME).data['can_manage_roles'])
        response = self.client.get('/api/v1/users/')
        self.assertEqual(response.status_code, 200, response.data)
        users = {user['id']: user for user in response.data['results']}
        self.assertEqual(users[superuser.pk]['role'], 'user')
        for target in (self.member, self.manager):
            with self.subTest(target=target.username):
                self.assertTrue(users[target.pk]['organizer_role_editable'])
        for target in (superuser, self.admin, self.staff, moderator, inactive):
            with self.subTest(target=target.username):
                self.assertFalse(users[target.pk]['organizer_role_editable'])

        protected = self.client.patch(f'/api/v1/users/{superuser.pk}/role', {'role': 'organizer'})
        self.assertEqual(protected.status_code, 400, protected.data)
        allowed = self.client.patch(self.account_role, {'role': 'organizer'}, format='json')
        self.assertEqual(allowed.status_code, 200, allowed.data)
        self.assertEqual(allowed.data, {'id': self.member.pk, 'role': 'organizer'})

    def test_point_role_can_be_assigned_changed_and_revoked(self):
        for role in ('volunteer', 'organizer'):
            self.authenticate(self.admin)
            for _ in range(2):
                response = self.client.put(self.membership, {'role': role})
                self.assertEqual(response.status_code, 200, response.data)
                self.assertEqual(response.data, {'point': self.point.pk, 'user': self.member.pk, 'role': role})

            self.authenticate(self.member)
            self.assertEqual(self.client.get(ME).data['point_roles'], [{'point': self.point.pk, 'role': role}])
            self.assertEqual(self.client.get(ME).data['role'], 'user')
            self.assertEqual(self.client.get(self.inventory).status_code, 200 if role == 'organizer' else 403)

        self.authenticate(self.admin)
        for _ in range(2):
            self.assertEqual(self.client.delete(self.membership).status_code, 204)
        self.authenticate(self.member)
        self.assertEqual(self.client.get(ME).data['point_roles'], [])
        self.assertEqual(self.client.get(self.inventory).status_code, 403)
        self.assertEqual(PointAuditLog.objects.filter(action='point.member.assigned').count(), 2)
        self.assertEqual(PointAuditLog.objects.filter(action='point.member.removed').count(), 1)

    def test_point_role_requires_active_user_and_existing_point(self):
        self.authenticate(self.admin)
        self.assertEqual(self.client.put(self.membership, {'role': 'admin'}).status_code, 400)
        missing_point = f'/api/v1/organizer/points/999999/members/{self.member.pk}'
        self.assertEqual(self.client.put(missing_point, {'role': 'volunteer'}).status_code, 404)
        self.member.anonymize()
        self.assertEqual(self.client.put(self.membership, {'role': 'volunteer'}).status_code, 404)
