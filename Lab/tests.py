from datetime import date, datetime, timezone as dt_timezone
import json
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.contenttypes.models import ContentType
from django.db import connection
from django.test import Client, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from Auth.models import AdminAccess
from Lab.models import LabRow, LabSeat, LabSession, LabTicket
from Library.models import Department, Faculty, Student

User = get_user_model()


class LabLibraryDataIntegrationTests(TestCase):
    def setUp(self):
        self.client = Client(HTTP_HOST='localhost')
        self.dept_cse = Department.objects.create(name='CSE')
        self.dept_eee = Department.objects.create(name='EEE')

        self.row = LabRow.objects.create(row_number=1, name='Row 1')
        self.seat = LabSeat.objects.create(
            row=self.row,
            col_index=1,
            pc_no='Lab-PC-01',
            status='Available',
        )

        self.library_student = Student.objects.create(
            name='Ayesha Rahman',
            id_no='22303100',
            email='ayesha@iubat.edu',
            department=self.dept_cse,
        )
        self.library_student_no_email = Student.objects.create(
            name='Tariq Hasan',
            id_no='22303101',
            email=None,
            department=self.dept_eee,
        )
        self.library_faculty = Faculty.objects.create(
            name='Dr. Karim',
            id_no='FAC-101',
            email='karim@iubat.edu',
            department=self.dept_cse,
        )

    def test_lookup_returns_library_student_faculty_and_departments(self):
        resp = self.client.get(reverse('lab:api_lookup'), {'id': '22303100'})
        self.assertEqual(resp.status_code, 200)
        payload = resp.json()
        self.assertTrue(payload['found'])
        self.assertEqual(payload['source'], 'library')
        self.assertEqual(payload['user_type'], 'student')
        self.assertEqual(payload['name'], 'Ayesha Rahman')
        self.assertEqual(payload['email'], 'ayesha@iubat.edu')
        self.assertEqual(payload['department_id'], self.dept_cse.id)
        self.assertEqual(payload['department_name'], 'CSE')
        self.assertEqual(len(payload['departments']), 2)

        fac_resp = self.client.get(reverse('lab:api_lookup'), {'id': 'fac-101'})
        self.assertEqual(fac_resp.status_code, 200)
        fac_payload = fac_resp.json()
        self.assertTrue(fac_payload['found'])
        self.assertEqual(fac_payload['user_type'], 'faculty')
        self.assertEqual(fac_payload['id_no'], 'FAC-101')
        self.assertEqual(fac_payload['department_name'], 'CSE')

        miss_resp = self.client.get(reverse('lab:api_lookup'), {'id': '99999999'})
        self.assertEqual(miss_resp.status_code, 200)
        self.assertFalse(miss_resp.json()['found'])
        self.assertEqual(len(miss_resp.json()['departments']), 2)

    def test_lab_session_login_uses_library_student_and_faculty_details(self):
        prompt_resp = self.client.post(
            reverse('lab:api_session'),
            data=json.dumps({'student_id': '22303100'}),
            content_type='application/json',
        )
        self.assertEqual(prompt_resp.status_code, 200)
        prompt_data = prompt_resp.json()
        self.assertEqual(prompt_data['action'], 'prompt_seat_selection')
        self.assertEqual(prompt_data['user_name'], 'Ayesha Rahman')
        self.assertEqual(prompt_data['department'], 'CSE')
        self.assertEqual(prompt_data['email'], 'ayesha@iubat.edu')

        checkin_resp = self.client.post(
            reverse('lab:api_session'),
            data=json.dumps({'student_id': 'fac-101', 'seat_id': self.seat.id}),
            content_type='application/json',
        )
        self.assertEqual(checkin_resp.status_code, 200)
        checkin_data = checkin_resp.json()
        self.assertEqual(checkin_data['action'], 'checkin')
        self.assertEqual(checkin_data['user_name'], 'Dr. Karim')
        self.assertEqual(checkin_data['user_type'], 'faculty')
        self.assertEqual(checkin_data['department'], 'CSE')

    def test_lab_registration_loads_existing_library_student_and_fills_missing_email(self):
        existing_resp = self.client.post(
            reverse('lab:api_register'),
            data=json.dumps({
                'student_id': '22303100',
                'name': 'Ayesha Rahman',
                'email': 'ayesha@iubat.edu',
                'department_id': self.dept_cse.id,
            }),
            content_type='application/json',
        )
        self.assertEqual(existing_resp.status_code, 200)
        self.assertTrue(existing_resp.json()['loaded_from_library'])
        self.assertEqual(existing_resp.json()['department_name'], 'CSE')

        update_email_resp = self.client.post(
            reverse('lab:api_register'),
            data=json.dumps({
                'student_id': '22303101',
                'name': 'Tariq Hasan',
                'email': 'tariq@iubat.edu',
                'department_id': self.dept_eee.id,
            }),
            content_type='application/json',
        )
        self.assertEqual(update_email_resp.status_code, 200)
        self.assertTrue(update_email_resp.json()['loaded_from_library'])
        self.library_student_no_email.refresh_from_db()
        self.assertEqual(self.library_student_no_email.email, 'tariq@iubat.edu')

        new_resp = self.client.post(
            reverse('lab:api_register'),
            data=json.dumps({
                'student_id': '22303999',
                'name': 'Nadia Islam',
                'email': 'nadia@iubat.edu',
                'department_id': self.dept_cse.id,
            }),
            content_type='application/json',
        )
        self.assertEqual(new_resp.status_code, 200)
        self.assertFalse(new_resp.json()['loaded_from_library'])
        self.assertTrue(Student.objects.filter(id_no='22303999', department=self.dept_cse).exists())


