"""Login by emailed link, and the cookie that keeps a resident logged in."""
from datetime import datetime, timedelta
from http.cookies import SimpleCookie

import jwt
from fastapi.testclient import TestClient

import invite
from conftest import INVITE_URL, JWT_SECRET
from main import app
from models import AuthSession, Resident, ResidentStatus

CHROME_WINDOWS = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/120.0.0.0 Safari/537.36"
)
FIREFOX_MAC = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10.15; rv:121.0) Gecko/20100101 Firefox/121.0"
SAFARI_IPHONE = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_2 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) "
    "Version/17.2 Mobile/15E148 Safari/604.1"
)


def stored_login_token(db, resident) -> str | None:
    db.expire_all()
    return db.get(Resident, resident.id).login_token


class TestRequestAccess:
    def test_active_resident_gets_a_resident_portal_link(self, client, db, make_resident, outbox):
        resident = make_resident(email="anna@example.com")

        response = client.post("/auth/request-access", params={"email": "anna@example.com"})

        assert response.status_code == 200
        assert response.json()["success"] is True
        token = stored_login_token(db, resident)
        assert token
        assert len(outbox) == 1
        assert outbox[0]["recipient"] == "anna@example.com"
        assert f"{INVITE_URL}/login?token={token}" in outbox[0]["body"]

    def test_management_flow_links_to_the_management_portal(self, client, db, make_resident, outbox):
        resident = make_resident(email="anna@example.com")

        client.post("/auth/request-access", params={"email": "anna@example.com", "flow": "management"})

        token = stored_login_token(db, resident)
        assert "https://charge.example.test/management-ui/login?token=" + token in outbox[0]["body"]
        assert "Management" in outbox[0]["subject"]

    def test_the_management_portal_is_only_mailed_to_managers(self, client, db, make_resident, outbox):
        resident = make_resident(email="anna@example.com", roles="resident")

        response = client.post("/auth/request-access", params={"email": "anna@example.com", "flow": "management"})

        # The same answer as for an unknown address, so it does not tell who exists.
        assert response.status_code == 200
        assert response.json()["message"] == "If your email is registered, you will receive a login link shortly."
        assert outbox == []
        assert stored_login_token(db, resident) is None

    def test_a_manager_who_is_not_a_resident_can_use_the_resident_portal_link(self, client, make_resident, outbox):
        make_resident(email="boss@example.com", roles="manager")

        client.post("/auth/request-access", params={"email": "boss@example.com"})

        assert len(outbox) == 1

    def test_the_mail_has_a_styled_html_version_next_to_the_text(self, client, db, make_resident, outbox):
        resident = make_resident(email="anna@example.com")

        client.post("/auth/request-access", params={"email": "anna@example.com"})

        token = stored_login_token(db, resident)
        html = outbox[0]["html"]
        assert f'href="{INVITE_URL}/login?token={token}"' in html
        assert "#0d9488" in html and "Inter" in html
        assert "Sign in" in html and "expires in 1 hour" in html

    def test_the_link_is_valid_for_one_hour(self, client, db, make_resident):
        resident = make_resident()

        client.post("/auth/request-access", params={"email": resident.email})

        db.expire_all()
        expires = db.get(Resident, resident.id).login_expires_at
        assert timedelta(minutes=59) < expires - datetime.utcnow() <= timedelta(hours=1)

    def test_asking_again_right_away_sends_no_second_mail(self, client, db, make_resident, outbox):
        resident = make_resident(email="anna@example.com")

        first = client.post("/auth/request-access", params={"email": "anna@example.com"})
        token = stored_login_token(db, resident)
        again = client.post("/auth/request-access", params={"email": "anna@example.com"})

        assert again.status_code == 200
        assert again.json() == first.json()
        assert len(outbox) == 1
        assert stored_login_token(db, resident) == token

    def test_asking_again_after_a_minute_sends_a_new_mail(self, client, db, make_resident, outbox):
        resident = make_resident(email="anna@example.com")
        client.post("/auth/request-access", params={"email": "anna@example.com"})
        db.expire_all()
        db.get(Resident, resident.id).login_expires_at = datetime.utcnow() + timedelta(minutes=58)
        db.commit()

        client.post("/auth/request-access", params={"email": "anna@example.com"})

        assert len(outbox) == 2

    def test_unknown_email_gets_the_same_answer_and_no_mail(self, client, outbox):
        known = client.post("/auth/request-access", params={"email": "nobody@example.com"})

        assert known.status_code == 200
        assert known.json()["message"] == "If your email is registered, you will receive a login link shortly."
        assert outbox == []

    def test_invited_resident_gets_no_mail(self, client, make_resident, outbox):
        make_resident(email="new@example.com", status=ResidentStatus.INVITED)

        response = client.post("/auth/request-access", params={"email": "new@example.com"})

        assert response.status_code == 200
        assert outbox == []

    def test_unknown_flow_is_rejected(self, client, make_resident, outbox):
        make_resident(email="anna@example.com")

        response = client.post("/auth/request-access", params={"email": "anna@example.com", "flow": "admin"})

        assert response.status_code == 400
        assert outbox == []

    def test_mail_failure_is_reported(self, client, make_resident, monkeypatch):
        make_resident(email="anna@example.com")

        class BrokenSender:
            def send_email(self, **_):
                raise RuntimeError("SES is down")

        monkeypatch.setattr(invite, "SESEmailSender", BrokenSender)

        response = client.post("/auth/request-access", params={"email": "anna@example.com"})

        assert response.status_code == 500


