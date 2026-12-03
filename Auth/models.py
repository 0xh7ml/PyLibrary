from django.conf import settings
from django.db import models


class AdminAccess(models.Model):
    """Stores portal-level admin access flags for Django users."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='admin_access',
    )
    is_lab_admin = models.BooleanField(
        default=False,
        verbose_name='Lab Admin',
        help_text='Allow access to the Computer Lab Admin portal (/lab/admin/).',
    )
    is_library_admin = models.BooleanField(
        default=False,
        verbose_name='Library Admin',
        help_text='Allow access to the Library Admin portal (/admin/).',
    )

    class Meta:
        verbose_name = 'Admin Access'
        verbose_name_plural = 'Admin Access'
        db_table = 'tb_admin_access'

    def __str__(self):
        roles = []
        if self.is_lab_admin:
            roles.append('Lab Admin')
        if self.is_library_admin:
            roles.append('Library Admin')
        role_label = ', '.join(roles) if roles else 'No Portal Access'
        return f'{self.user.username} ({role_label})'
