from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('workspace', '0018_draft_upload_storage')]
    operations = [migrations.AddField(
        model_name='agentservice', name='stopped_at', field=models.DateTimeField(null=True),
    )]