class TestLogin:
    def request_link(self, client, db, resident) -> str:
        client.post("/auth/request-access", params={"email": resident.email})
        return stored_login_token(db, resident)

    def test_link_logs_the_resident_in(self, client, db, make_resident):
        resident = make_resident()
        token = self.request_link(client, db, resident)

        response = client.post(f"/auth/login/{token}")

        assert response.status_code == 200
        cookie = response.headers["set-cookie"]
        assert "auth_token=" in cookie and "HttpOnly" in cookie and "samesite=lax" in cookie.lower()
        payload = jwt.decode(response.cookies["auth_token"], JWT_SECRET, algorithms=["HS256"])
        assert payload["resident_id"] == resident.id
        validated = client.get("/auth/validate")
        assert validated.status_code == 200
        assert validated.json() == {
            "resident_id": resident.id, "email": resident.email,
            "full_name": resident.full_name, "status": "active",
            "roles": ["manager", "resident"],
            "household_id": resident.household_id,
            "is_main_member": True,
            "household_head_id": None,
            "residency_start_date": None,
            "residency_end_date": None,
            "residency_state": "active",
            "location_id": resident.location_id,
            "location": {
                "id": resident.location_id, "street_name": None, "house_number": None, "house_number_suffix": None,
                "zip_code": None, "city": None, "description": resident.location.description,
                "label": resident.location.description,
            },
        }

    def test_validating_for_the_management_portal_needs_the_manager_role(self, login_as, make_resident):
        only_resident = login_as(make_resident(email="anna@example.com", roles="resident"))
        manager = login_as(make_resident(email="boss@example.com", roles="manager"))

        assert only_resident.get("/auth/validate", params={"flow": "management"}).status_code == 403
        assert only_resident.get("/auth/validate").status_code == 200
        assert manager.get("/auth/validate", params={"flow": "management"}).status_code == 200

    def test_validate_returns_the_roles_and_the_location(self, login_as, make_resident):
        head = make_resident(email="anna@example.com", roles="resident", street_name="Hoofdstraat", house_number="12", house_number_suffix="A")
        member = make_resident(email="bob@example.com", roles="resident", household_head_id=head.id)

        body = login_as(member).get("/auth/validate").json()

        assert body["roles"] == ["resident"]
        assert body["household_head_id"] == head.id
        assert body["location_id"] == head.location_id
        assert body["location"]["label"] == "Hoofdstraat 12 A"

    def test_the_cookie_is_secure_when_the_browser_used_https(self, client, db, make_resident):
        token = self.request_link(client, db, make_resident())

        response = client.post(f"/auth/login/{token}", headers={"X-Forwarded-Proto": "https"})

        assert "secure" in response.headers["set-cookie"].lower()

    def test_link_works_only_once(self, client, db, make_resident):
        token = self.request_link(client, db, make_resident())

        assert client.post(f"/auth/login/{token}").status_code == 200
        assert client.post(f"/auth/login/{token}").status_code == 404

    def test_unknown_token_is_refused(self, client):
        assert client.post("/auth/login/not-a-token").status_code == 404

    def test_expired_link_is_refused(self, client, db, make_resident):
        resident = make_resident()
        token = self.request_link(client, db, resident)
        db.get(Resident, resident.id).login_expires_at = datetime.utcnow() - timedelta(minutes=1)
        db.commit()

        response = client.post(f"/auth/login/{token}")

        assert response.status_code == 400
        assert "expired" in response.json()["detail"]

    def test_resident_who_is_no_longer_active_cannot_log_in(self, client, db, make_resident):
        resident = make_resident(
            status=ResidentStatus.INVITED, login_token="stale", login_expires_at=datetime.utcnow() + timedelta(hours=1),
        )

        assert client.post("/auth/login/stale").status_code == 400