class LabTicketListPaginationTests(TestCase):
    def setUp(self):
        self.client = Client(HTTP_HOST='localhost')
        self.lab_admin = User.objects.create_user(username='lab_ticket_admin', password='Password123!')
        AdminAccess.objects.create(user=self.lab_admin, is_lab_admin=True, is_library_admin=False)
        self.client.post(reverse('lab:login'), {'username': 'lab_ticket_admin', 'password': 'Password123!'})

        for idx in range(18):
            LabTicket.objects.create(
                title=f'Lab Issue {idx + 1}',
                description=f'Details {idx + 1}',
                issue_type='pc_issue',
                status='open',
            )

    def test_lab_ticket_list_renders_pagination_with_status_filter(self):
        resp = self.client.get(reverse('lab:ticket_list'), {'status': 'open'})
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, '?page=2&status=open')

        page2 = self.client.get(reverse('lab:ticket_list'), {'status': 'open', 'page': 2})
        self.assertEqual(page2.status_code, 200)
        self.assertEqual(len(page2.context['tickets']), 3)


class LabTimezoneBoundaryTests(TestCase):
    def setUp(self):
        self.client = Client(HTTP_HOST='localhost')
        self.dept = Department.objects.create(name='CSE')
        self.student = Student.objects.create(
            name='Lab Night Student',
            id_no='22303666',
            email='labnight@iubat.edu',
            department=self.dept,
        )
        self.row = LabRow.objects.create(row_number=1, name='Row 1')
        self.seat = LabSeat.objects.create(row=self.row, col_index=1, pc_no='Lab-PC-99', status='Available')
        self.lab_admin = User.objects.create_user(username='tz_lab_admin', password='Password123!')
        AdminAccess.objects.create(user=self.lab_admin, is_lab_admin=True, is_library_admin=False)
        self.client.post(reverse('lab:login'), {'username': 'tz_lab_admin', 'password': 'Password123!'})

        # 2026-11-30 19:30 UTC == 2026-12-01 01:30 Asia/Dhaka
        self.early_bd_utc = datetime(2026, 11, 30, 19, 30, tzinfo=dt_timezone.utc)

    def test_lab_monthly_report_and_dashboard_use_local_date(self):
        ct = ContentType.objects.get_for_model(Student)
        session = LabSession.objects.create(
            content_type=ct,
            object_id=self.student.id,
            student=self.student,
            seat=self.seat,
            status='Active',
        )
        LabSession.objects.filter(pk=session.pk).update(start_time=self.early_bd_utc)
        session.refresh_from_db()
        self.assertEqual(session.formatted_start_time, '2026-12-01 01:30:00')

        with patch('django.utils.timezone.now', return_value=self.early_bd_utc):
            dash_resp = self.client.get(reverse('lab:dashboard'))
            self.assertEqual(dash_resp.status_code, 200)
            self.assertEqual(dash_resp.context['todays_total_sessions'], 1)

        report_resp = self.client.get(
            reverse('lab:report'),
            {'report_mode': 'monthly', 'report_year': '2026', 'report_month': '12'},
        )
        self.assertEqual(report_resp.status_code, 200)
        dec_1_row = report_resp.context['monthly_rows'][0]
        self.assertEqual(dec_1_row['report_date'], date(2026, 12, 1))
        self.assertEqual(dec_1_row['total_students'], 1)


