"""Supabase JWT checks, role gating, history storage and session ownership.
Supabase is faked: no network and no real keys."""

import io
import os
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient
from PIL import Image

from app.core import auth, history
from app.core.auth import CurrentUser, require_admin, require_user
from app.main import app
from app.routers.simulation import simulation_service

USER_ID = "11111111-1111-4111-8111-111111111111"
ADMIN_ID = "22222222-2222-4222-8222-222222222222"
TOKEN = "aaa.bbb.ccc"
BEARER = {"Authorization": "Bearer " + TOKEN}


def reply(status=200, body=None):
    response = Mock(status_code=status, ok=status < 400)
    response.json.return_value = body
    return response


class SupabaseEnvTestCase(unittest.TestCase):
    def setUp(self):
        patcher = patch.dict(os.environ, {
            "SUPABASE_URL": "https://example-project.supabase.test",
            "SUPABASE_ANON_KEY": "anon-test-key",
            "SUPABASE_SERVICE_ROLE_KEY": "service-test-key",
        })
        patcher.start()
        self.addCleanup(patcher.stop)
        auth.clear_auth_cache()
        self.addCleanup(auth.clear_auth_cache)
        self.client = TestClient(app)


class TokenVerificationTests(SupabaseEnvTestCase):
    def fake_get(self, user_id=USER_ID, role="user", user_status=200):
        def get(url, **kwargs):
            if url.endswith("/auth/v1/user"):
                return reply(user_status, {"id": user_id, "email": "a@example.test"})
            return reply(200, [{"role": role}])
        return Mock(side_effect=get)

    def test_missing_or_malformed_header_is_401_without_calling_supabase(self):
        with patch.object(auth.requests, "get") as get:
            for headers in ({}, {"Authorization": "Basic abc"},
                            {"Authorization": "Bearer notajwt"},
                            {"Authorization": "Bearer " + "a." * 3000 + "b"}):
                with self.subTest(headers=headers):
                    self.assertEqual(self.client.get("/api/me", headers=headers).status_code, 401)
        get.assert_not_called()

    def test_valid_token_returns_the_user_and_checks_the_token_with_the_anon_key(self):
        get = self.fake_get()
        with patch.object(auth.requests, "get", get):
            response = self.client.get("/api/me", headers=BEARER)
        self.assertEqual(response.json(), {"id": USER_ID, "email": "a@example.test", "role": "user"})
        for call in get.call_args_list:
            if call.args[0].endswith("/auth/v1/user"):
                self.assertEqual(call.kwargs["headers"]["apikey"], "anon-test-key")
                self.assertNotIn("service-test-key", str(call))

    def test_role_is_read_with_the_service_key_and_filtered_to_the_caller(self):
        get = self.fake_get(ADMIN_ID, "admin")
        with patch.object(auth.requests, "get", get):
            self.client.get("/api/me", headers=BEARER)
        role_call = [c for c in get.call_args_list if c.args[0].endswith("/rest/v1/profiles")][0]
        self.assertEqual(role_call.kwargs["headers"]["apikey"], "service-test-key")
        self.assertEqual(role_call.kwargs["params"]["id"], "eq." + ADMIN_ID)

    def test_role_lookup_falls_back_to_the_user_token_without_a_service_key(self):
        get = self.fake_get(ADMIN_ID, "admin")
        with patch.dict(os.environ, {"SUPABASE_SERVICE_ROLE_KEY": ""}), \
                patch.object(auth.requests, "get", get):
            role = self.client.get("/api/me", headers=BEARER).json()["role"]
        role_call = [c for c in get.call_args_list if c.args[0].endswith("/rest/v1/profiles")][0]
        self.assertEqual(role, "admin")
        self.assertEqual(role_call.kwargs["headers"]["Authorization"], "Bearer " + TOKEN)

    def test_failed_role_lookup_gives_user_and_is_not_cached(self):
        state = {"fail": True}

        def get(url, **kwargs):
            if url.endswith("/auth/v1/user"):
                return reply(200, {"id": ADMIN_ID, "email": "a@example.test"})
            return reply(403, {}) if state["fail"] else reply(200, [{"role": "admin"}])

        with patch.object(auth.requests, "get", Mock(side_effect=get)):
            self.assertEqual(self.client.get("/api/me", headers=BEARER).json()["role"], "user")
            state["fail"] = False
            self.assertEqual(self.client.get("/api/me", headers=BEARER).json()["role"], "admin")

    def test_missing_profile_row_is_user(self):
        def get(url, **kwargs):
            if url.endswith("/auth/v1/user"):
                return reply(200, {"id": USER_ID, "email": "a@example.test"})
            return reply(200, [])
        with patch.object(auth.requests, "get", Mock(side_effect=get)):
            self.assertEqual(self.client.get("/api/me", headers=BEARER).json()["role"], "user")

    def test_admin_role_comes_from_the_profile_row(self):
        with patch.object(auth.requests, "get", self.fake_get(ADMIN_ID, "admin")):
            self.assertEqual(self.client.get("/api/me", headers=BEARER).json()["role"], "admin")

    def test_repeat_calls_use_the_cache(self):
        get = self.fake_get()
        with patch.object(auth.requests, "get", get):
            self.client.get("/api/me", headers=BEARER)
            self.client.get("/api/me", headers=BEARER)
        self.assertEqual(get.call_count, 2)  # one user lookup + one role lookup, once

    def test_rejected_token_is_401_and_outage_is_503(self):
        with patch.object(auth.requests, "get", self.fake_get(user_status=401)):
            self.assertEqual(self.client.get("/api/me", headers=BEARER).status_code, 401)
        auth.clear_auth_cache()
        with patch.object(auth.requests, "get",
                          Mock(side_effect=auth.requests.ConnectionError("down"))):
            self.assertEqual(self.client.get("/api/me", headers=BEARER).status_code, 503)

    def test_unconfigured_server_fails_closed(self):
        with patch.dict(os.environ, {"SUPABASE_URL": ""}):
            self.assertEqual(self.client.get("/api/me", headers=BEARER).status_code, 503)

    def test_every_protected_route_needs_a_token(self):
        for method, path in (("post", "/api/academic/sslc"), ("post", "/api/academic/hsc"),
                             ("post", "/api/report"),
                             ("post", "/api/simulation/scanner/sessions"),
                             ("get", "/api/history"), ("delete", "/api/history"),
                             ("delete", f"/api/history/{USER_ID}"),
                             ("get", "/api/admin/history"),
                             ("get", "/api/admin/users"),
                             ("get", "/api/history/summary"), ("get", "/api/admin/summary")):
            with self.subTest(path=path):
                self.assertEqual(getattr(self.client, method)(path).status_code, 401)
        self.assertEqual(self.client.get("/").status_code, 200)  # health stays public


