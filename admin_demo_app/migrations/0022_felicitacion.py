import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('admin_demo_app', '0021_revokedrefreshtoken'),
    ]

    operations = [
        migrations.CreateModel(
            name='Felicitacion',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('mensaje', models.CharField(max_length=500)),
                ('creada', models.DateTimeField(auto_now_add=True)),
                ('delegado', models.ForeignKey(
                    on_delete=django.db.models.deletion.RESTRICT,
                    related_name='felicitaciones_enviadas',
                    to='admin_demo_app.usuario',
                )),
                ('funcionario', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='felicitaciones_recibidas',
                    to='admin_demo_app.usuario',
                )),
                ('periodo', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='felicitaciones',
                    to='admin_demo_app.periodo',
                )),
            ],
            options={
                'verbose_name': 'Felicitación',
                'verbose_name_plural': 'Felicitaciones',
                'ordering': ('creada', 'pk'),
            },
        ),
    ]