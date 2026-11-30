from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('workspace', '0014_branch_merge_staging')]
    operations = [migrations.AddField(
        model_name='stagingproposal', name='merge_paper',
        field=models.JSONField(default=dict, blank=True),
    )]