class RoleAndHistoryRouteTests(SupabaseEnvTestCase):
    def sign_in(self, user_id, role):
        app.dependency_overrides[require_user] = lambda: CurrentUser(user_id, "x@example.test", role)
        self.addCleanup(app.dependency_overrides.clear)

    def test_admin_routes_reject_normal_users(self):
        self.sign_in(USER_ID, "user")
        for method, path in (("get", "/api/admin/history"), ("get", "/api/admin/users"),
                             ("patch", f"/api/admin/users/{ADMIN_ID}/role")):
            with self.subTest(path=path):
                kwargs = {"json": {"role": "admin"}} if method == "patch" else {}
                self.assertEqual(getattr(self.client, method)(path, **kwargs).status_code, 403)

    def test_my_history_is_scoped_to_the_caller(self):
        self.sign_in(USER_ID, "user")
        with patch.object(history.requests, "request", return_value=reply(200, [])) as request:
            self.client.get("/api/history?user_id=" + ADMIN_ID)  # attempt to read someone else's
        params = dict(request.call_args.kwargs["params"])
        self.assertEqual(params["user_id"], "eq." + USER_ID)
        self.assertEqual(request.call_args.kwargs["headers"]["apikey"], "service-test-key")

    def test_admin_filters_are_validated_and_forwarded(self):
        self.sign_in(ADMIN_ID, "admin")
        with patch.object(history.requests, "request", return_value=reply(200, [])) as request:
            ok = self.client.get(f"/api/admin/history?verdict=FAKE&doc_type=sslc"
                                 f"&user_id={USER_ID}&since=2026-12-01&until=2026-12-31")
            bad = [self.client.get("/api/admin/history?" + q).status_code for q in (
                "verdict=FAKE)or(1=1", "doc_type=x", "user_id=not-a-uuid",
                "since=yesterday", "limit=1000")]
        self.assertEqual(ok.status_code, 200)
        params = dict(request.call_args.kwargs["params"])
        self.assertEqual(params["verdict"], "eq.FAKE")
        self.assertEqual(params["user_id"], "eq." + USER_ID)
        self.assertEqual(bad, [422] * 5)

    def test_role_change_rules(self):
        self.sign_in(ADMIN_ID, "admin")
        patch_row = {"id": USER_ID, "email": "u@example.test", "role": "admin"}
        with patch.object(history.requests, "request", return_value=reply(200, [patch_row])) as request:
            changed = self.client.patch(f"/api/admin/users/{USER_ID}/role", json={"role": "admin"})
            self_change = self.client.patch(f"/api/admin/users/{ADMIN_ID.upper()}/role", json={"role": "user"})
            bad_role = self.client.patch(f"/api/admin/users/{USER_ID}/role", json={"role": "root"})
        self.assertEqual(changed.status_code, 200)
        self.assertEqual(self_change.status_code, 400)
        self.assertEqual(bad_role.status_code, 422)
        self.assertEqual(request.call_count, 1)
        self.assertEqual(request.call_args.kwargs["json"], {"role": "admin"})

    def test_history_endpoints_say_503_without_the_service_key(self):
        self.sign_in(USER_ID, "user")
        with patch.dict(os.environ, {"SUPABASE_SERVICE_ROLE_KEY": ""}):
            self.assertEqual(self.client.get("/api/history").status_code, 503)
            self.assertEqual(self.client.delete("/api/history").status_code, 503)
            self.assertEqual(self.client.delete(f"/api/history/{USER_ID}").status_code, 503)

    def test_delete_history_record_owner_admin_forbidden_and_missing(self):
        record_id = "33333333-3333-4333-8333-333333333333"
        missing_id = "44444444-4444-4444-8444-444444444444"

        # Owner delete succeeds
        self.sign_in(USER_ID, "user")
        with patch.object(
            history.requests,
            "request",
            side_effect=[
                reply(200, [{"id": record_id, "user_id": USER_ID}]),
                reply(200, [{"id": record_id}]),
            ],
        ) as req:
            res = self.client.delete(f"/api/history/{record_id}")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json(), {"deleted": 1, "id": record_id})
        self.assertEqual(req.call_args_list[1].args[0], "DELETE")
        del_params = dict(req.call_args_list[1].kwargs["params"])
        self.assertEqual(del_params, {"id": f"eq.{record_id}", "user_id": f"eq.{USER_ID}"})

        # Cross-user delete by non-admin is 403 and never sends DELETE
        with patch.object(
            history.requests,
            "request",
            return_value=reply(200, [{"id": record_id, "user_id": ADMIN_ID}]),
        ) as req:
            forbidden = self.client.delete(f"/api/history/{record_id}")
        self.assertEqual(forbidden.status_code, 403)
        self.assertEqual(req.call_count, 1)
        self.assertEqual(req.call_args.args[0], "GET")

        # Unknown record ID is 404, invalid UUID is 422
        with patch.object(history.requests, "request", return_value=reply(200, [])) as req:
            missing = self.client.delete(f"/api/history/{missing_id}")
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(req.call_count, 1)
        self.assertEqual(self.client.delete("/api/history/not-a-uuid").status_code, 422)

        # Admin can delete another user's record
        self.sign_in(ADMIN_ID, "admin")
        with patch.object(
            history.requests,
            "request",
            side_effect=[
                reply(200, [{"id": record_id, "user_id": USER_ID}]),
                reply(200, [{"id": record_id}]),
            ],
        ) as req:
            admin_del = self.client.delete(f"/api/history/{record_id}")
        self.assertEqual(admin_del.status_code, 200)
        self.assertEqual(dict(req.call_args_list[1].kwargs["params"]), {"id": f"eq.{record_id}"})

    def test_clear_history_user_scoped_and_admin_bulk_only(self):
        self.sign_in(USER_ID, "user")
        with patch.object(
            history.requests,
            "request",
            return_value=reply(200, [{"id": "a"}, {"id": "b"}]),
        ) as req:
            cleared = self.client.delete("/api/history")
        self.assertEqual(cleared.status_code, 200)
        self.assertEqual(cleared.json(), {"deleted": 2, "scope": "user"})
        self.assertEqual(dict(req.call_args.kwargs["params"]), {"user_id": f"eq.{USER_ID}"})

        # Non-admin cannot clear all users or another user's history
        with patch.object(history.requests, "request") as req:
            self.assertEqual(self.client.delete("/api/history?all_users=true").status_code, 403)
            self.assertEqual(self.client.delete(f"/api/history?user_id={ADMIN_ID}").status_code, 403)
        req.assert_not_called()

        # Admin bulk clear
        self.sign_in(ADMIN_ID, "admin")
        with patch.object(
            history.requests,
            "request",
            return_value=reply(200, [{"id": "a"}, {"id": "b"}, {"id": "c"}]),
        ) as req:
            bulk = self.client.delete("/api/history?all_users=true")
        self.assertEqual(bulk.status_code, 200)
        self.assertEqual(bulk.json(), {"deleted": 3, "scope": "all"})
        self.assertEqual(dict(req.call_args.kwargs["params"]), {"id": "not.is.null"})


