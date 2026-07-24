from django.conf import settings
from django.contrib.auth.signals import user_logged_in
from django.db.models.signals import post_save
from django.dispatch import receiver


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def create_wallet_for_user(sender, instance, created, **kwargs):
    if not created:
        return
    from apps.wallets.models import Wallet

    Wallet.objects.get_or_create(user=instance, defaults={"balance": 0})


@receiver(user_logged_in)
def store_session_version(sender, request, user, **kwargs):
    request.session["session_version"] = user.session_version
