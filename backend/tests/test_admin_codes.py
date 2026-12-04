"""Admin authorization and credit/promo invariants without external services.

The in-memory transaction double enforces reads-before-writes, rollback on
failure, and serialized commits. Production uses Firestore transaction retries.
"""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from functools import wraps
from threading import RLock
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from google.api_core.exceptions import AlreadyExists

from main import app
from models.schemas import CreatePromoCode, UpdateUserAccess
from services.credit_service import CreditService
from services.promo_service import ManagementError, PromoService


class Snapshot:
    def __init__(self, ref):
        self.id = ref.path[-1]
        self._data = deepcopy(ref.db.data.get(ref.path))
        self.exists = self._data is not None

    def to_dict(self):
        return deepcopy(self._data)


class Reference:
    def __init__(self, db, path):
        self.db, self.path = db, path

    def collection(self, name):
        return Reference(self.db, (*self.path, name))

    def document(self, name):
        return Reference(self.db, (*self.path, name))

    def get(self, transaction=None):
        if transaction is not None and transaction.writes:
            raise AssertionError("Firestore requires all reads before writes")
        return Snapshot(self)

    def create(self, data):
        with self.db.lock:
            if self.path in self.db.data:
                raise AlreadyExists("already exists")
            self.db.data[self.path] = deepcopy(data)

    def stream(self):
        return [Snapshot(Reference(self.db, path)) for path in list(self.db.data)
                if path[:-1] == self.path]


class Transaction:
    def __init__(self, db):
        self.db, self.writes = db, []

    def update(self, ref, data):
        self.writes.append(("update", ref, deepcopy(data)))

    def create(self, ref, data):
        self.writes.append(("create", ref, deepcopy(data)))


def transactional(function):
    @wraps(function)
    def execute(tx, *args):
        with tx.db.lock:
            result = function(tx, *args)
            updated = deepcopy(tx.db.data)
            for operation, ref, data in tx.writes:
                if operation == "create":
                    if ref.path in updated:
                        raise AlreadyExists("already exists")
                    updated[ref.path] = data
                else:
                    updated[ref.path].update(data)
            tx.db.data = updated
            return result
    return execute


class Database:
    def __init__(self):
        self.data, self.lock = {}, RLock()

    def collection(self, name):
        return Reference(self, (name,))

    def transaction(self):
        return Transaction(self)