class RecordVerificationTests(SupabaseEnvTestCase):
    user = CurrentUser(USER_ID, "a@example.test", "user")
    result = {
        "final_decision": "GENUINE", "confidence_score": 99,
        "extracted_metadata": {"candidate_name": "A", "raw_text": "WHOLE CERTIFICATE TEXT"},
        "qr_verification": {"domain": "verification.tn.gov.in"},
    }

    def test_saves_a_summary_without_raw_ocr_text(self):
        with patch.object(history.requests, "request", return_value=reply(201)) as request:
            history.record_verification(self.user, "SSLC", "C:\\scans\\cert.png", self.result)
        row = request.call_args.kwargs["json"]
        self.assertEqual((row["user_id"], row["doc_type"], row["filename"], row["verdict"],
                          row["confidence"], row["qr_domain"]),
                         (USER_ID, "sslc", "cert.png" if os.name == "nt" else "C:\\scans\\cert.png",
                          "GENUINE", 99, "verification.tn.gov.in"))
        self.assertNotIn("raw_text", row["result_json"]["extracted_metadata"])
        self.assertIn("raw_text", self.result["extracted_metadata"])  # caller's copy untouched

    def test_skips_errors_non_results_and_missing_key_and_never_raises(self):
        with patch.object(history.requests, "request") as request:
            history.record_verification(self.user, "sslc", "a.png", {"final_decision": "ERROR"})
            history.record_verification(self.user, "sslc", "a.png", None)
            with patch.dict(os.environ, {"SUPABASE_SERVICE_ROLE_KEY": ""}):
                history.record_verification(self.user, "sslc", "a.png", self.result)
        request.assert_not_called()
        with patch.object(history.requests, "request", side_effect=OSError("secret-detail")):
            history.record_verification(self.user, "sslc", "a.png", self.result)

    def test_verification_route_records_for_the_caller(self):
        app.dependency_overrides[require_user] = lambda: self.user
        self.addCleanup(app.dependency_overrides.clear)
        png = io.BytesIO()
        Image.new("RGB", (850, 1100), "white").save(png, format="PNG")
        with patch("app.routers.academic.record_verification") as record:
            response = self.client.post(
                "/api/academic/sslc", files={"file": ("blank.png", png.getvalue(), "image/png")})
        self.assertEqual(response.status_code, 200)
        user, doc_type, filename, result = record.call_args.args
        self.assertEqual((user, doc_type, filename), (self.user, "sslc", "blank.png"))
        self.assertEqual(result["final_decision"], response.json()["final_decision"])


