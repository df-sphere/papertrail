from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [('workspace', '0008_shared_branch_conflicts')]
    operations = [
        migrations.AlterField(model_name='agent', name='expires_at', field=models.DateTimeField(null=True)),
        migrations.AddField(model_name='agent', name='revoked_at',
                            field=models.DateTimeField(default=None, editable=False, null=True)),
    ]
