"""Bounds shared by account APIs and operator bootstrap/recovery."""
from django.core.exceptions import ValidationError


class PasswordBoundsValidator:
    def validate(self, password, user=None):
        if not isinstance(password, str) or len(password) > 1000:
            raise ValidationError('Passwords must be text of at most 1000 characters.', code='password_bounds')

    def get_help_text(self):
        return 'Your password must contain at most 1000 characters.'
