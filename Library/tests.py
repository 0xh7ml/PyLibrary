from datetime import date, datetime, timezone as dt_timezone
import json
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.db import connection
from django.test import Client, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from Auth.models import AdminAccess
from Library.models import Department, ElibrarySeat, ELibrarySession, Faculty, LibraryEntry, Student

User = get_user_model()


class AsiaDhakaDateBoundaryTests(TestCase):
    def setUp(self):
        self.client = Client(HTTP_HOST='localhost')
        self.dept = Department.objects.create(name='CSE')
        self.student = Student.objects.create(
            name='Midnight Tester',
            id_no='22303555',
            email='midnight@iubat.edu',
            department=self.dept,
        )
        self.library_admin = User.objects.create_user(username='tz_lib_admin', password='Password123!')
        AdminAccess.objects.create(user=self.library_admin, is_lab_admin=False, is_library_admin=True)

        # 2026-11-30 19:30 UTC == 2026-12-01 01:30 Asia/Dhaka
        self.early_bd_utc = datetime(2026, 11, 30, 19, 30, tzinfo=dt_timezone.utc)

    def test_library_entry_and_exit_work_between_midnight_and_6am_bd_time(self):
        with patch('django.utils.timezone.now', return_value=self.early_bd_utc):
            enter_resp = self.client.post(
                reverse('entry_exit_handler'),
                data=json.dumps({'student_id': '22303555', 'service_type': 'library'}),
                content_type='application/json',
            )
            self.assertEqual(enter_resp.status_code, 200)
            self.assertEqual(enter_resp.json()['action'], 'Entered')

            entry = LibraryEntry.objects.get()
            LibraryEntry.objects.filter(pk=entry.pk).update(entry_time=self.early_bd_utc)

            exit_resp = self.client.post(
                reverse('entry_exit_handler'),
                data=json.dumps({'student_id': '22303555', 'service_type': 'library'}),
                content_type='application/json',
            )
            self.assertEqual(exit_resp.status_code, 200)
            self.assertEqual(exit_resp.json()['action'], 'Exited')

    def test_monthly_report_and_dashboard_use_asia_dhaka_local_date(self):
        ct = ContentType.objects.get_for_model(Student)
        entry = LibraryEntry.objects.create(content_type=ct, object_id=self.student.id, status='Entered')
        LibraryEntry.objects.filter(pk=entry.pk).update(entry_time=self.early_bd_utc)

        self.client.post(reverse('library_login'), {'username': 'tz_lib_admin', 'password': 'Password123!'})

        with patch('django.utils.timezone.now', return_value=self.early_bd_utc):
            dash_resp = self.client.get(reverse('home'))
            self.assertEqual(dash_resp.status_code, 200)
            self.assertEqual(dash_resp.context['todays_total_entry'], 1)
            self.assertEqual(dash_resp.context['students_in_library'], 1)

        report_resp = self.client.post(
            reverse('library_report'),
            {'report_mode': 'monthly', 'report_year': '2026', 'report_month': '12'},
        )
        self.assertEqual(report_resp.status_code, 200)
        dec_1_row = report_resp.context['data'][0]
        self.assertEqual(dec_1_row['report_date'], date(2026, 12, 1))
        self.assertEqual(dec_1_row['total_students'], 1)


