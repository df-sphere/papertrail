"""Private account preferences, independent of paper commits and permissions."""
from django.db.models import Case, F, Value, When

from .archive import ArchiveError
from .models import UserPreferences


FIELDS = {
    'darkMode': ('dark_mode', False),
    'originalPaperColors': ('original_paper_colors', False),
    'autoCompile': ('auto_compile', False),
    'showPaperComments': ('show_paper_comments', True),
    'showExperimentComments': ('show_experiment_comments', False),
    'showResolvedPaperComments': ('show_resolved_paper_comments', False),
    'showResolvedExperimentComments': ('show_resolved_experiment_comments', False),
    'hideResolvedGeneralConversations': ('hide_resolved_general_conversations', False),
    'pdfZoom': ('pdf_zoom', 100),
}


def read_preferences(user):
    saved = UserPreferences.objects.filter(user=user).first()
    return {name: default if saved is None or getattr(saved, field) is None
            else getattr(saved, field) for name, (field, default) in FIELDS.items()}


def save_preferences(user, values, import_only=False):
    if not isinstance(values, dict) or not values or set(values) - FIELDS.keys():
        raise ArchiveError('Provide only supported preference names.')
    for name, value in values.items():
        if name == 'pdfZoom':
            if type(value) is not int or not 25 <= value <= 300:
                raise ArchiveError('PDF zoom must be a whole-number percentage from 25 to 300.')
        elif type(value) is not bool:
            raise ArchiveError('Checkbox preference values must be true or false.')
    UserPreferences.objects.get_or_create(user=user)
    updates = {FIELDS[name][0]: value for name, value in values.items()}
    if import_only:
        updates = {field: Case(When(**{field + '__isnull': True}, then=Value(value)),
                               default=F(field)) for field, value in updates.items()}
    # One SQL UPDATE touches only supplied fields. Concurrent edits to unrelated
    # settings are retained; an import can never overwrite an explicit choice.
    UserPreferences.objects.filter(user=user).update(**updates)
    return read_preferences(user)
