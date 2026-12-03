import json

from django.test import Client, TestCase
from django.urls import reverse

from Lab.models import LabRow, LabSeat
from Library.models import Department, Faculty, Student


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
