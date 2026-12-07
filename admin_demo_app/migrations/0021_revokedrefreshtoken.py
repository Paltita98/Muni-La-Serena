import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('admin_demo_app', '0020_actividad_contacto_persona_and_more'),
    ]

    operations = [
        migrations.CreateModel(
            name='RevokedRefreshToken',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('jti', models.CharField(max_length=255, unique=True)),
                ('expira', models.DateTimeField(db_index=True)),
                ('creado', models.DateTimeField(auto_now_add=True)),
                ('usuario', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='refresh_tokens_revocados',
                    to='admin_demo_app.usuario',
                )),
            ],
            options={
                'verbose_name': 'Refresh token revocado',
                'verbose_name_plural': 'Refresh tokens revocados',
            },
        ),
    ]