class DashboardStudentAndPaginationTests(TestCase):
    def setUp(self):
        self.client = Client(HTTP_HOST='localhost')
        self.dept = Department.objects.create(name='CSE')
        self.student = Student.objects.create(
            name='Rafi Ahmed',
            id_no='22303777',
            email='rafi@iubat.edu',
            department=self.dept,
        )
        self.library_admin = User.objects.create_user(username='dash_lib_admin', password='Password123!')
        AdminAccess.objects.create(user=self.library_admin, is_lab_admin=False, is_library_admin=True)
        self.client.post(reverse('library_login'), {'username': 'dash_lib_admin', 'password': 'Password123!'})

    def test_dashboard_student_list_renders_and_handles_json_block_unblock(self):
        get_resp = self.client.get(reverse('student_list'))
        self.assertEqual(get_resp.status_code, 200)
        self.assertContains(get_resp, 'Rafi Ahmed')

        block_resp = self.client.post(
            reverse('student_list'),
            data=json.dumps({'action': 'block', 'student_id': self.student.id, 'block_reason': 'Late exit'}),
            content_type='application/json',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(block_resp.status_code, 200)
        self.assertEqual(block_resp.json()['status'], 'success')
        self.student.refresh_from_db()
        self.assertTrue(self.student.is_blocked)
        self.assertEqual(self.student.block_reason, 'Late exit')

        unblock_resp = self.client.post(
            reverse('student_list'),
            data=json.dumps({'action': 'unblock', 'student_id': self.student.id}),
            content_type='application/json',
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(unblock_resp.status_code, 200)
        self.student.refresh_from_db()
        self.assertFalse(self.student.is_blocked)

    def test_pagination_preserves_search_query_parameter(self):
        for idx in range(12):
            Department.objects.create(name=f'TestDept {idx + 1:02d}')

        resp = self.client.get(reverse('library:department_list'), {'search': 'TestDept'})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'search=TestDept&amp;page=2')


class ElibrarySeatLockingAndFacultyKioskTests(TestCase):
    def setUp(self):
        self.client = Client(HTTP_HOST='localhost')
        self.dept = Department.objects.create(name='CSE')
        self.student = Student.objects.create(
            name='Student One',
            id_no='22303888',
            email='s1@iubat.edu',
            department=self.dept,
        )
        self.faculty = Faculty.objects.create(
            name='Faculty One',
            id_no='FAC-303',
            email='f1@iubat.edu',
            department=self.dept,
        )
        self.seat1 = ElibrarySeat.objects.create(pc_no='PC-01', layout_slot=1, status='Available')
        self.seat2 = ElibrarySeat.objects.create(pc_no='PC-02', layout_slot=2, status='Available')

    def test_faculty_case_insensitive_entry_and_seat_selection_prevents_double_booking(self):
        self.assertTrue(hasattr(settings, 'CSRF_TRUSTED_ORIGINS'))
        self.assertIn('http://localhost:8000', settings.CSRF_TRUSTED_ORIGINS)

        entry_resp = self.client.post(
            reverse('entry_exit_handler'),
            data=json.dumps({'student_id': 'fac-303', 'service_type': 'library'}),
            content_type='application/json',
        )
        self.assertEqual(entry_resp.status_code, 200)
        self.assertEqual(entry_resp.json()['user_type'], 'faculty')

        svc_resp = self.client.post(
            reverse('service_monitor_handler'),
            data=json.dumps({'student_id': 'fac-303', 'service_type': 'elibrary'}),
            content_type='application/json',
        )
        self.assertEqual(svc_resp.status_code, 200)
        svc_data = svc_resp.json()
        self.assertTrue(svc_data['requires_seat_selection'])
        self.assertEqual(svc_data['user_type'], 'faculty')

        seat_resp = self.client.post(
            reverse('seat_selection_handler'),
            data=json.dumps({
                'student_id': svc_data['user_id'],
                'seat_id': self.seat1.id,
                'user_type': svc_data['user_type'],
            }),
            content_type='application/json',
        )
        self.assertEqual(seat_resp.status_code, 200)
        self.assertEqual(seat_resp.json()['user_type'], 'faculty')

        # Attempting to reserve a second seat while active must fail
        double_resp = self.client.post(
            reverse('seat_selection_handler'),
            data=json.dumps({
                'student_id': svc_data['user_id'],
                'seat_id': self.seat2.id,
                'user_type': 'faculty',
            }),
            content_type='application/json',
        )
        self.assertEqual(double_resp.status_code, 400)
        self.seat2.refresh_from_db()
        self.assertEqual(self.seat2.status, 'Available')
        self.assertEqual(ELibrarySession.objects.filter(status='Active').count(), 1)

    def test_elibrary_pc_layout_poll_performs_no_db_writes_when_clean(self):
        with CaptureQueriesContext(connection) as ctx:
            resp = self.client.get(reverse('pc_layout'))
        self.assertEqual(resp.status_code, 200)
        write_queries = [
            q['sql'] for q in ctx.captured_queries
            if q['sql'].lstrip().upper().startswith(('INSERT', 'UPDATE', 'DELETE'))
        ]
        self.assertEqual(write_queries, [])