class TestLogout:
    def test_logging_out_ends_the_session(self, client, db, make_resident):
        resident = make_resident()
        client.post("/auth/request-access", params={"email": resident.email})
        client.post(f"/auth/login/{stored_login_token(db, resident)}")
        assert client.get("/auth/validate").status_code == 200

        response = client.post("/auth/logout")

        assert response.status_code == 200
        cookie = response.headers["set-cookie"].lower()
        assert "auth_token=" in cookie and "max-age=0" in cookie and "httponly" in cookie
        assert client.get("/auth/validate").status_code == 401

    def test_logging_out_without_a_session_is_fine(self, client):
        assert client.post("/auth/logout").status_code == 200

    def test_the_cookie_is_removed_with_the_same_security_flags_it_was_set_with(self, client):
        response = client.post("/auth/logout", headers={"X-Forwarded-Proto": "https"})

        assert "secure" in response.headers["set-cookie"].lower()


class TestValidate:
    def test_without_cookie(self, client):
        response = client.get("/auth/validate")

        assert response.status_code == 401
        assert response.json()["detail"] == "Missing auth token"

    def test_garbage_cookie(self, client):
        client.cookies.set("auth_token", "garbage")

        assert client.get("/auth/validate").json()["detail"] == "Invalid auth token"

    def test_cookie_signed_with_another_secret(self, client, me):
        client.cookies.set("auth_token", jwt.encode({"resident_id": me.id}, "another-secret-another-secret-123456", algorithm="HS256"))

        assert client.get("/auth/validate").status_code == 401

    def test_expired_cookie(self, client, me):
        client.cookies.set("auth_token", jwt.encode(
            {"resident_id": me.id, "exp": datetime.utcnow() - timedelta(seconds=5)}, JWT_SECRET, algorithm="HS256"))

        assert client.get("/auth/validate").status_code == 401

    def test_cookie_of_a_resident_that_does_not_exist(self, client, outbox):
        client.cookies.set("auth_token", invite.generate_auth_token(9999, "missing"))

        assert client.get("/auth/validate").status_code == 404

    def test_cookie_of_a_resident_that_is_not_active(self, login_as, make_resident):
        invited = make_resident(email="new@example.com", status=ResidentStatus.INVITED)

        response = login_as(invited).get("/auth/validate")

        assert response.status_code == 401
        assert response.json()["detail"] == "Account is not active"


class TestDescribeDevice:
    def test_browser_and_os(self):
        assert invite.describe_device(CHROME_WINDOWS) == "Chrome on Windows"
        assert invite.describe_device(FIREFOX_MAC) == "Firefox on macOS"
        assert invite.describe_device(SAFARI_IPHONE) == "Safari on iPhone"
        edge = CHROME_WINDOWS.replace("Safari/537.36", "Safari/537.36 Edg/120.0.0.0")
        assert invite.describe_device(edge) == "Edge on Windows"
        android = (
            "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Mobile Safari/537.36"
        )
        assert invite.describe_device(android) == "Chrome on Android"

    def test_unknown(self):
        assert invite.describe_device(None) == "Unknown device"
        assert invite.describe_device("   ") == "Unknown device"
        assert invite.describe_device("not a browser") == "Unknown device"


