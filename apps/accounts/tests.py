from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.contrib.admin.sites import AdminSite
from django.contrib.auth.models import Permission
from django.test import RequestFactory, TestCase
from django.urls import reverse

from apps.core.models import AuditLog
from apps.moderation.models import Report, UserSanction
from apps.products.models import Product

from .admin import CustomUserAdmin
from .forms import LoginForm, SignUpForm
from .models import User
from .services import activate_platform_user, suspend_platform_user


class AccountTests(TestCase):
    def setUp(self):
        cache.clear()

    def test_user_creation_creates_wallet(self):
        user = User.objects.create_user(username="alice", password="StrongPass123!")

        self.assertEqual(user.wallet.balance, 0)
        self.assertEqual(user.status, User.Status.ACTIVE)

    def test_signup_password_requires_english_number_symbol_and_no_whitespace(self):
        invalid_passwords = [
            "숫자특수문자123!",
            "OnlyEnglish!!!!",
            "English123456",
            "Strong Pass123!",
        ]

        for index, password in enumerate(invalid_passwords):
            form = SignUpForm(
                data={
                    "username": f"policy{index}",
                    "password1": password,
                    "password2": password,
                }
            )
            self.assertFalse(form.is_valid(), password)
            self.assertIn("password2", form.errors)

    def test_signup_password_accepts_required_complexity(self):
        form = SignUpForm(
            data={
                "username": "secureuser",
                "password1": "SecureMarket123!",
                "password2": "SecureMarket123!",
            }
        )

        self.assertTrue(form.is_valid(), form.errors)

    def test_suspended_user_cannot_login(self):
        user = User.objects.create_user(username="blocked", password="StrongPass123!")
        user.status = User.Status.SUSPENDED
        user.save(update_fields=["status"])

        self.assertFalse(self.client.login(username="blocked", password="StrongPass123!"))
        user.refresh_from_db()
        self.assertFalse(user.is_active)

    def test_authenticated_user_cannot_open_signup_again(self):
        user = User.objects.create_user(username="alice", password="StrongPass123!")
        self.client.force_login(user)

        response = self.client.get(reverse("signup"))

        self.assertEqual(response.status_code, 302)
        self.assertEqual(response["Location"], reverse("product_list"))

    def test_authenticated_pages_are_not_browser_cached(self):
        user = User.objects.create_user(username="alice", password="StrongPass123!")
        self.client.force_login(user)

        response = self.client.get(reverse("profile"))

        self.assertIn("no-store", response["Cache-Control"])
        self.assertIn("private", response["Cache-Control"])
        self.assertEqual(response["Pragma"], "no-cache")
        self.assertEqual(response["Expires"], "0")
        self.assertIn("default-src 'self'", response["Content-Security-Policy"])

    def test_public_profile_hides_suspended_user_from_regular_viewer(self):
        seller = User.objects.create_user(username="seller", password="StrongPass123!")
        viewer = User.objects.create_user(username="viewer", password="StrongPass123!")
        Product.objects.create(
            seller=seller,
            title="Visible item",
            description="Should not leak through a suspended profile",
            category=Product.Category.ETC,
            price=3000,
        )
        seller.status = User.Status.SUSPENDED
        seller.save(update_fields=["status"])
        self.client.force_login(viewer)

        response = self.client.get(reverse("public_profile", kwargs={"public_id": seller.public_id}))

        self.assertEqual(response.status_code, 404)

    def test_activate_only_staff_can_see_activation_button_for_suspended_profile(self):
        staff = User.objects.create_user(username="activator", password="StrongPass123!", is_staff=True)
        staff.user_permissions.add(Permission.objects.get(codename="activate_user", content_type__app_label="accounts"))
        reporter = User.objects.create_user(username="activationreporter", password="StrongPass123!")
        target = User.objects.create_user(username="targetuser", password="StrongPass123!")
        report = Report.objects.create(reporter=reporter, target_user=target, reason=Report.Reason.ABUSE)
        target.status = User.Status.SUSPENDED
        target.save(update_fields=["status"])
        UserSanction.objects.create(
            target_user=target,
            source_report=report,
            reason="활성 제재가 있는 정지 사용자",
            actor=staff,
            suspended_at=target.date_joined,
        )
        self.client.force_login(staff)

        response = self.client.get(reverse("public_profile", kwargs={"public_id": target.public_id}))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "사용자 활성화")
        self.assertNotContains(response, "관리자 계정 정지")
        self.assertTrue(
            AuditLog.objects.filter(
                actor=staff,
                action="admin.restricted_user_profile_view",
                target=str(target.public_id),
            ).exists()
        )

    def test_non_superuser_staff_does_not_see_suspend_action_for_staff_profile(self):
        moderator = User.objects.create_user(username="moderator", password="StrongPass123!", is_staff=True)
        moderator.user_permissions.add(
            Permission.objects.get(codename="suspend_user", content_type__app_label="accounts"),
            Permission.objects.get(codename="moderate_product", content_type__app_label="products"),
        )
        reporter = User.objects.create_user(username="reporter", password="StrongPass123!")
        staff_target = User.objects.create_user(username="stafftarget", password="StrongPass123!", is_staff=True)
        Report.objects.create(reporter=reporter, target_user=staff_target, reason=Report.Reason.ABUSE)
        self.client.force_login(moderator)

        response = self.client.get(reverse("public_profile", kwargs={"public_id": staff_target.public_id}))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "관리자 계정 정지")

    def test_login_signup_and_admin_login_are_not_browser_cached(self):
        for url in (reverse("login"), reverse("signup"), reverse("admin:login")):
            response = self.client.get(url)
            self.assertIn("no-store", response["Cache-Control"])
            self.assertEqual(response["Pragma"], "no-cache")
            self.assertEqual(response["Expires"], "0")

    def test_signup_normalizes_username_case(self):
        User.objects.create_user(username="alice", password="StrongPass123!")

        form = SignUpForm(
            data={
                "username": "ALICE",
                "password1": "AnotherStrongPass123!",
                "password2": "AnotherStrongPass123!",
            },
        )

        self.assertFalse(form.is_valid())
        self.assertIn("username", form.errors)

    def test_user_manager_normalizes_username_case(self):
        user = User.objects.create_user(username="MiXeD", password="StrongPass123!")
        superuser = User.objects.create_superuser(username="ROOTUSER", password="StrongPass123!")

        self.assertEqual(user.username, "mixed")
        self.assertEqual(superuser.username, "rootuser")

    def test_user_save_enforces_final_username_policy(self):
        user = User(username="  MiXeD_01  ")
        user.set_password("StrongPass123!")
        user.save()

        self.assertEqual(user.username, "mixed_01")

        for invalid_username in ("abc", "bad-name", "한글user", "a" * 31):
            invalid_user = User(username=invalid_username)
            invalid_user.set_password("StrongPass123!")
            with self.assertRaises(ValidationError):
                invalid_user.save()

    def test_login_form_normalizes_username_before_authentication(self):
        User.objects.create_user(username="MiXeD", password="StrongPass123!")

        form = LoginForm(
            request=RequestFactory().post("/accounts/login/"),
            data={"username": "  MIXED  ", "password": "StrongPass123!"},
        )

        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.get_user().username, "mixed")

    def test_admin_login_normalizes_username_before_authentication(self):
        User.objects.create_superuser(username="AdminUser", password="StrongPass123!")

        response = self.client.post(
            reverse("admin:login"),
            {"username": "ADMINUSER", "password": "StrongPass123!", "next": "/admin/"},
        )

        self.assertEqual(response.status_code, 302)

    def test_login_attempts_are_rate_limited(self):
        cache.clear()
        User.objects.create_user(username="limited", password="StrongPass123!")

        for _ in range(5):
            response = self.client.post(
                reverse("login"),
                {"username": "limited", "password": "WrongPass123!"},
            )
            self.assertEqual(response.status_code, 200)

        limited_response = self.client.post(
            reverse("login"),
            {"username": "limited", "password": "WrongPass123!"},
        )

        self.assertEqual(limited_response.status_code, 429)
        self.assertGreaterEqual(int(limited_response["Retry-After"]), 1)
        self.assertLessEqual(int(limited_response["Retry-After"]), 600)

    def test_successful_login_resets_failure_rate_limit(self):
        cache.clear()
        User.objects.create_user(username="validuser", password="StrongPass123!")

        for _ in range(4):
            response = self.client.post(
                reverse("login"),
                {"username": "validuser", "password": "WrongPass123!"},
            )
            self.assertEqual(response.status_code, 200)

        response = self.client.post(
            reverse("login"),
            {"username": "validuser", "password": "StrongPass123!"},
        )
        self.assertEqual(response.status_code, 302)
        self.client.logout()

        for _ in range(5):
            response = self.client.post(
                reverse("login"),
                {"username": "validuser", "password": "WrongPass123!"},
            )
            self.assertEqual(response.status_code, 200)

        limited_response = self.client.post(
            reverse("login"),
            {"username": "validuser", "password": "WrongPass123!"},
        )
        self.assertEqual(limited_response.status_code, 429)

    def test_login_attempts_are_rate_limited_by_ip_across_usernames(self):
        cache.clear()

        for index in range(30):
            response = self.client.post(
                reverse("login"),
                {"username": f"nouser{index}", "password": "WrongPass123!"},
                REMOTE_ADDR="203.0.113.10",
            )
            self.assertEqual(response.status_code, 200)

        limited_response = self.client.post(
            reverse("login"),
            {"username": "anotheruser", "password": "WrongPass123!"},
            REMOTE_ADDR="203.0.113.10",
        )

        self.assertEqual(limited_response.status_code, 429)

    def test_login_attempts_are_rate_limited_by_account_across_ips(self):
        cache.clear()
        User.objects.create_user(username="targetacct", password="StrongPass123!")

        for index in range(10):
            response = self.client.post(
                reverse("login"),
                {"username": "targetacct", "password": "WrongPass123!"},
                REMOTE_ADDR=f"203.0.113.{index + 1}",
            )
            self.assertEqual(response.status_code, 200)

        limited_response = self.client.post(
            reverse("login"),
            {"username": "targetacct", "password": "WrongPass123!"},
            REMOTE_ADDR="203.0.113.250",
        )

        self.assertEqual(limited_response.status_code, 429)

    def test_admin_login_attempts_are_rate_limited_and_ignore_user_agent(self):
        cache.clear()
        User.objects.create_superuser(username="adminlimited", password="StrongPass123!")

        for index in range(5):
            response = self.client.post(
                reverse("admin:login"),
                {"username": "adminlimited", "password": "WrongPass123!", "next": "/admin/"},
                HTTP_USER_AGENT=f"agent-{index}",
            )
            self.assertEqual(response.status_code, 200)

        limited_response = self.client.post(
            reverse("admin:login"),
            {"username": "adminlimited", "password": "WrongPass123!", "next": "/admin/"},
            HTTP_USER_AGENT="new-agent",
        )

        self.assertEqual(limited_response.status_code, 429)

    def test_admin_login_success_resets_failure_rate_limit(self):
        cache.clear()
        User.objects.create_superuser(username="adminvalid", password="StrongPass123!")

        for _ in range(4):
            response = self.client.post(
                reverse("admin:login"),
                {"username": "adminvalid", "password": "WrongPass123!", "next": "/admin/"},
            )
            self.assertEqual(response.status_code, 200)

        response = self.client.post(
            reverse("admin:login"),
            {"username": "adminvalid", "password": "StrongPass123!", "next": "/admin/"},
        )
        self.assertEqual(response.status_code, 302)
        self.client.logout()

        for _ in range(5):
            response = self.client.post(
                reverse("admin:login"),
                {"username": "adminvalid", "password": "WrongPass123!", "next": "/admin/"},
            )
            self.assertEqual(response.status_code, 200)

        limited_response = self.client.post(
            reverse("admin:login"),
            {"username": "adminvalid", "password": "WrongPass123!", "next": "/admin/"},
        )
        self.assertEqual(limited_response.status_code, 429)

    def test_signup_rate_limit_uses_ip_not_user_agent(self):
        cache.clear()

        for index in range(5):
            response = self.client.post(
                reverse("signup"),
                {
                    "username": f"bad{index}",
                    "password1": "short",
                    "password2": "short",
                },
                HTTP_USER_AGENT=f"agent-{index}",
            )
            self.assertEqual(response.status_code, 200)

        limited_response = self.client.post(
            reverse("signup"),
            {
                "username": "bad5",
                "password1": "short",
                "password2": "short",
            },
            HTTP_USER_AGENT="new-agent",
        )

        self.assertEqual(limited_response.status_code, 429)

    def test_non_superuser_cannot_change_users_even_with_permission(self):
        staff = User.objects.create_user(username="staff", password="StrongPass123!", is_staff=True)
        permission = Permission.objects.get(codename="change_user", content_type__app_label="accounts")
        staff.user_permissions.add(permission)
        target = User.objects.create_user(username="target", password="StrongPass123!")
        request = RequestFactory().get("/admin/accounts/user/")
        request.user = staff
        user_admin = CustomUserAdmin(User, AdminSite())

        self.assertFalse(user_admin.has_change_permission(request, target))

    def test_user_admin_does_not_offer_bulk_suspend_action(self):
        admin_user = User.objects.create_superuser(username="root", password="StrongPass123!")
        request = RequestFactory().post("/admin/accounts/user/")
        request.user = admin_user
        user_admin = CustomUserAdmin(User, AdminSite())

        self.assertNotIn("suspend_users", user_admin.get_actions(request))
        self.assertFalse(hasattr(user_admin, "suspend_users"))

    def test_public_profile_hides_suspend_action_without_report_permissions(self):
        moderator = User.objects.create_user(username="limitedmod", password="StrongPass123!", is_staff=True)
        moderator.user_permissions.add(
            Permission.objects.get(codename="suspend_user", content_type__app_label="accounts"),
            Permission.objects.get(codename="moderate_product", content_type__app_label="products"),
        )
        reporter = User.objects.create_user(username="reporter4", password="StrongPass123!")
        target = User.objects.create_user(username="reporteduser", password="StrongPass123!")
        Report.objects.create(reporter=reporter, target_user=target, reason=Report.Reason.ABUSE)
        self.client.force_login(moderator)

        response = self.client.get(reverse("public_profile", kwargs={"public_id": target.public_id}))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "관리자 계정 정지")

    def test_suspend_invalidates_old_session_even_after_reactivation(self):
        admin_user = User.objects.create_superuser(username="root", password="StrongPass123!")
        reporter = User.objects.create_user(username="reporter", password="StrongPass123!")
        user = User.objects.create_user(username="target", password="StrongPass123!")
        Report.objects.create(reporter=reporter, target_user=user, reason=Report.Reason.ABUSE)
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse("profile")).status_code, 200)

        request = RequestFactory().post("/admin/accounts/user/")
        request.user = admin_user
        request.META["REMOTE_ADDR"] = "127.0.0.1"
        report = Report.objects.get(target_user=user)
        suspend_platform_user(
            target_user_id=user.pk,
            actor=admin_user,
            reason="신고 검토 후 관리자 정지",
            request=request,
            source_report_id=report.pk,
        )
        activate_platform_user(
            target_user_id=user.pk,
            actor=admin_user,
            request=request,
            release_reason="세션 무효화 회귀 테스트 후 해제",
        )

        response = self.client.get(reverse("profile"))
        user.refresh_from_db()
        self.assertEqual(user.status, User.Status.ACTIVE)
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])

    def test_authenticated_session_without_session_version_is_logged_out(self):
        user = User.objects.create_user(username="legacy", password="StrongPass123!")
        self.client.force_login(user)
        session = self.client.session
        session.pop("session_version", None)
        session.save()

        response = self.client.get(reverse("profile"))

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])
