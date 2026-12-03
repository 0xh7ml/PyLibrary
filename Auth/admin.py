from django import forms
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from django.contrib.auth.forms import UserChangeForm, UserCreationForm
from django.core.exceptions import ObjectDoesNotExist

from .models import AdminAccess

User = get_user_model()


class PortalAccessFormMixin(forms.Form):
    is_lab_admin = forms.BooleanField(
        required=False,
        label='Lab Admin',
        help_text='Allow access to the Computer Lab Admin portal (/lab/admin/). Superusers always have access.',
    )
    is_library_admin = forms.BooleanField(
        required=False,
        label='Library Admin',
        help_text='Allow access to the Library Admin portal (/library/admin/). Superusers always have access.',
    )


class CustomUserCreationForm(PortalAccessFormMixin, UserCreationForm):
    class Meta(UserCreationForm.Meta):
        model = User
        fields = UserCreationForm.Meta.fields


class CustomUserChangeForm(PortalAccessFormMixin, UserChangeForm):
    class Meta(UserChangeForm.Meta):
        model = User
        fields = '__all__'

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance and self.instance.pk:
            try:
                access = self.instance.admin_access
            except ObjectDoesNotExist:
                access = None
            if access:
                self.fields['is_lab_admin'].initial = access.is_lab_admin
                self.fields['is_library_admin'].initial = access.is_library_admin


class CustomUserAdmin(BaseUserAdmin):
    form = CustomUserChangeForm
    add_form = CustomUserCreationForm

    list_display = (
        'username',
        'email',
        'first_name',
        'last_name',
        'is_staff',
        'is_superuser',
        'lab_admin_access',
        'library_admin_access',
    )
    list_filter = (
        'is_staff',
        'is_superuser',
        'is_active',
        'admin_access__is_lab_admin',
        'admin_access__is_library_admin',
        'groups',
    )

    fieldsets = (
        BaseUserAdmin.fieldsets[0],
        BaseUserAdmin.fieldsets[1],
        ('Portal Access', {'fields': ('is_lab_admin', 'is_library_admin')}),
        BaseUserAdmin.fieldsets[2],
        BaseUserAdmin.fieldsets[3],
    )
    add_fieldsets = BaseUserAdmin.add_fieldsets + (
        ('Portal Access', {'fields': ('is_lab_admin', 'is_library_admin')}),
    )

    def get_queryset(self, request):
        return super().get_queryset(request).select_related('admin_access')

    @admin.display(boolean=True, description='Lab Admin')
    def lab_admin_access(self, obj):
        if obj.is_superuser:
            return True
        try:
            return obj.admin_access.is_lab_admin
        except ObjectDoesNotExist:
            return False

    @admin.display(boolean=True, description='Library Admin')
    def library_admin_access(self, obj):
        if obj.is_superuser:
            return True
        try:
            return obj.admin_access.is_library_admin
        except ObjectDoesNotExist:
            return False

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if 'is_lab_admin' in form.cleaned_data or 'is_library_admin' in form.cleaned_data:
            AdminAccess.objects.update_or_create(
                user=obj,
                defaults={
                    'is_lab_admin': form.cleaned_data.get('is_lab_admin', False),
                    'is_library_admin': form.cleaned_data.get('is_library_admin', False),
                },
            )


admin.site.unregister(User)
admin.site.register(User, CustomUserAdmin)
