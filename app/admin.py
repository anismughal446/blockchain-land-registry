from django.contrib import admin
from app import models

# Register your models here.
admin.site.register(models.User)


@admin.register(models.Land)
class LandAdmin(admin.ModelAdmin):
    list_display = ('id','user',"survey_no", 'verfy', 'for_sell', 'contract_id')
    # list_filter = ('account', 'value', 'status')
    # fieldsets = (
    #         (None, {
    #             'fields': ('user', 'account', 'private_key')
    #         }),
    #         ('Detail', {
    #             'fields': ('value', 'gas', 'gas_price', 'status')
    #         }),
    #     )

admin.site.register(models.Transfer)
admin.site.register(models.Request)
# admin.site.register(models.Land)