class LabAdminValidationAndSearchTests(TestCase):
    def setUp(self):
        self.client = Client(HTTP_HOST='localhost')
        self.dept = Department.objects.create(name='CSE')
        self.faculty = Faculty.objects.create(
            name='Prof. Zaman',
            id_no='FAC-202',
            email='zaman@iubat.edu',
            department=self.dept,
        )
        self.row = LabRow.objects.create(row_number=1, name='Row 1')
        self.pc_02 = LabSeat.objects.create(row=self.row, col_index=1, pc_no='Lab PC-02', status='Available')

        self.lab_admin = User.objects.create_user(username='lab_val_admin', password='Password123!')
        AdminAccess.objects.create(user=self.lab_admin, is_lab_admin=True, is_library_admin=False)
        self.client.post(reverse('lab:login'), {'username': 'lab_val_admin', 'password': 'Password123!'})

    def test_lab_report_search_finds_faculty_sessions(self):
        ct_fac = ContentType.objects.get_for_model(Faculty)
        LabSession.objects.create(
            content_type=ct_fac,
            object_id=self.faculty.id,
            student=None,
            seat=self.pc_02,
            status='Active',
        )

        resp_by_id = self.client.get(reverse('lab:report'), {'student_id': 'FAC-202'})
        self.assertEqual(resp_by_id.status_code, 200)
        self.assertEqual(resp_by_id.context['total_count'], 1)
        self.assertContains(resp_by_id, 'Prof. Zaman')

        resp_by_name = self.client.get(reverse('lab:report'), {'student_id': 'Zaman'})
        self.assertEqual(resp_by_name.status_code, 200)
        self.assertEqual(resp_by_name.context['total_count'], 1)

        today_str_ymd = timezone.localdate().strftime('%Y-%m-%d')
        today_str_mdy = timezone.localdate().strftime('%m/%d/%Y')
        for dr in (f'{today_str_ymd} - {today_str_ymd}', f'{today_str_mdy} - {today_str_mdy}'):
            dr_resp = self.client.get(reverse('lab:report'), {'daterange': dr})
            self.assertEqual(dr_resp.status_code, 200)
            self.assertEqual(dr_resp.context['total_count'], 1)

    def test_lab_pc_add_and_edit_validate_uniqueness_and_status(self):
        dup_add = self.client.post(
            reverse('lab:row_add_pc', args=[self.row.id]),
            {'pc_no': 'lab pc-02', 'status': 'Available'},
        )
        self.assertEqual(dup_add.status_code, 400)

        bad_status_add = self.client.post(
            reverse('lab:row_add_pc', args=[self.row.id]),
            {'pc_no': 'Lab PC-03', 'status': 'Reserved'},
        )
        self.assertEqual(bad_status_add.status_code, 400)

        # Auto-naming skips existing 'Lab PC-02' even when count + 1 == 2
        auto_add = self.client.post(
            reverse('lab:row_add_pc', args=[self.row.id]),
            {'pc_no': '', 'status': 'Available'},
        )
        self.assertEqual(auto_add.status_code, 200)
        self.assertEqual(auto_add.json()['pc_no'], 'Lab PC-03')

        new_seat = LabSeat.objects.get(pc_no='Lab PC-03')
        dup_edit = self.client.post(
            reverse('lab:seat_edit', args=[new_seat.id]),
            {'pc_no': 'Lab PC-02', 'status': 'Available'},
        )
        self.assertEqual(dup_edit.status_code, 400)

        bad_status_edit = self.client.post(
            reverse('lab:seat_edit', args=[new_seat.id]),
            {'pc_no': 'Lab PC-03', 'status': 'InvalidStatus'},
        )
        self.assertEqual(bad_status_edit.status_code, 400)

    def test_lab_admin_endpoints_enforce_csrf(self):
        csrf_client = Client(HTTP_HOST='localhost', enforce_csrf_checks=True)
        login_page = csrf_client.get(reverse('lab:login'))
        csrf_token = login_page.cookies['csrftoken'].value
        csrf_client.post(
            reverse('lab:login'),
            {'username': 'lab_val_admin', 'password': 'Password123!', 'csrfmiddlewaretoken': csrf_token},
        )

        no_csrf = csrf_client.post(reverse('lab:row_create'), {'name': 'No CSRF Row'})
        self.assertEqual(no_csrf.status_code, 403)

        new_token = csrf_client.cookies['csrftoken'].value
        with_csrf = csrf_client.post(
            reverse('lab:row_create'),
            {'name': 'Safe Row'},
            HTTP_X_CSRFTOKEN=new_token,
        )
        self.assertEqual(with_csrf.status_code, 200)
        self.assertTrue(LabRow.objects.filter(name='Safe Row').exists())

    def test_lab_pc_layout_poll_performs_no_db_writes_when_clean(self):
        with CaptureQueriesContext(connection) as ctx:
            resp = self.client.get(reverse('lab:api_pc_layout'))
        self.assertEqual(resp.status_code, 200)
        write_queries = [
            q['sql'] for q in ctx.captured_queries
            if q['sql'].lstrip().upper().startswith(('INSERT', 'UPDATE', 'DELETE'))
        ]
        self.assertEqual(write_queries, [])


