from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from Auth.models import AdminAccess

User = get_user_model()


class SaUserPortalAccessTests(TestCase):
    def setUp(self):
        self.client = Client(HTTP_HOST='localhost')
        self.superuser = User.objects.create_superuser(
            username='sa_root',
            email='sa@example.com',
            password='Password123!',
        )

    def test_sa_user_forms_include_lab_and_library_admin_options(self):
        self.client.force_login(self.superuser)

        add_resp = self.client.get('/sa/auth/user/add/')
        self.assertEqual(add_resp.status_code, 200)
        self.assertContains(add_resp, 'name="is_lab_admin"')
        self.assertContains(add_resp, 'name="is_library_admin"')

        create_resp = self.client.post(
            '/sa/auth/user/add/',
            {
                'username': 'lab_only_user',
                'password_1': 'ComplexPass123!',
                'password_2': 'ComplexPass123!',
                'password1': 'ComplexPass123!',
                'password2': 'ComplexPass123!',
                'is_lab_admin': 'on',
            },
        )
        self.assertEqual(create_resp.status_code, 302)

        created_user = User.objects.get(username='lab_only_user')
        self.assertTrue(created_user.admin_access.is_lab_admin)
        self.assertFalse(created_user.admin_access.is_library_admin)

        change_resp = self.client.get(f'/sa/auth/user/{created_user.pk}/change/')
        self.assertEqual(change_resp.status_code, 200)
        self.assertContains(change_resp, 'name="is_lab_admin"')
        self.assertContains(change_resp, 'name="is_library_admin"')

        list_resp = self.client.get('/sa/auth/user/')
        self.assertEqual(list_resp.status_code, 200)
        self.assertContains(list_resp, 'Lab Admin')
        self.assertContains(list_resp, 'Library Admin')


class PortalAccessControlTests(TestCase):
    def setUp(self):
        self.client = Client(HTTP_HOST='localhost')
        self.superuser = User.objects.create_superuser(
            username='superadmin',
            email='super@example.com',
            password='Password123!',
        )
        self.lab_admin = User.objects.create_user(
            username='labadmin',
            password='Password123!',
        )
        AdminAccess.objects.create(
            user=self.lab_admin,
            is_lab_admin=True,
            is_library_admin=False,
        )

        self.library_admin = User.objects.create_user(
            username='libadmin',
            password='Password123!',
        )
        AdminAccess.objects.create(
            user=self.library_admin,
            is_lab_admin=False,
            is_library_admin=True,
        )

        self.both_admin = User.objects.create_user(
            username='bothadmin',
            password='Password123!',
        )
        AdminAccess.objects.create(
            user=self.both_admin,
            is_lab_admin=True,
            is_library_admin=True,
        )

        self.no_role_user = User.objects.create_user(
            username='norole',
            password='Password123!',
        )

    def test_lab_admin_login_redirect_and_portal_isolation(self):
        login_resp = self.client.post(
            reverse('login'),
            {'username': 'labadmin', 'password': 'Password123!'},
        )
        self.assertRedirects(login_resp, reverse('lab:dashboard'))

        lab_resp = self.client.get(reverse('lab:dashboard'))
        self.assertEqual(lab_resp.status_code, 200)
        self.assertNotContains(lab_resp, 'Switch to Library Admin')
        self.assertNotContains(lab_resp, 'Switch to Library Dashboard')

        lib_resp = self.client.get(reverse('home'))
        self.assertEqual(lib_resp.status_code, 403)
        self.assertContains(lib_resp, 'Library Admin', status_code=403)

    def test_library_admin_login_redirect_and_portal_isolation(self):
        login_resp = self.client.post(
            reverse('login'),
            {'username': 'libadmin', 'password': 'Password123!'},
        )
        self.assertRedirects(login_resp, reverse('home'))

        lib_resp = self.client.get(reverse('home'))
        self.assertEqual(lib_resp.status_code, 200)
        self.assertNotContains(lib_resp, 'Switch to Lab Admin')

        lab_resp = self.client.get(reverse('lab:dashboard'))
        self.assertEqual(lab_resp.status_code, 403)
        self.assertContains(lab_resp, 'Lab Admin', status_code=403)

    def test_ajax_denied_returns_json_403(self):
        self.client.force_login(self.library_admin)
        resp = self.client.post(
            reverse('lab:row_create'),
            {'name': 'Row X'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(resp.json()['success'], False)

    def test_dual_role_and_superuser_access_both_portals(self):
        for user in (self.both_admin, self.superuser):
            self.client.force_login(user)
            lib_resp = self.client.get(reverse('home'))
            self.assertEqual(lib_resp.status_code, 200)
            self.assertContains(lib_resp, 'Switch to Lab Admin')

            lab_resp = self.client.get(reverse('lab:dashboard'))
            self.assertEqual(lab_resp.status_code, 200)
            self.assertContains(lab_resp, 'Switch to Library Admin')

    def test_user_without_portal_role_cannot_login_to_portals(self):
        login_resp = self.client.post(
            reverse('login'),
            {'username': 'norole', 'password': 'Password123!'},
        )
        self.assertEqual(login_resp.status_code, 403)
        self.assertContains(login_resp, 'does not have Lab Admin or Library Admin access', status_code=403)
