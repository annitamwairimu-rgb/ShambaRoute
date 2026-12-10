from django.contrib import admin

# Register your models here.
from django.contrib import admin
from .models import Vehicle, DeliveryJob, JobEvent


admin.site.register(Vehicle)
admin.site.register(DeliveryJob)
admin.site.register(JobEvent)