class AdminCodeTests(unittest.TestCase):
    def setUp(self):
        self.db = Database()
        self.addCleanup(patch.stopall)
        patch("firebase_admin.firestore.client", return_value=self.db).start()
        patch("firebase_admin.firestore.transactional", side_effect=transactional).start()
        patch("routers.admin.ADMIN_SECRET", "test-secret").start()
        patch("routers.admin.verify_firebase_token", new=AsyncMock(side_effect=self.claims)).start()
        patch("routers.jobs.verify_firebase_token", new=AsyncMock(side_effect=self.claims)).start()
        self.client = TestClient(app)
        self.admin_headers = {"Authorization": "Bearer admin"}
        self.user_headers = {"Authorization": "Bearer user"}
        self.secret_headers = {"X-Admin-Secret": "test-secret"}
        self.user("admin", role="admin", credits=0)
        self.user("user", credits=3)

    @staticmethod
    async def claims(token):
        return {"uid": token, "email": f"{token}@example.com"} if token in {"admin", "user", "new"} else None

    def user(self, uid, **data):
        self.db.data[("users", uid)] = {"uid": uid, "isPaid": False, "plan": "free", **data}

    def create_code(self, code="WELCOME", credits=10, unlimited=False):
        return PromoService.create_code(CreatePromoCode(code=code, credits=credits, unlimited=unlimited), "admin")

    def test_all_management_routes_require_admin(self):
        for method, path, payload in [
            ("get", "/api/admin/codes", None), ("get", "/api/admin/users", None),
            ("post", "/api/admin/codes", {"code": "HELLO", "credits": 10}),
            ("patch", "/api/admin/codes/HELLO/revoke", None),
            ("patch", "/api/admin/users/user/access", {"unlimited": True}),
        ]:
            for headers in ({}, self.user_headers, {"X-Admin-Secret": "wrong"}, {"Authorization": "Bearer invalid"}):
                with self.subTest(method=method, path=path, headers=headers):
                    response = self.client.request(method, path, headers=headers, json=payload)
                    self.assertEqual(response.status_code, 403)

    def test_both_secret_headers_and_firebase_admin_supported_on_both_prefixes(self):
        for prefix in ("/api", "/api/v1"):
            for headers in (self.secret_headers, {"ADMIN_SECRET": "test-secret"}, self.admin_headers):
                self.assertEqual(self.client.get(f"{prefix}/admin/users", headers=headers).status_code, 200)

    def test_disabled_secret_cannot_authorize(self):
        with patch("routers.admin.ADMIN_SECRET", ""):
            self.assertEqual(self.client.get("/api/admin/users", headers=self.secret_headers).status_code, 403)

    def test_role_revocation_takes_effect_on_next_request(self):
        self.db.data[("users", "admin")]["role"] = "user"
        self.assertEqual(self.client.get("/api/admin/users", headers=self.admin_headers).status_code, 403)

    def test_admin_bypasses_zero_balance_and_never_changes_credits(self):
        self.assertTrue(CreditService.has_credits("admin"))
        self.assertEqual(CreditService.deduct_credit("admin"), 0)
        self.assertEqual(CreditService.refund_credit("admin"), 0)
        self.assertEqual(self.db.data[("users", "admin")]["credits"], 0)

    def test_normal_and_paid_credit_behavior(self):
        self.assertEqual(CreditService.deduct_credit("user"), 2)
        self.db.data[("users", "user")].update(isPaid=True, credits=0)
        self.assertTrue(CreditService.has_credits("user"))
        self.assertEqual(CreditService.deduct_credit("user"), 0)
        self.db.data[("users", "user")]["isPaid"] = False
        with self.assertRaises(ValueError):
            CreditService.deduct_credit("user")

    def test_create_normalization_duplicates_and_list_revoked(self):
        response = self.client.post("/api/admin/codes", headers=self.admin_headers, json={"code": " welcome ", "credits": 10})
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["code"], "WELCOME")
        self.assertEqual(self.client.post("/api/admin/codes", headers=self.admin_headers, json={"code": "WELCOME", "credits": 20}).status_code, 409)
        for _ in range(2):
            revoked = self.client.patch("/api/admin/codes/welcome/revoke", headers=self.admin_headers)
            self.assertEqual(revoked.status_code, 200)
            self.assertFalse(revoked.json()["active"])
        listed = self.client.get("/api/admin/codes", headers=self.admin_headers).json()
        self.assertEqual(len(listed), 1)
        self.assertFalse(listed[0]["active"])

    def test_invalid_grants_rejected(self):
        for payload in ({"code": "../bad", "credits": 5}, {"code": "FREE"}, {"code": "FREE", "credits": -1},
                        {"code": "FREE", "credits": 1.5}, {"code": "FREE", "credits": True},
                        {"code": "FREE", "credits": 10, "unlimited": True},
                        {"code": "FREE", "unlimited": True, "active": False}):
            self.assertEqual(self.client.post("/api/admin/codes", headers=self.admin_headers, json=payload).status_code, 422)
        for payload in ({}, {"credits": -1}, {"credits": 0}, {"role": "admin"}, {"unlimited": "true"}):
            self.assertEqual(self.client.patch("/api/admin/users/user/access", headers=self.admin_headers, json=payload).status_code, 422)

    def test_redemption_authentication_and_single_use(self):
        self.create_code()
        self.assertEqual(self.client.post("/api/credits/redeem", json={"code": "WELCOME"}).status_code, 401)
        response = self.client.post("/api/credits/redeem", headers=self.user_headers, json={"code": " welcome "})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["credits"], 13)
        duplicate = self.client.post("/api/credits/redeem", headers=self.user_headers, json={"code": "WELCOME"})
        self.assertEqual(duplicate.status_code, 409)
        self.assertEqual(CreditService.get_balance("user")["credits"], 13)
        self.assertEqual(self.db.data[("promo_codes", "WELCOME")]["redemption_count"], 1)

    def test_redemption_initializes_new_profile(self):
        self.create_code()
        response = self.client.post("/api/credits/redeem", headers={"Authorization": "Bearer new"}, json={"code": "WELCOME"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["credits"], 13)

    def test_each_account_can_redeem_and_different_codes_accumulate(self):
        self.create_code()
        self.create_code("BONUS", 20)
        PromoService.redeem("user", "WELCOME")
        PromoService.redeem("user", "BONUS")
        self.assertEqual(CreditService.get_balance("user")["credits"], 33)
        self.assertEqual(PromoService.redeem("admin", "WELCOME")["credits"], 10)

    def test_concurrent_redemptions_grant_once(self):
        self.create_code()
        def redeem():
            try:
                PromoService.redeem("user", "WELCOME")
                return "ok"
            except ManagementError as exc:
                return exc.status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(list(pool.map(lambda _: redeem(), range(2))), ["ok", 409])
        self.assertEqual(CreditService.get_balance("user")["credits"], 13)

    def test_revoked_and_missing_codes_never_grant(self):
        self.create_code()
        PromoService.revoke_code("WELCOME", "admin")
        for code in ("WELCOME", "MISSING"):
            with self.assertRaises(ManagementError):
                PromoService.redeem("user", code)
        self.assertEqual(CreditService.get_balance("user")["credits"], 3)

    def test_unlimited_promo_revocation_is_immediate(self):
        self.create_code("FOREVER", 0, True)
        PromoService.redeem("user", "FOREVER")
        self.assertTrue(CreditService.get_balance("user")["unlimited"])
        self.assertEqual(CreditService.deduct_credit("user"), 3)
        PromoService.revoke_code("FOREVER", "admin")
        self.assertFalse(CreditService.get_balance("user")["unlimited"])
        self.assertEqual(CreditService.deduct_credit("user"), 2)

    def test_other_grants_survive_code_revocation(self):
        for code in ("FIRST", "SECOND"):
            self.create_code(code, 0, True)
            PromoService.redeem("user", code)
        PromoService.revoke_code("FIRST", "admin")
        self.assertTrue(CreditService.get_balance("user")["unlimited"])
        PromoService.update_access("user", UpdateUserAccess(unlimited=True), "admin")
        PromoService.revoke_code("SECOND", "admin")
        self.assertTrue(CreditService.get_balance("user")["unlimited"])

    def test_admin_grants_and_revokes_user_access_without_resetting_credits(self):
        self.create_code("FOREVER", 0, True)
        PromoService.redeem("user", "FOREVER")
        response = self.client.patch("/api/admin/users/user/access", headers=self.admin_headers, json={"credits": 7, "unlimited": True})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["credits"], 10)
        self.assertTrue(response.json()["unlimited"])
        self.db.data[("users", "user")]["isPaid"] = True
        response = self.client.patch("/api/admin/users/user/access", headers=self.admin_headers, json={"unlimited": False})
        self.assertFalse(response.json()["unlimited"])
        self.assertEqual(response.json()["credits"], 10)
        with self.assertRaises(ManagementError):
            PromoService.redeem("user", "FOREVER")

    def test_missing_resources_and_admin_access_revoke(self):
        self.assertEqual(self.client.patch("/api/admin/codes/MISSING/revoke", headers=self.admin_headers).status_code, 404)
        self.assertEqual(self.client.patch("/api/admin/users/missing/access", headers=self.admin_headers, json={"credits": 5}).status_code, 404)
        self.assertEqual(self.client.patch("/api/admin/users/admin/access", headers=self.admin_headers, json={"unlimited": False}).status_code, 409)

    def test_grants_do_not_disclose_internal_profile_fields(self):
        self.db.data[("users", "user")]["privateField"] = "private"
        data = self.client.get("/api/admin/users", headers=self.admin_headers).json()
        self.assertFalse(any("privateField" in item for item in data))

    def test_refunds_use_actual_charge_after_access_changes_and_are_idempotent(self):
        self.assertEqual(CreditService.deduct_credit("user", "paid-job"), 2)
        PromoService.update_access("user", UpdateUserAccess(unlimited=True), "admin")
        self.assertEqual(CreditService.refund_credit("user", "paid-job"), 3)
        self.assertEqual(CreditService.refund_credit("user", "paid-job"), 3)
        CreditService.deduct_credit("user", "free-job")
        PromoService.update_access("user", UpdateUserAccess(unlimited=False), "admin")
        self.assertEqual(CreditService.refund_credit("user", "free-job"), 3)

    def test_admin_charge_never_mints_refund_after_demotion(self):
        CreditService.deduct_credit("admin", "admin-job")
        self.db.data[("users", "admin")]["role"] = "user"
        self.assertEqual(CreditService.refund_credit("admin", "admin-job"), 0)

    def test_patch_cors_preflight(self):
        response = self.client.options("/api/admin/users/user/access", headers={
            "Origin": "http://localhost:3000", "Access-Control-Request-Method": "PATCH",
            "Access-Control-Request-Headers": "Authorization,ADMIN_SECRET",
        })
        self.assertEqual(response.status_code, 200)


if __name__ == "__main__":
    unittest.main()