class SessionOwnershipTests(SupabaseEnvTestCase):
    def test_other_users_cannot_touch_a_session(self):
        simulation_service._sessions.clear()
        self.addCleanup(simulation_service._sessions.clear)
        owner = CurrentUser(USER_ID, None, "user")
        other = CurrentUser(ADMIN_ID, None, "admin")  # even admins: not their session
        self.addCleanup(app.dependency_overrides.clear)

        app.dependency_overrides[require_user] = lambda: owner
        session_id = self.client.post("/api/simulation/scanner/sessions",
                                      json={"doc_type": "sslc"}).json()["session_id"]
        base = f"/api/simulation/scanner/sessions/{session_id}"
        self.assertEqual(self.client.post(base + "/imaging/step-1").status_code, 200)

        app.dependency_overrides[require_user] = lambda: other
        self.assertEqual(self.client.post(base + "/imaging/step-1").status_code, 404)
        self.assertEqual(self.client.post(base + "/imaging/step-3").status_code, 404)
        self.assertEqual(self.client.get(base + "/report").status_code, 404)

    def test_non_string_doc_type_is_422_not_500(self):
        app.dependency_overrides[require_user] = lambda: CurrentUser(USER_ID, None, "user")
        self.addCleanup(app.dependency_overrides.clear)
        for value in (5, None, ["sslc"]):
            response = self.client.post("/api/simulation/scanner/sessions", json={"doc_type": value})
            self.assertEqual(response.status_code, 422, value)


