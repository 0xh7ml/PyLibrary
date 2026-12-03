from django.contrib import messages
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse_lazy

from Auth.permissions import library_admin_required
from .models import Ticket
from .utils import (
    send_ticket_confirmation_email,
    send_ticket_created_email,
    send_ticket_status_update_email,
)


@library_admin_required
def ticket_list(request):
    tickets = Ticket.objects.select_related('content_type', 'issued_by').prefetch_related('created_by').order_by('-created_at')
    paginator = Paginator(tickets, 15)
    page_obj = paginator.get_page(request.GET.get('page'))
    return render(request, 'tickets/ticket_list.html', {'data': page_obj})


@library_admin_required
def ticket_add(request):
    valid_issue_types = dict(Ticket.ISSUE_TYPES)
    if request.method == 'POST':
        title = request.POST.get('title', '').strip()
        issue_type = request.POST.get('issue_type', '').strip()
        description = request.POST.get('description', '').strip()

        if not title or issue_type not in valid_issue_types or not description:
            messages.error(request, 'Please provide a valid title, issue type, and description.')
            return render(
                request,
                'tickets/ticket_add.html',
                {
                    'form_values': {
                        'title': title,
                        'issue_type': issue_type,
                        'description': description,
                    }
                },
                status=400,
            )

        ticket = Ticket.objects.create(
            title=title,
            issue_type=issue_type,
            description=description,
        )
        send_ticket_created_email(ticket)
        send_ticket_confirmation_email(ticket)
        messages.success(request, f'Ticket #{ticket.id} created successfully.')
        return redirect(reverse_lazy('ticket_list'))
    return render(request, 'tickets/ticket_add.html')


@library_admin_required
def ticket_edit(request, ticket_id):
    ticket = get_object_or_404(Ticket, id=ticket_id)
    valid_issue_types = dict(Ticket.ISSUE_TYPES)
    valid_statuses = dict(Ticket.ISSUE_STATUS)

    if request.method == 'POST':
        old_status = ticket.status
        title = request.POST.get('title', '').strip()
        issue_type = request.POST.get('issue_type', '').strip()
        description = request.POST.get('description', '').strip()
        status = request.POST.get('status', '').strip()

        if not title or issue_type not in valid_issue_types or status not in valid_statuses or not description:
            messages.error(request, 'Please provide valid title, issue type, status, and description.')
            return render(request, 'tickets/ticket_edit.html', {'ticket': ticket}, status=400)

        ticket.title = title
        ticket.issue_type = issue_type
        ticket.description = description
        ticket.status = status
        ticket.save()

        if old_status != ticket.status:
            send_ticket_status_update_email(ticket)

        messages.success(request, f'Ticket #{ticket.id} updated successfully.')
        return redirect(reverse_lazy('ticket_list'))
    return render(request, 'tickets/ticket_edit.html', {'ticket': ticket})