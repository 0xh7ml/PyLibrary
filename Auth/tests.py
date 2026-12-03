from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse

from Auth.middleware import LAB_SESSION_COOKIE, LIBRARY_SESSION_COOKIE
from Auth.models import AdminAccess

User = get_user_model()


class SiteRoutingAndLandingPageTests(TestCase):
    def setUp(self):
        self.client = Client(HTTP_HOST='localhost')

    def test_landing_page_has_portal_links_and_creator_info(self):
        resp = self.client.get('/')
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, '/library/')
        self.assertContains(resp, '/library/admin/')
        self.assertContains(resp, '/lab/')
        self.assertContains(resp, '/lab/admin/')
        self.assertContains(resp, '/admin/')
        self.assertContains(resp, 'Md. Taher Bin Omar Hijbullah')
        self.assertContains(resp, 'Md. Kamrul Islam Saikat')

    def test_public_library_and_lab_routes_respond_200(self):
        self.assertEqual(self.client.get('/library/').status_code, 200)
        self.assertEqual(self.client.get('/library/service-monitor/').status_code, 200)
        self.assertEqual(self.client.get('/lab/').status_code, 200)
        self.assertEqual(self.client.get('/admin/login/').status_code, 200)
        self.assertEqual(self.client.get('/lab/admin/login/').status_code, 200)
        self.assertEqual(self.client.get('/library/admin/login/').status_code, 200)


class MainAdminUserPortalAccessTests(TestCase):
    def setUp(self):
        self.client = Client(HTTP_HOST='localhost')
        self.superuser = User.objects.create_superuser(
            username='sa_root',
            email='sa@example.com',
            password='Password123!',
        )

    def test_main_admin_user_forms_include_lab_and_library_admin_options(self):
        self.client.force_login(self.superuser)

        admin_home = self.client.get('/admin/')
        self.assertEqual(admin_home.status_code, 200)

        add_resp = self.client.get('/admin/auth/user/add/')
        self.assertEqual(add_resp.status_code, 200)
        self.assertContains(add_resp, 'name="is_lab_admin"')
        self.assertContains(add_resp, 'name="is_library_admin"')

        create_resp = self.client.post(
            '/admin/auth/user/add/',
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

        change_resp = self.client.get(f'/admin/auth/user/{created_user.pk}/change/')
        self.assertEqual(change_resp.status_code, 200)
        self.assertContains(change_resp, 'name="is_lab_admin"')
        self.assertContains(change_resp, 'name="is_library_admin"')

        list_resp = self.client.get('/admin/auth/user/')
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

    def test_simultaneous_lab_library_and_super_admin_sessions_in_same_browser(self):
        # 1. Log in as Lab Admin in tab 1
        lab_login = self.client.post(
            reverse('lab:login'),
            {'username': 'labadmin', 'password': 'Password123!'},
        )
        self.assertRedirects(lab_login, '/lab/admin/')
        self.assertIn(LAB_SESSION_COOKIE, self.client.cookies)

        # 2. Opening Library Admin in tab 2 redirects to Library Login instead of 403
        unauth_lib = self.client.get('/library/admin/')
        self.assertRedirects(unauth_lib, '/library/admin/login/?next=/library/admin/')

        # 3. Log in as Library Admin in tab 2
        lib_login = self.client.post(
            reverse('library_login'),
            {'username': 'libadmin', 'password': 'Password123!'},
        )
        self.assertRedirects(lib_login, '/library/admin/')
        self.assertIn(LIBRARY_SESSION_COOKIE, self.client.cookies)

        # 4. Log in as Super Admin in tab 3 (/admin/)
        self.client.force_login(self.superuser)

        # 5. All three sessions stay active simultaneously in the same browser
        lab_dash = self.client.get('/lab/admin/')
        self.assertEqual(lab_dash.status_code, 200)
        self.assertContains(lab_dash, 'Labadmin')

        lib_dash = self.client.get('/library/admin/')
        self.assertEqual(lib_dash.status_code, 200)
        self.assertContains(lib_dash, 'Libadmin')

        sa_dash = self.client.get('/admin/')
        self.assertEqual(sa_dash.status_code, 200)

        # 6. Logging out of Lab Admin only logs out Lab Admin
        lab_out = self.client.post(reverse('lab:logout'))
        self.assertRedirects(lab_out, '/lab/admin/login/')

        self.assertRedirects(self.client.get('/lab/admin/'), '/lab/admin/login/?next=/lab/admin/')
        self.assertEqual(self.client.get('/library/admin/').status_code, 200)
        self.assertEqual(self.client.get('/admin/').status_code, 200)

    def test_lab_admin_cannot_login_to_library_portal_and_vice_versa(self):
        resp_lib = self.client.post(
            reverse('library_login'),
            {'username': 'labadmin', 'password': 'Password123!'},
        )
        self.assertEqual(resp_lib.status_code, 403)
        self.assertContains(resp_lib, 'does not have Library Admin access', status_code=403)

        resp_lab = self.client.post(
            reverse('lab:login'),
            {'username': 'libadmin', 'password': 'Password123!'},
        )
        self.assertEqual(resp_lab.status_code, 403)
        self.assertContains(resp_lab, 'does not have Lab Admin access', status_code=403)

    def test_auth_login_redirects_each_role_to_its_portal(self):
        c1 = Client(HTTP_HOST='localhost')
        r1 = c1.post(reverse('login'), {'username': 'labadmin', 'password': 'Password123!'})
        self.assertRedirects(r1, '/lab/admin/')
        self.assertEqual(c1.get('/lab/admin/').status_code, 200)

        c2 = Client(HTTP_HOST='localhost')
        r2 = c2.post(reverse('login'), {'username': 'libadmin', 'password': 'Password123!'})
        self.assertRedirects(r2, '/library/admin/')
        self.assertEqual(c2.get('/library/admin/').status_code, 200)
        self.assertEqual(c2.get(reverse('library:student_list')).status_code, 200)

    def test_ajax_unauthenticated_or_denied_returns_expected_status(self):
        self.client.post(
            reverse('library_login'),
            {'username': 'libadmin', 'password': 'Password123!'},
        )
        # Library Admin has no Lab session -> redirected to lab:login
        resp = self.client.post(
            reverse('lab:row_create'),
            {'name': 'Row X'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(resp.status_code, 302)

    def test_dual_role_and_superuser_access_both_portals(self):
        for user in (self.both_admin, self.superuser):
            c = Client(HTTP_HOST='localhost')
            c.post(reverse('library_login'), {'username': user.username, 'password': 'Password123!'})
            c.post(reverse('lab:login'), {'username': user.username, 'password': 'Password123!'})

            lib_resp = c.get('/library/admin/')
            self.assertEqual(lib_resp.status_code, 200)
            self.assertContains(lib_resp, 'Switch to Lab Admin')

            lab_resp = c.get('/lab/admin/')
            self.assertEqual(lab_resp.status_code, 200)
            self.assertContains(lab_resp, 'Switch to Library Admin')

    def test_user_without_portal_role_cannot_login_to_portals(self):
        login_resp = self.client.post(
            reverse('login'),
            {'username': 'norole', 'password': 'Password123!'},
        )
        self.assertEqual(login_resp.status_code, 403)
        self.assertContains(login_resp, 'does not have Lab Admin or Library Admin access', status_code=403)
