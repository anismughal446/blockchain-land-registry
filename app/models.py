from email.policy import default
from django.db import models
from django.contrib.auth.models import AbstractUser


# Create your models here.
class User(AbstractUser):
    class Meta:
        ordering = ("-pk",)
    cnic = models.CharField(max_length=13)
    wallet = models.CharField(max_length=125, unique=True)
    private = models.CharField(max_length=125, blank=True, default='')
    phone = models.IntegerField(null=True, blank=True)
    address = models.TextField(null=True, blank=True)

    def get_fullname(self):
        fullname = f'{self.first_name} {self.last_name}'
        return fullname



class BaseModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True
        ordering = ("-pk",)

class Land(BaseModel):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='lands')
    area = models.IntegerField()
    address = models.CharField(max_length=255)
    price = models.IntegerField()
    survey_no = models.CharField(max_length=255)
    verfy = models.BooleanField(default=False)
    for_sell = models.BooleanField(default=True)
    document = models.FileField(upload_to="land")
    contract_id = models.CharField(max_length=255,blank=True,null=True)

class Request(BaseModel):
    class Meta:
        ordering = ("-created_at",)
        
    sender = models.ForeignKey(User, on_delete=models.CASCADE, related_name='requests')
    land =  models.ForeignKey(Land, on_delete=models.CASCADE, related_name='requests')
    payment = models.BooleanField(default=False)
    status = models.BooleanField(default=False)
    offer_accept = models.BooleanField(default=False)
    offer_reject = models.BooleanField(default=False)
    inspector_approval = models.BooleanField(default=False)
    amount = models.IntegerField()
    tx_hash = models.CharField(max_length=255, blank=True, null=True)
    transfer_tx_hash = models.CharField(max_length=255, blank=True, null=True)
 
    def __str__(self):
        return f'Buyer:{self.sender}'
    

class Property(BaseModel):
    class Meta:
        ordering = ("-created_at",)

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='user_property')
    account = models.CharField(max_length=255)
    private = models.CharField(max_length=125, blank=True, default='')
    value = models.IntegerField()
    gas = models.CharField(max_length=50)
    gas_price = models.CharField(max_length=50)
    status = models.BooleanField(default=False)

    def __str__(self):
        return f'Account Detail:{self.account}'


class Transfer(BaseModel):
    class Meta:
        ordering = ("-created_at",)

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='user_transfer')
    account_from = models.CharField(max_length=255)
    account_to = models.CharField(max_length=255)
    private = models.CharField(max_length=125, blank=True, default='')
    value = models.IntegerField()
    gas = models.CharField(max_length=50)
    gas_price = models.CharField(max_length=50)
    status = models.BooleanField(default=False)

    def __str__(self):
        return f'Account Detail:{self.account_from}'
