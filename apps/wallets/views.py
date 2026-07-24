from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import connection, transaction
from django.db.models import Q
from django.shortcuts import redirect, render

from apps.core.decorators import active_user_required
from apps.core.ratelimit import clear_rate_limit, hit_rate_limit, is_rate_limited, too_many_requests
from apps.core.services import audit_event

from .forms import TransferForm
from .models import Transfer, Wallet, WalletAdjustment
from .services import TransferError, transfer_points


def _transfer_password_limit(request):
    ip = request.META.get("REMOTE_ADDR", "")
    return {
        "scope": "transfer_password",
        "limit": 5,
        "window_seconds": 1800,
        "identity": f"{request.user.pk}:{ip}",
    }


@active_user_required
def wallet_dashboard(request):
    try:
        wallet = Wallet.objects.get(user=request.user)
    except Wallet.DoesNotExist:
        return render(request, "500.html", status=500)
    transfers_qs = Transfer.objects.select_related("sender", "receiver").filter(
        Q(sender=request.user) | Q(receiver=request.user),
    )
    adjustments_qs = WalletAdjustment.objects.select_related("actor").filter(user=request.user)
    transfer_page = Paginator(transfers_qs, 20).get_page(request.GET.get("transfer_page"))
    adjustment_page = Paginator(adjustments_qs, 20).get_page(request.GET.get("adjustment_page"))
    return render(
        request,
        "wallets/dashboard.html",
        {
            "wallet": wallet,
            "transfers": transfer_page,
            "adjustments": adjustment_page,
            "transfer_page": transfer_page,
            "adjustment_page": adjustment_page,
        },
    )


@active_user_required
def transfer_create(request):
    transfer_supported = connection.features.has_select_for_update
    if request.method == "POST":
        form = TransferForm(request.user, request.POST)
        if not transfer_supported:
            form.add_error(
                None,
                "송금 기능은 PostgreSQL 환경에서만 사용할 수 있습니다. "
                "Docker Compose로 프로젝트를 실행해 주세요.",
            )
        elif form.is_valid():
            password_limit = _transfer_password_limit(request)
            if is_rate_limited(request, **password_limit):
                return too_many_requests(window_seconds=password_limit["window_seconds"])
            if not request.user.check_password(form.cleaned_data["current_password"]):
                if hit_rate_limit(request, **password_limit):
                    return too_many_requests(window_seconds=password_limit["window_seconds"])
                form.add_error("current_password", "비밀번호가 올바르지 않습니다.")
            else:
                clear_rate_limit(
                    request,
                    scope=password_limit["scope"],
                    window_seconds=password_limit["window_seconds"],
                    identity=password_limit["identity"],
                )
                if hit_rate_limit(request, scope="transfer", limit=5, window_seconds=60):
                    return too_many_requests(window_seconds=60)
                try:
                    with transaction.atomic():
                        transfer, created = transfer_points(
                            sender=request.user,
                            receiver_id=form.cleaned_data["receiver"].pk,
                            amount=form.cleaned_data["amount"],
                            idempotency_key=form.cleaned_data["idempotency_key"],
                        )
                        action = "wallet.transfer" if created else "wallet.transfer_replay"
                        audit_event(
                            request,
                            action,
                            target=str(transfer.public_id),
                            metadata={
                                "amount": transfer.amount,
                                "sender_balance_after": transfer.sender_balance_after,
                                "receiver_balance_after": transfer.receiver_balance_after,
                            },
                        )
                except PermissionDenied as exc:
                    raise PermissionDenied(str(exc))
                except (ValidationError, TransferError) as exc:
                    form.add_error(None, exc)
                else:
                    if created:
                        messages.success(request, "송금이 완료되었습니다.")
                    else:
                        messages.info(request, "이미 처리된 송금 요청입니다.")
                    return redirect("wallet_dashboard")
    else:
        form = TransferForm(request.user)
    return render(
        request,
        "wallets/transfer_form.html",
        {"form": form, "transfer_supported": transfer_supported},
    )