class TestSessions:
    def sign_in(self, client, db, resident, user_agent: str) -> TestClient:
        client.post("/auth/request-access", params={"email": resident.email})
        browser = TestClient(app)
        response = browser.post(
            f"/auth/login/{stored_login_token(db, resident)}",
            headers={"User-Agent": user_agent},
        )
        assert response.status_code == 200
        return browser

    def test_two_logins_are_two_devices_and_the_list_marks_this_one(self, client, db, make_resident):
        resident = make_resident()
        self.sign_in(client, db, resident, SAFARI_IPHONE)
        laptop = self.sign_in(client, db, resident, CHROME_WINDOWS)

        db.expire_all()
        assert db.query(AuthSession).filter(AuthSession.resident_id == resident.id).count() == 2
        devices = laptop.get("/auth/sessions").json()
        assert [device["device_name"] for device in devices] == ["Chrome on Windows", "Safari on iPhone"]
        assert [device["is_current"] for device in devices] == [True, False]
        assert devices[0]["created"] and devices[0]["last_used_at"]

    def test_signing_out_one_device_leaves_the_other_signed_in(self, client, db, make_resident):
        resident = make_resident()
        phone = self.sign_in(client, db, resident, SAFARI_IPHONE)
        laptop = self.sign_in(client, db, resident, CHROME_WINDOWS)
        phone_id = next(device["id"] for device in laptop.get("/auth/sessions").json() if not device["is_current"])

        assert laptop.delete(f"/auth/sessions/{phone_id}").status_code == 200

        assert phone.get("/auth/validate").status_code == 401
        assert laptop.get("/auth/validate").status_code == 200

    def test_signing_out_this_device_removes_the_cookie(self, client, db, make_resident):
        browser = self.sign_in(client, db, make_resident(), CHROME_WINDOWS)
        current = next(device for device in browser.get("/auth/sessions").json() if device["is_current"])

        response = browser.delete(f"/auth/sessions/{current['id']}")

        assert response.status_code == 200
        assert "max-age=0" in response.headers["set-cookie"].lower()
        assert browser.get("/auth/validate").status_code == 401

    def test_one_account_cannot_sign_out_another_accounts_device(self, client, db, make_resident, login_as):
        phone = self.sign_in(client, db, make_resident(), SAFARI_IPHONE)
        phone_id = phone.get("/auth/sessions").json()[0]["id"]
        other = login_as(make_resident(email="bob@example.com"))

        assert other.delete(f"/auth/sessions/{phone_id}").status_code == 404
        assert phone.get("/auth/validate").status_code == 200

    def test_logging_out_removes_the_session(self, client, db, make_resident):
        browser = self.sign_in(client, db, make_resident(), CHROME_WINDOWS)

        assert browser.post("/auth/logout").status_code == 200

        db.expire_all()
        assert db.query(AuthSession).count() == 0

    def test_activation_starts_a_session(self, client, db, make_resident):
        resident = make_resident(
            email="dave@example.com", status=ResidentStatus.INVITED,
            invite_token="invite-token", invite_expires_at=datetime.utcnow() + timedelta(days=1),
        )

        response = client.post("/residents/activate/invite-token", headers={"User-Agent": CHROME_WINDOWS})

        assert response.status_code == 200
        payload = jwt.decode(response.cookies["auth_token"], JWT_SECRET, algorithms=["HS256"])
        db.expire_all()
        session = db.query(AuthSession).one()
        assert session.resident_id == resident.id
        assert session.device_name == "Chrome on Windows"
        assert payload["jti"] == session.token_id

    def test_a_cookie_from_before_sessions_keeps_the_device_signed_in(self, client, db, me):
        exp = datetime.utcnow().replace(microsecond=0) + timedelta(days=12)
        token = jwt.encode({"resident_id": me.id, "exp": exp}, JWT_SECRET, algorithm="HS256")
        client.cookies.set("auth_token", token)

        response = client.get("/auth/validate", headers={"User-Agent": CHROME_WINDOWS})

        assert response.status_code == 200
        # The jar can hold the old cookie and the replacement under different paths. The browser keeps one.
        upgraded = SimpleCookie(response.headers["set-cookie"])["auth_token"].value
        assert upgraded != token
        client.cookies.clear()
        client.cookies.set("auth_token", upgraded)
        payload = jwt.decode(upgraded, JWT_SECRET, algorithms=["HS256"])
        db.expire_all()
        session = db.query(AuthSession).one()
        assert session.token_id == payload["jti"]
        assert session.device_name == "Chrome on Windows"
        assert session.expires_at == datetime.utcfromtimestamp(jwt.decode(token, JWT_SECRET, algorithms=["HS256"])["exp"])
        assert client.get("/auth/validate").status_code == 200
        db.expire_all()
        assert db.query(AuthSession).count() == 1

    def test_an_expired_cookie_from_before_sessions_is_refused(self, client, db, me):
        token = jwt.encode(
            {"resident_id": me.id, "exp": datetime.utcnow() - timedelta(seconds=5)},
            JWT_SECRET, algorithm="HS256",
        )
        client.cookies.set("auth_token", token)

        assert client.get("/auth/validate").status_code == 401
        db.expire_all()
        assert db.query(AuthSession).count() == 0