class LabAndLibraryMutualExclusionTests(TestCase):
    def setUp(self):
        self.client = Client(HTTP_HOST='localhost')
        self.dept = Department.objects.create(name='CSE')
        self.student = Student.objects.create(
            name='Mutual Student',
            id_no='22303900',
            email='mutual@iubat.edu',
            department=self.dept,
        )
        self.faculty = Faculty.objects.create(
            name='Mutual Faculty',
            id_no='FAC-900',
            email='fac900@iubat.edu',
            department=self.dept,
        )
        self.row = LabRow.objects.create(row_number=1, name='Row 1')
        self.lab_seat = LabSeat.objects.create(row=self.row, col_index=1, pc_no='Lab-PC-50', status='Available')

    def test_student_cannot_be_logged_in_both_library_and_lab_simultaneously(self):
        # 1. Enter Library
        lib_enter = self.client.post(
            reverse('entry_exit_handler'),
            data=json.dumps({'student_id': '22303900', 'service_type': 'library'}),
            content_type='application/json',
        )
        self.assertEqual(lib_enter.status_code, 200)
        self.assertEqual(lib_enter.json()['action'], 'Entered')

        # 2. Cannot enter Lab while active in Library (both prompt and direct checkin)
        lab_prompt_blocked = self.client.post(
            reverse('lab:api_session'),
            data=json.dumps({'student_id': '22303900'}),
            content_type='application/json',
        )
        self.assertEqual(lab_prompt_blocked.status_code, 400)
        self.assertTrue(lab_prompt_blocked.json()['already_in_library'])

        lab_checkin_blocked = self.client.post(
            reverse('lab:api_session'),
            data=json.dumps({'student_id': '22303900', 'seat_id': self.lab_seat.id}),
            content_type='application/json',
        )
        self.assertEqual(lab_checkin_blocked.status_code, 400)
        self.assertTrue(lab_checkin_blocked.json()['already_in_library'])
        self.lab_seat.refresh_from_db()
        self.assertEqual(self.lab_seat.status, 'Available')
        self.assertEqual(LabSession.objects.filter(status='Active').count(), 0)

        # 3. Exit Library -> now can enter Lab
        lib_exit = self.client.post(
            reverse('entry_exit_handler'),
            data=json.dumps({'student_id': '22303900', 'service_type': 'library'}),
            content_type='application/json',
        )
        self.assertEqual(lib_exit.status_code, 200)
        self.assertEqual(lib_exit.json()['action'], 'Exited')

        lab_checkin_ok = self.client.post(
            reverse('lab:api_session'),
            data=json.dumps({'student_id': '22303900', 'seat_id': self.lab_seat.id}),
            content_type='application/json',
        )
        self.assertEqual(lab_checkin_ok.status_code, 200)
        self.assertEqual(lab_checkin_ok.json()['action'], 'checkin')

        # 4. Cannot enter Library while active in Lab
        lib_reenter_blocked = self.client.post(
            reverse('entry_exit_handler'),
            data=json.dumps({'student_id': '22303900', 'service_type': 'library'}),
            content_type='application/json',
        )
        self.assertEqual(lib_reenter_blocked.status_code, 400)
        self.assertTrue(lib_reenter_blocked.json()['already_in_lab'])

        # 5. Checkout from Lab -> now can enter Library
        lab_checkout = self.client.post(
            reverse('lab:api_session'),
            data=json.dumps({'student_id': '22303900'}),
            content_type='application/json',
        )
        self.assertEqual(lab_checkout.status_code, 200)
        self.assertEqual(lab_checkout.json()['action'], 'checkout')

        lib_reenter_ok = self.client.post(
            reverse('entry_exit_handler'),
            data=json.dumps({'student_id': '22303900', 'service_type': 'library'}),
            content_type='application/json',
        )
        self.assertEqual(lib_reenter_ok.status_code, 200)
        self.assertEqual(lib_reenter_ok.json()['action'], 'Entered')

    def test_faculty_also_blocked_from_concurrent_lab_and_library_login(self):
        self.client.post(
            reverse('lab:api_session'),
            data=json.dumps({'student_id': 'FAC-900', 'seat_id': self.lab_seat.id}),
            content_type='application/json',
        )
        lib_blocked = self.client.post(
            reverse('entry_exit_handler'),
            data=json.dumps({'student_id': 'FAC-900', 'service_type': 'library'}),
            content_type='application/json',
        )
        self.assertEqual(lib_blocked.status_code, 400)
        self.assertTrue(lib_blocked.json()['already_in_lab'])
