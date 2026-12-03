from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from Auth.models import AdminAccess
from Tickets.models import Ticket

User = get_user_model()


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class TicketViewsTests(TestCase):
    def setUp(self):
        self.client = Client(HTTP_HOST='localhost')
        self.library_admin = User.objects.create_user(
            username='ticket_admin',
            password='Password123!',
        )
        AdminAccess.objects.create(
            user=self.library_admin,
            is_lab_admin=False,
            is_library_admin=True,
        )
        self.client.post(
            reverse('library_login'),
            {'username': 'ticket_admin', 'password': 'Password123!'},
        )

    def test_ticket_add_renders_title_and_validates_input(self):
        get_resp = self.client.get(reverse('ticket_add'))
        self.assertEqual(get_resp.status_code, 200)
        self.assertContains(get_resp, 'name="title"')

        invalid_resp = self.client.post(
            reverse('ticket_add'),
            {'title': '', 'issue_type': 'invalid_type', 'description': 'Broken PC'},
        )
        self.assertEqual(invalid_resp.status_code, 400)
        self.assertEqual(Ticket.objects.count(), 0)

        valid_resp = self.client.post(
            reverse('ticket_add'),
            {'title': 'Monitor flickering', 'issue_type': 'pc_issue', 'description': 'PC-04 screen flickers'},
        )
        self.assertRedirects(valid_resp, reverse('ticket_list'))
        ticket = Ticket.objects.get()
        self.assertEqual(ticket.title, 'Monitor flickering')
        self.assertEqual(ticket.issue_type, 'pc_issue')

    def test_ticket_list_paginates_15_per_page(self):
        for idx in range(18):
            Ticket.objects.create(
                title=f'Issue {idx + 1}',
                issue_type='pc_issue',
                description=f'Details {idx + 1}',
            )

        page1 = self.client.get(reverse('ticket_list'))
        self.assertEqual(page1.status_code, 200)
        self.assertEqual(len(page1.context['data']), 15)
        self.assertContains(page1, 'Page 1 of 2')

        page2 = self.client.get(reverse('ticket_list'), {'page': 2})
        self.assertEqual(page2.status_code, 200)
        self.assertEqual(len(page2.context['data']), 3)
        self.assertContains(page2, 'Page 2 of 2')

    def test_ticket_edit_validates_and_updates(self):
        ticket = Ticket.objects.create(
            title='Keyboard issue',
            issue_type='pc_issue',
            description='Spacebar stuck',
            status='open',
        )

        bad_resp = self.client.post(
            reverse('ticket_edit', args=[ticket.id]),
            {'title': 'Keyboard issue', 'issue_type': 'pc_issue', 'status': 'bad_status', 'description': 'Updated'},
        )
        self.assertEqual(bad_resp.status_code, 400)
        ticket.refresh_from_db()
        self.assertEqual(ticket.status, 'open')

        good_resp = self.client.post(
            reverse('ticket_edit', args=[ticket.id]),
            {'title': 'Keyboard replaced', 'issue_type': 'pc_issue', 'status': 'resolved', 'description': 'Fixed'},
        )
        self.assertRedirects(good_resp, reverse('ticket_list'))
        ticket.refresh_from_db()
        self.assertEqual(ticket.title, 'Keyboard replaced')
        self.assertEqual(ticket.status, 'resolved')
