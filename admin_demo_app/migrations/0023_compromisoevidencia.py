import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ('admin_demo_app', '0022_felicitacion'),
    ]

    operations = [
        migrations.CreateModel(
            name='CompromisoEvidencia',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('archivo', models.FileField(upload_to='evidencias/compromisos/%Y/%m/')),
                ('formato', models.CharField(max_length=10)),
                ('tamanio_bytes', models.PositiveIntegerField()),
                ('comentario', models.CharField(blank=True, default='', max_length=500)),
                ('ubicacion', models.CharField(blank=True, default='', max_length=150)),
                ('fecha_carga', models.DateTimeField(auto_now_add=True)),
                ('estado', models.CharField(
                    choices=[
                        ('pendiente', 'Pendiente'),
                        ('aprobada', 'Aprobada'),
                        ('rechazada', 'Rechazada'),
                        ('en_correccion', 'En Corrección'),
                    ],
                    default='pendiente',
                    max_length=15,
                )),
                ('autor', models.ForeignKey(
                    on_delete=django.db.models.deletion.RESTRICT,
                    related_name='evidencias_compromisos',
                    to='admin_demo_app.usuario',
                )),
                ('compromiso', models.ForeignKey(
                    on_delete=django.db.models.deletion.CASCADE,
                    related_name='evidencias',
                    to='admin_demo_app.compromiso',
                )),
            ],
            options={
                'verbose_name': 'Evidencia de Compromiso',
                'verbose_name_plural': 'Evidencias de Compromisos',
                'ordering': ('-fecha_carga',),
            },
        ),
    ]