class EnvLoadingTests(unittest.TestCase):
    def test_loads_only_allowed_keys_without_overriding_or_printing(self):
        import tempfile
        from contextlib import redirect_stdout
        from pathlib import Path
        from app.core.env_settings import load_env_settings

        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ):
            path = Path(folder) / ".env"
            path.write_text("SUPABASE_URL=https://from-file.test\n"
                            "SUPABASE_SERVICE_ROLE_KEY=secret-from-file\n"
                            "SOMETHING_ELSE=x\n", encoding="utf-8-sig")
            os.environ["SUPABASE_URL"] = "https://already-set.test"
            os.environ.pop("SUPABASE_SERVICE_ROLE_KEY", None)
            os.environ.pop("SOMETHING_ELSE", None)
            output = io.StringIO()
            with redirect_stdout(output):
                load_env_settings([path, Path(folder) / "missing.env"])

            self.assertEqual(os.environ["SUPABASE_URL"], "https://already-set.test")
            self.assertEqual(os.environ["SUPABASE_SERVICE_ROLE_KEY"], "secret-from-file")
            self.assertNotIn("SOMETHING_ELSE", os.environ)
            self.assertEqual(output.getvalue(), "")

    def test_server_startup_loads_the_env_files(self):
        with patch("app.main.load_env_settings") as load:
            with TestClient(app):
                pass
        load.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()


class SummaryTests(SupabaseEnvTestCase):
    ROWS = [
        {"user_id": USER_ID, "doc_type": "sslc", "verdict": "GENUINE", "confidence": 90,
         "created_at": "2026-12-20T10:00:00+00:00"},
        {"user_id": USER_ID, "doc_type": "hsc", "verdict": "FAKE", "confidence": 70,
         "created_at": "2026-12-21T10:00:00+00:00"},
        {"user_id": ADMIN_ID, "doc_type": "sslc", "verdict": "SUSPICIOUS", "confidence": 50,
         "created_at": "2026-12-21T12:00:00+00:00"},
    ]

    def test_summary_counts_and_per_user_stats(self):
        with patch.object(history.requests, "request", return_value=reply(200, self.ROWS)):
            out = history.summarize(per_user=True)
        self.assertEqual(out["total"], 3)
        self.assertEqual(out["by_verdict"]["GENUINE"], 1)
        self.assertEqual(out["by_doc_type"], {"sslc": 2, "hsc": 1, "nptel": 0})
        self.assertEqual(out["average_confidence"], 70)
        self.assertEqual(out["by_day"][-1], {"date": "2026-12-21", "count": 2})
        self.assertEqual(out["per_user"][USER_ID]["count"], 2)
        self.assertEqual(out["per_user"][USER_ID]["last_active"], "2026-12-21T10:00:00+00:00")
        self.assertFalse(out["truncated"])

    def test_my_summary_is_scoped_to_the_caller(self):
        app.dependency_overrides[require_user] = lambda: CurrentUser(USER_ID, "a@example.test", "user")
        self.addCleanup(app.dependency_overrides.clear)
        with patch.object(history.requests, "request", return_value=reply(200, [])) as req:
            self.assertEqual(self.client.get("/api/history/summary").status_code, 200)
        self.assertIn(("user_id", "eq." + USER_ID), req.call_args.kwargs["params"])
        self.assertEqual(self.client.get("/api/admin/summary").status_code, 403)
