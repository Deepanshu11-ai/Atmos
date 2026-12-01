"""Backend product flows using a temporary in-memory database."""

import hashlib
import hmac
import json
import unittest
from datetime import datetime, timezone
from email import policy
from email.parser import BytesParser
from unittest.mock import patch
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.carbon_forecast import MonthlyEstimate, ServiceForecast, shift_month
from app.database import Bill, CreditAccount, EmissionAnalysis, User, UserSession, get_db
from app.main import app
from app.migrations import initialize_database


class ProductWorkflowTest(unittest.TestCase):
    def setUp(self):
        self.razorpay_secret = "test_secret"
        self.razorpay_orders = {}
        self.environment = patch.dict("os.environ", {
            "RAZORPAY_KEY_ID": "rzp_test_key",
            "RAZORPAY_KEY_SECRET": self.razorpay_secret,
            "MARKETPLACE_TEST_DIRECT": "false",
        })
        self.environment.start()
        self.create_order_mock = patch("app.credits.create_razorpay_order", side_effect=self.create_order).start()
        self.fetch_payment_mock = patch("app.credits.fetch_razorpay_payment", side_effect=self.fetch_payment).start()
        self.engine = create_engine(
            "sqlite+pysqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool
        )
        initialize_database(self.engine)

        def test_db():
            with Session(self.engine) as db:
                yield db

        app.dependency_overrides[get_db] = test_db
        # TestClient without a context manager does not start the production
        # lifespan, which would connect to the configured PostgreSQL database.
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()
        app.dependency_overrides.clear()
        self.engine.dispose()
        patch.stopall()

    def create_order(self, payload):
        order_id = f"order_test_{len(self.razorpay_orders) + 1}"
        self.razorpay_orders[order_id] = payload
        return {"id": order_id}

    def fetch_payment(self, payment_id):
        order_id = payment_id.removeprefix("pay_")
        order = self.razorpay_orders[order_id]
        return {
            "id": payment_id, "order_id": order_id, "amount": order["amount"],
            "currency": order["currency"], "status": "captured",
        }

    def purchase(self, headers, plan, department_id):
        order = self.client.post("/admin/credits/purchases", headers=headers, json={
            "plan": plan, "department_id": department_id,
        })
        self.assertEqual(order.status_code, 201, order.text)
        order_id = order.json()["order_id"]
        payment_id = f"pay_{order_id}"
        signature = hmac.new(
            self.razorpay_secret.encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256
        ).hexdigest()
        verification = {
            "razorpay_order_id": order_id,
            "razorpay_payment_id": payment_id,
            "razorpay_signature": signature,
        }
        invalid = self.client.post(
            "/admin/credits/purchases/verify", headers=headers,
            json={**verification, "razorpay_signature": "invalid"},
        )
        self.assertEqual(invalid.status_code, 400, invalid.text)
        response = self.client.post("/admin/credits/purchases/verify", headers=headers, json=verification)
        retry = self.client.post("/admin/credits/purchases/verify", headers=headers, json=verification)
        self.assertEqual(retry.status_code, 201, retry.text)
        self.assertEqual(retry.json()["id"], response.json()["id"])
        return response

    def owner(self, email):
        response = self.client.post("/auth/register", json={
            "name": "Owner", "email": email, "password": "a-strong-password",
        })
        self.assertEqual(response.status_code, 201, response.text)
        self.assertIsNone(response.json()["department_id"])
        login = self.client.post("/auth/login", json={"email": email, "password": "a-strong-password"})
        self.assertEqual(login.status_code, 200, login.text)
        return {"Authorization": f"Bearer {login.json()['access_token']}"}

    def department(self, headers, name):
        response = self.client.post("/admin/departments", headers=headers, json={"name": name})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()["id"]

    def test_forecast_uses_only_authorized_department_closed_bills(self):
        owner = self.owner("forecast-owner@example.com")
        outsider = self.owner("forecast-outsider@example.com")
        department = self.department(owner, "Forecast department")
        other = self.department(outsider, "Other forecast department")
        current = datetime.now(timezone.utc).strftime("%Y-%m")
        periods = [shift_month(current, offset) for offset in range(-12, 0)]
        path = f"/api/emissions/forecast?department_id={department}&horizon=3"

        def add_bill(db, user, scope, period, total):
            bill = Bill(department_id=scope, uploaded_by=user, filename="bill.pdf", size_bytes=5, content=b"bill.")
            db.add(bill)
            db.flush()
            db.add(EmissionAnalysis(bill_id=bill.id, department_id=scope, billing_period=period,
                                    category="Electricity", co2e_kg=total, confidence=0.9,
                                    summary="Test bill", suggestions=[], model_name="test"))

        with Session(self.engine) as db:
            user = db.scalar(select(User.user_id).where(User.email == "forecast-owner@example.com"))
            other_user = db.scalar(select(User.user_id).where(User.email == "forecast-outsider@example.com"))
            for period in periods[1:]:
                add_bill(db, user, department, period, 100)
            add_bill(db, user, department, periods[-1], 25)
            add_bill(db, user, department, current, 500)
            add_bill(db, other_user, other, periods[0], 999)
            db.commit()
        result = ServiceForecast(model="demo", model_version="4", trained_on="synthetic_demo", history_through=periods[-1],
                                 forecast=[MonthlyEstimate(period=shift_month(current, i), co2e_kg=105) for i in range(3)])
        with patch.dict("os.environ", {"CARBON_FORECAST_URL": "http://forecast.example", "CARBON_FORECAST_API_KEY": "test-key"}), \
             patch("app.carbon_forecast.request_estimate", return_value=result) as service:
            self.assertEqual(self.client.get(path).status_code, 401)
            self.assertIn(self.client.get(path, headers=outsider).status_code, {403, 404})
            short = self.client.get(path, headers=owner).json()
            self.assertEqual(short["status"], "insufficient_history")
            self.assertEqual(len(short["history"]), 11)
            service.assert_not_called()
            with Session(self.engine) as db:
                add_bill(db, user, department, periods[0], 100)
                db.commit()
            response = self.client.get(path, headers=owner)
            self.assertEqual(response.status_code, 200, response.text)
            page = response.json()
            self.assertEqual(page["status"], "ready")
            self.assertEqual(page["forecast"][0]["period"], current)
            self.assertFalse(page["stale"])
            self.assertEqual(page["history"][-1], {"period": periods[-1], "co2e_kg": 125.0})
            self.assertEqual(page["history"][0], {"period": periods[0], "co2e_kg": 100.0})
            self.assertEqual(service.call_args.args[-1], 3)
            service.side_effect = TimeoutError
            self.assertEqual(self.client.get(path, headers=owner).json()["status"], "unavailable")

    def test_marketplace_direct_test_checkout_credits_exact_quantity_and_amount(self):
        credentials = {"email": "test-seller@example.com", "password": "a-strong-password"}
        self.assertEqual(self.client.post("/auth/register", json={**credentials, "name": "Seller", "role": "landowner_seller"}).status_code, 201)
        seller = {"Authorization": f"Bearer {self.client.post('/auth/login', json=credentials).json()['access_token']}"}
        buyer = self.owner("test-buyer@example.com")
        other = self.owner("test-other@example.com")
        base = "/api/marketplace"
        listing = self.client.post(f"{base}/listings", headers=seller, json={
            "project": "Test forest", "region": "India", "registry_reference": "TEST-1",
            "quantity": 40, "price_paise": 4_991, "authorized_to_sell": True,
        }).json()
        requests = f"{base}/listings/{listing['id']}/requests"
        item = self.client.post(requests, headers=buyer, json={"quantity": 3}).json()
        path = f"{base}/orders/{item['id']}"
        approve = f"{requests}/{item['id']}/approve"
        amount = 3 * 4_991
        order_id, payment_id = "order_direct", "pay_direct"
        payment = {"id": payment_id, "order_id": order_id, "amount": amount, "currency": "INR", "status": "authorized"}
        signed = {"razorpay_order_id": order_id, "razorpay_payment_id": payment_id,
                  "razorpay_signature": hmac.new(self.razorpay_secret.encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()}

        def balance(headers):
            return self.client.get(f"{base}/balance", headers=headers).json()

        def wallet():
            return self.client.get(f"{base}/seller-wallet", headers=seller).json()

        with patch.dict("os.environ", {"MARKETPLACE_PAYMENTS_MODE": "test", "MARKETPLACE_TEST_DIRECT": "true",
                                      "MARKETPLACE_ROUTE_ACCOUNTS": "", "MARKETPLACE_RAZORPAY_WEBHOOK_SECRET": ""}), \
             patch("app.marketplace_payments.create_razorpay_order", return_value={"id": order_id, "amount": amount, "currency": "INR"}) as create, \
             patch("app.marketplace_payments.fetch_razorpay_payment", side_effect=lambda _: payment.copy()):
            self.assertEqual(self.client.post(f"{path}/checkout", headers=buyer).status_code, 404)
            self.assertEqual(self.client.post(approve, headers=buyer).status_code, 403)
            self.assertEqual(self.client.post(approve, headers=seller).status_code, 204)
            self.assertEqual(self.client.post(approve, headers=seller).status_code, 204)
            create.assert_called_once()
            self.assertEqual(create.call_args.args[0]["amount"], amount)
            self.assertNotIn("transfers", create.call_args.args[0])
            self.assertEqual(self.client.post(f"{path}/checkout", headers=other).status_code, 404)
            checkout = self.client.post(f"{path}/checkout", headers=buyer)
            self.assertEqual(checkout.status_code, 200, checkout.text)
            self.assertEqual(checkout.json()["amount"], amount)
            self.assertEqual(checkout.json()["credits"], 3)
            self.assertEqual(balance(buyer)["purchased_credits"], 0)
            self.assertEqual(wallet()["test_paise"], 0)
            self.assertEqual(self.client.post(f"{path}/verify", headers=buyer, json=signed).status_code, 409)
            payment.update(status="captured", amount=amount + 1)
            self.assertEqual(self.client.post(f"{path}/verify", headers=buyer, json=signed).status_code, 409)
            self.assertEqual(wallet()["test_paise"], 0)
            payment["amount"] = amount
            with patch.dict("os.environ", {"MARKETPLACE_PAYMENTS_MODE": "live", "RAZORPAY_KEY_ID": "rzp_live_key"}):
                self.assertEqual(self.client.post(f"{path}/checkout", headers=buyer).status_code, 409)
                self.assertEqual(self.client.post(f"{path}/verify", headers=buyer, json=signed).status_code, 409)
            self.assertEqual(self.client.post(f"{path}/verify", headers=buyer, json=signed).status_code, 204)
            self.assertEqual(self.client.post(f"{path}/verify", headers=buyer, json=signed).status_code, 204)
            self.assertEqual(balance(buyer), {"purchased_credits": 3, "awaiting_delivery": 0, "test_credits": 3})
            self.assertEqual(balance(other)["purchased_credits"], 0)
            self.assertEqual(wallet(), {"held_paise": 0, "pending_settlement_paise": 0, "settled_paise": 0, "test_paise": amount})
            market = self.client.get(f"{base}/", headers=buyer).json()
            self.assertEqual(market["requests"][0]["order_status"], "test_completed")
            self.assertEqual(market["listings"][0]["available"], 37)
            self.assertEqual(self.client.post(f"{path}/checkout", headers=buyer).status_code, 409)

    def test_landowners_sell_part_of_a_listing_without_touching_workspace_credits(self):
        def seller_account(email):
            credentials = {"email": email, "password": "a-strong-password"}
            registered = self.client.post("/api/auth/register", json={
                **credentials, "name": "Landowner", "role": "landowner_seller",
            })
            self.assertEqual(registered.status_code, 201, registered.text)
            self.assertEqual(registered.json()["role"], "landowner_seller")
            self.assertIsNone(registered.json()["department_id"])
            login = self.client.post("/auth/login", json=credentials)
            self.assertEqual(login.status_code, 200, login.text)
            return {"Authorization": f"Bearer {login.json()['access_token']}"}

        with patch("app.main.send_welcome_email"):
            buyer = self.owner("buyer@example.com")
            other_buyer = self.owner("second-buyer@example.com")
        seller = seller_account("seller@example.com")
        other_seller = seller_account("second-seller@example.com")
        department = self.department(buyer, "Buyer workspace")
        self.assertEqual(self.client.get("/api/marketplace/").status_code, 401)
        balance_path = "/api/marketplace/balance"
        self.assertEqual(self.client.get(balance_path).status_code, 401)
        self.assertEqual(self.client.get(balance_path, headers=seller).status_code, 403)
        self.assertEqual(self.client.get("/admin/departments", headers=seller).status_code, 403)
        self.assertEqual(self.client.get("/credits/balance", headers=seller).status_code, 403)
        self.assertEqual(self.client.get(f"/reports/download?department_id={department}", headers=seller).status_code, 403)

        listing_payload = {
            "project": "Forest restoration", "region": "Kerala, India", "registry_reference": "Example Registry / Test-100",
            "quantity": 40, "price_paise": 150_00, "authorized_to_sell": True,
        }
        listings = "/api/marketplace/listings"
        self.assertEqual(self.client.post(listings, headers=buyer, json=listing_payload).status_code, 403)
        self.assertEqual(self.client.post(listings, headers=seller, json={**listing_payload, "quantity": 0}).status_code, 422)
        self.assertEqual(self.client.post(listings, headers=seller, json={**listing_payload, "authorized_to_sell": False}).status_code, 422)
        published = self.client.post(listings, headers=seller, json=listing_payload)
        self.assertEqual(published.status_code, 201, published.text)
        listing = published.json()
        requests = f"{listings}/{listing['id']}/requests"
        withdraw = f"{listings}/{listing['id']}/withdraw"

        def market(headers):
            response = self.client.get("/api/marketplace/", headers=headers)
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()

        def marketplace_balance(headers):
            response = self.client.get(balance_path, headers=headers)
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()

        def wallet(headers=seller):
            response = self.client.get("/api/marketplace/seller-wallet", headers=headers)
            self.assertEqual(response.status_code, 200, response.text)
            return response.json()

        self.assertEqual(market(buyer), {"listings": [listing], "requests": [], "direct_test_checkout": False})
        self.assertNotIn("contact_email", listing)
        self.assertEqual(market(other_seller), {"listings": [], "requests": [], "direct_test_checkout": False})
        self.assertEqual(self.client.post(requests, headers=seller, json={"quantity": 1}).status_code, 403)
        self.assertEqual(self.client.post(requests, headers=buyer, json={"quantity": 41}).status_code, 409)
        first = self.client.post(requests, headers=buyer, json={"quantity": 15})
        self.assertEqual(first.status_code, 201, first.text)
        empty_balance = {"purchased_credits": 0, "awaiting_delivery": 0, "test_credits": 0}
        self.assertEqual(marketplace_balance(buyer), empty_balance)
        self.assertEqual(marketplace_balance(other_buyer), empty_balance)  # No department required.
        self.assertEqual(self.client.post(requests, headers=buyer, json={"quantity": 1}).status_code, 409)
        self.assertEqual(market(other_buyer)["requests"], [])
        second = self.client.post(requests, headers=other_buyer, json={"quantity": 30})
        self.assertEqual(second.status_code, 201, second.text)
        self.assertEqual(market(buyer)["requests"][0]["contact_email"], "seller@example.com")
        self.assertCountEqual([item["contact_email"] for item in market(seller)["requests"]],
                              ["buyer@example.com", "second-buyer@example.com"])

        request_id = first.json()["id"]
        approve = f"{requests}/{request_id}/approve"
        order = f"/api/marketplace/orders/{request_id}"
        self.assertEqual(self.client.post(f"{requests}/{request_id}/sold", headers=seller).status_code, 409)
        self.assertEqual(self.client.post(withdraw, headers=other_seller).status_code, 404)
        seller_id = self.client.get("/users/me", headers=seller).json()["user_id"]
        total = 225_000
        payment = {"id": "pay_market", "order_id": "order_market", "amount": total, "currency": "INR", "status": "authorized"}
        transfer = {"id": "trf_market", "recipient": "acc_seller", "source": "order_market", "amount": total,
                    "currency": "INR", "status": "processed", "on_hold": True, "settlement_status": "on_hold"}
        gateway_order = {"id": "order_market", "amount": total, "currency": "INR", "transfers": [transfer.copy()]}

        def gateway_api(method, path, payload=None):
            if path == "orders/order_market/payments":
                self.assertEqual(method, "GET")
                return {"items": [payment.copy()]}
            self.assertEqual(path, "transfers/trf_market")
            if method == "PATCH":
                self.assertEqual(payload, {"on_hold": False})
                transfer.update(on_hold=False, settlement_status="pending")
            return transfer.copy()

        signed = {"razorpay_order_id": "order_market", "razorpay_payment_id": "pay_market",
                  "razorpay_signature": hmac.new(self.razorpay_secret.encode(), b"order_market|pay_market", hashlib.sha256).hexdigest()}

        def webhook(kind, payload, valid=True):
            raw = json.dumps({"event": kind, "payload": payload}).encode()
            signature = hmac.new(b"webhook_secret", raw, hashlib.sha256).hexdigest() if valid else "invalid"
            return self.client.post("/api/marketplace/webhooks/razorpay", content=raw, headers={"X-Razorpay-Signature": signature})

        with patch.dict("os.environ", {"MARKETPLACE_PAYMENTS_MODE": "test", "MARKETPLACE_RAZORPAY_WEBHOOK_SECRET": "webhook_secret",
                                      "MARKETPLACE_ROUTE_ACCOUNTS": json.dumps({str(seller_id): "acc_seller"})}), \
             patch("app.marketplace_payments.create_razorpay_order", return_value=gateway_order) as create, \
             patch("app.marketplace_payments.fetch_razorpay_payment", side_effect=lambda _: payment.copy()), \
             patch("app.marketplace_payments.razorpay_request", side_effect=gateway_api) as gateway:
            self.assertEqual(self.client.post(approve, headers=buyer).status_code, 403)
            self.assertEqual(self.client.post(approve, headers=other_seller).status_code, 404)
            for setting, expected, detail in (
                ("MARKETPLACE_PAYMENTS_MODE", 503, "payment mode"),
                ("MARKETPLACE_RAZORPAY_WEBHOOK_SECRET", 503, "webhook secret"),
                ("MARKETPLACE_ROUTE_ACCOUNTS", 409, "verified Razorpay Route account"),
            ):
                with patch.dict("os.environ", {setting: ""}):
                    blocked = self.client.post(approve, headers=seller)
                self.assertEqual(blocked.status_code, expected, blocked.text)
                self.assertIn(detail, blocked.json()["detail"])
            create.assert_not_called()
            self.assertEqual(market(buyer)["listings"][0]["available"], 40)
            self.assertEqual(self.client.post(approve, headers=seller).status_code, 204)
            self.assertEqual(self.client.post(approve, headers=seller).status_code, 204)
            create.assert_called_once()
            self.assertEqual(create.call_args.args[0]["transfers"], [
                {"account": "acc_seller", "amount": total, "currency": "INR", "on_hold": True},
            ])
            self.assertEqual(market(buyer)["listings"][0]["available"], 25)
            self.assertEqual(market(other_buyer)["requests"][0]["status"], "cancelled")
            self.assertEqual(self.client.post(f"{order}/checkout", headers=other_buyer).status_code, 404)
            self.assertEqual(self.client.post(f"{order}/checkout", headers=buyer).json()["amount"], total)
            self.assertEqual(marketplace_balance(buyer), empty_balance)
            self.assertEqual(wallet()["held_paise"], 0)
            self.assertEqual(self.client.post(f"{order}/verify", headers=buyer, json={**signed, "razorpay_signature": "invalid"}).status_code, 400)
            self.assertEqual(self.client.post(f"{order}/verify", headers=buyer, json=signed).status_code, 409)
            self.assertEqual(self.client.post(f"{order}/sync-payment", headers=buyer).status_code, 409)
            payment.update(status="captured", amount=1)
            self.assertEqual(self.client.post(f"{order}/verify", headers=buyer, json=signed).status_code, 409)
            self.assertEqual(wallet()["held_paise"], 0)
            payment["amount"] = total
            event = {"payment": {"entity": payment}}
            self.assertEqual(webhook("payment.captured", event, valid=False).status_code, 400)
            self.assertEqual(webhook("payment.captured", event).status_code, 204)
            self.assertEqual(self.client.post(f"{order}/verify", headers=buyer, json=signed).status_code, 204)
            self.assertEqual(self.client.post(f"{order}/sync-payment", headers=buyer).status_code, 204)
            self.assertEqual(webhook("payment.captured", event).status_code, 204)
            self.assertEqual(marketplace_balance(buyer), {**empty_balance, "purchased_credits": 15, "awaiting_delivery": 15})
            self.assertEqual(wallet()["held_paise"], total)
            self.assertEqual(wallet(other_seller)["held_paise"], 0)
            self.assertEqual(marketplace_balance(other_buyer), empty_balance)
            self.assertEqual(self.client.post(f"{order}/confirm", headers=buyer).status_code, 409)
            self.assertEqual(self.client.post(f"{order}/delivery", headers=seller, json={"reference": "REG-TRANSFER-55"}).status_code, 204)
            self.assertEqual(market(buyer)["requests"][0]["transfer_reference"], "REG-TRANSFER-55")
            self.assertEqual(self.client.post(f"{order}/confirm", headers=other_buyer).status_code, 404)
            self.assertEqual(self.client.post(f"{order}/confirm", headers=buyer).status_code, 204)
            self.assertEqual(self.client.post(f"{order}/confirm", headers=buyer).status_code, 204)
            self.assertEqual(sum(call.args[0] == "PATCH" for call in gateway.call_args_list), 1)
            self.assertEqual(marketplace_balance(buyer), {**empty_balance, "purchased_credits": 15})
            self.assertEqual(wallet(), {"held_paise": 0, "pending_settlement_paise": total, "settled_paise": 0, "test_paise": 0})
            transfer["settlement_status"] = "settled"
            self.assertEqual(self.client.post(f"{order}/sync-settlement", headers=seller).status_code, 204)
            self.assertEqual(wallet()["settled_paise"], total)
            payment.update(status="refunded", amount_refunded=total)
            self.assertEqual(webhook("refund.processed", {"refund": {"entity": {"payment_id": "pay_market"}}}).status_code, 204)
            self.assertEqual(market(buyer)["requests"][0]["order_status"], "refunded")
            self.assertEqual(marketplace_balance(buyer), empty_balance)
            self.assertEqual(wallet()["settled_paise"], 0)
            self.assertEqual(market(buyer)["listings"][0]["available"], 25)
            self.assertEqual(self.client.post(withdraw, headers=seller).status_code, 204)
            self.assertEqual(market(buyer)["listings"], [])
        self.assertEqual(self.client.get("/credits/balance", headers=buyer).json()["balance"], 0)

    def test_report_email_includes_html_text_and_pdf(self):
        headers = self.owner("report@example.com")
        department_id = self.department(headers, "Research & <Operations>")
        with patch.dict("os.environ", {
            "SMTP_HOST": "smtp.example.com", "SMTP_FROM": "Atmos <reports@example.com>",
            "SMTP_PORT": "587", "SMTP_USE_SSL": "false", "SMTP_USE_TLS": "false",
        }), patch("app.mail.smtplib.SMTP") as smtp:
            response = self.client.post(f"/reports/email?department_id={department_id}", headers=headers)
            self.assertEqual(response.status_code, 200, response.text)
            send_message = smtp.return_value.__enter__.return_value.send_message
            send_message.assert_called_once()
            message = BytesParser(policy=policy.default).parsebytes(send_message.call_args.args[0].as_bytes())

        self.assertEqual(message["To"], "report@example.com")
        html_body = message.get_body(preferencelist=("html",)).get_content()
        self.assertIn("Research &amp; &lt;Operations&gt;", html_body)
        self.assertNotIn("<Operations>", html_body)
        self.assertIn("0.00", html_body)
        self.assertIn("kg CO₂e", html_body)
        text_body = message.get_body(preferencelist=("plain",)).get_content()
        self.assertIn("Research & <Operations>", text_body)
        self.assertIn("Estimated emissions: 0.00 kg CO2e", text_body)
        attachment, = message.iter_attachments()
        self.assertEqual(attachment.get_content_type(), "application/pdf")
        self.assertEqual(attachment.get_filename(), response.json()["filename"])
        self.assertTrue(attachment.get_payload(decode=True).startswith(b"%PDF-"))

    def test_signup_department_names_roles_and_credit_sharing(self):
        alice = self.owner("alice@example.com")
        bob = self.owner("bob@example.com")
        self.assertEqual(self.client.get("/admin/departments", headers=alice).json(), [])
        self.assertEqual(self.client.get("/credits/balance", headers=alice).status_code, 400)

        alice_sales = self.department(alice, "Sales")
        bob_sales = self.department(bob, "Sales")
        self.assertNotEqual(alice_sales, bob_sales)
        duplicate = self.client.post("/admin/departments", headers=alice, json={"name": "sales"})
        self.assertEqual(duplicate.status_code, 409)
        alice_design = self.department(alice, "Design")
        self.assertEqual(self.client.get("/users/me", headers=alice).json()["department_id"], alice_sales)

        # A workspace admin may create only the two designated staff roles.
        for invalid_role in ("admin", "employee"):
            denied = self.client.post("/admin/users", headers=alice, json={
                "name": "Denied", "email": f"{invalid_role}@example.com",
                "password": "a-strong-password", "role": invalid_role,
                "department_id": alice_design,
            })
            self.assertEqual(denied.status_code, 422, denied.text)
        missing_role = self.client.post("/admin/users", headers=alice, json={
            "name": "Denied", "email": "missing@example.com",
            "password": "a-strong-password", "department_id": alice_design,
        })
        self.assertEqual(missing_role.status_code, 422, missing_role.text)

        for role in ("data_officer", "compliance_manager"):
            created = self.client.post("/admin/users", headers=alice, json={
                "name": role, "email": f"{role}@example.com", "password": "a-strong-password",
                "role": role, "department_id": alice_design,
            })
            self.assertEqual(created.status_code, 201, created.text)
            self.assertEqual(created.json()["department_id"], alice_design)
            login = self.client.post("/auth/login", json={
                "email": f"{role}@example.com", "password": "a-strong-password",
            })
            headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
            self.assertEqual(self.client.get("/credits/balance", headers=headers).status_code, 200)
            self.assertEqual(self.client.post("/admin/credits/purchases", headers=headers, json={"plan": "starter"}).status_code, 403)
            self.assertEqual(self.client.post("/admin/credits/transfers", headers=headers, json={
                "from_department_id": alice_sales, "to_department_id": alice_design, "credits": 1,
            }).status_code, 403)

        plans = self.client.get("/credits/plans").json()
        self.assertEqual(plans["starter"]["currency"], "INR")
        purchase = self.purchase(alice, "starter", alice_sales)
        self.assertEqual(purchase.status_code, 201, purchase.text)
        self.assertEqual(purchase.json()["price_cents"], 100)
        self.assertEqual(purchase.json()["currency"], "INR")
        transfer = self.client.post("/admin/credits/transfers", headers=alice, json={
            "from_department_id": alice_sales, "to_department_id": alice_design, "credits": 40,
        })
        self.assertEqual(transfer.status_code, 201, transfer.text)
        self.assertEqual([tx["kind"] for tx in transfer.json()], ["transfer_out", "transfer_in"])
        self.assertEqual([tx["balance_after"] for tx in transfer.json()], [60, 40])

        for department_id, expected in ((alice_sales, 60), (alice_design, 40)):
            balance = self.client.get(f"/credits/balance?department_id={department_id}", headers=alice)
            self.assertEqual(balance.json()["balance"], expected)
        self.assertEqual(self.client.get(f"/credits/balance?department_id={bob_sales}", headers=alice).status_code, 403)
        self.assertEqual(self.client.post("/admin/credits/transfers", headers=alice, json={
            "from_department_id": alice_sales, "to_department_id": bob_sales, "credits": 1,
        }).status_code, 403)
        self.assertEqual(self.client.post("/admin/credits/transfers", headers=alice, json={
            "from_department_id": alice_sales, "to_department_id": alice_design, "credits": 1000,
        }).status_code, 409)
        self.assertEqual(self.client.get(f"/credits/balance?department_id={alice_sales}", headers=alice).json()["balance"], 60)

    def test_data_officer_bill_storage_and_admin_visibility(self):
        admin = self.owner("bill-owner@example.com")
        department_id = self.department(admin, "Operations")
        staff_headers = {}
        for role in ("data_officer", "compliance_manager"):
            email = f"bill-{role}@example.com"
            created = self.client.post("/admin/users", headers=admin, json={
                "name": role, "email": email, "password": "a-strong-password",
                "role": role, "department_id": department_id,
            })
            self.assertEqual(created.status_code, 201, created.text)
            login = self.client.post("/auth/login", json={"email": email, "password": "a-strong-password"})
            staff_headers[role] = {"Authorization": f"Bearer {login.json()['access_token']}"}

        uploaded = self.client.post(
            "/bills", headers=staff_headers["data_officer"],
            files={"file": ("electricity.pdf", b"%PDF-1.4\nvalid-test-pdf", "application/pdf")},
        )
        self.assertEqual(uploaded.status_code, 201, uploaded.text)
        bill_id = uploaded.json()["id"]
        self.assertEqual(uploaded.json()["department_id"], department_id)
        self.assertEqual(self.client.get("/bills", headers=staff_headers["data_officer"]).json()[0]["id"], bill_id)
        self.assertEqual(
            self.client.get(f"/bills?department_id={department_id}", headers=admin).json()[0]["id"], bill_id
        )
        downloaded = self.client.get(f"/bills/{bill_id}/file", headers=admin)
        self.assertEqual(downloaded.status_code, 200, downloaded.text)
        self.assertTrue(downloaded.content.startswith(b"%PDF-"))

        self.assertEqual(self.client.get("/bills", headers=staff_headers["compliance_manager"]).status_code, 403)
        admin_upload = self.client.post(
            "/bills", headers=admin,
            data={"department_id": str(department_id)},
            files={"file": ("admin.pdf", b"%PDF-1.4\nadmin", "application/pdf")},
        )
        self.assertEqual(admin_upload.status_code, 201, admin_upload.text)
        admin_bill_id = admin_upload.json()["id"]
        self.assertEqual(self.client.post(
            "/bills", headers=staff_headers["data_officer"],
            files={"file": ("fake.pdf", b"not-a-pdf", "application/pdf")},
        ).status_code, 415)

        with Session(self.engine) as db:
            db.add_all((EmissionAnalysis(
                bill_id=UUID(bill_id), department_id=department_id, billing_period="2026-09",
                category="Electricity", usage_value=500, usage_unit="kWh", co2e_kg=350,
                confidence=0.85, summary="500 kWh estimated at 0.7 kg CO2e per kWh.",
                suggestions=["Replace remaining lights with LEDs."], model_name="test-model",
            ), EmissionAnalysis(
                bill_id=UUID(admin_bill_id), department_id=department_id, billing_period="2026-09",
                category="Natural Gas", usage_value=25, usage_unit="therms", co2e_kg=1200,
                confidence=0.8, summary="Gas use estimated from the bill.",
                suggestions=["Reduce heating demand."], model_name="test-model",
            )))
            db.commit()
        dashboard = self.client.get("/emissions", headers=staff_headers["compliance_manager"])
        self.assertEqual(dashboard.status_code, 200, dashboard.text)
        self.assertEqual(dashboard.json()["total_co2e_kg"], 1550)
        self.assertEqual(dashboard.json()["pending_credit_applications"], 1)
        self.assertEqual(dashboard.json()["monthly"][0]["period"], "2026-09")
        purchase = self.purchase(admin, "starter", department_id)
        self.assertEqual(purchase.status_code, 201, purchase.text)
        reconciled = self.client.post("/emissions/analyze", headers=staff_headers["compliance_manager"])
        self.assertEqual(reconciled.status_code, 200, reconciled.text)
        self.assertEqual(reconciled.json()["credits_used"], 2)
        self.assertEqual(reconciled.json()["pending_credit_applications"], 0)
        self.assertEqual(self.client.get("/credits/balance", headers=staff_headers["compliance_manager"]).json()["balance"], 98)
        history = self.client.get(f"/admin/credits/transactions?department_id={department_id}", headers=admin)
        self.assertEqual([item["kind"] for item in history.json()].count("emission_offset"), 1)
        again = self.client.post("/emissions/analyze", headers=staff_headers["compliance_manager"])
        self.assertEqual(again.status_code, 200, again.text)
        self.assertEqual(self.client.get("/credits/balance", headers=staff_headers["compliance_manager"]).json()["balance"], 98)
        # Reconcile an older per-bill rounding overcharge and return the extra credit.
        with Session(self.engine) as db:
            analyses = db.scalars(select(EmissionAnalysis)).all()
            for analysis in analyses:
                analysis.credits_used = 1 if analysis.co2e_kg < 1000 else 2
            account = db.scalar(select(CreditAccount).where(CreditAccount.department_id == department_id))
            account.balance = 97
            db.commit()
        refund = self.client.post("/emissions/analyze", headers=staff_headers["compliance_manager"])
        self.assertEqual(refund.status_code, 200, refund.text)
        self.assertEqual(refund.json()["credits_used"], 2)
        self.assertEqual(self.client.get("/credits/balance", headers=staff_headers["compliance_manager"]).json()["balance"], 98)
        self.assertEqual(self.client.get("/emissions", headers=staff_headers["data_officer"]).status_code, 403)
        self.assertEqual(
            self.client.get(f"/emissions?department_id={department_id}", headers=admin).status_code, 200
        )

    def test_admin_removes_staff_without_deleting_uploaded_bills(self):
        admin = self.owner("remove-owner@example.com")
        department_id = self.department(admin, "Operations")
        other_admin = self.owner("other-owner@example.com")
        other_department = self.department(other_admin, "Other team")
        credentials = {"email": "staff-to-remove@example.com", "password": "a-strong-password"}
        created = self.client.post("/admin/users", headers=admin, json={
            **credentials, "name": "Staff member", "role": "data_officer", "department_id": department_id,
        })
        self.assertEqual(created.status_code, 201, created.text)
        user_id = created.json()["user_id"]
        login = self.client.post("/auth/login", json=credentials)
        staff = {"Authorization": f"Bearer {login.json()['access_token']}"}
        uploaded = self.client.post("/bills", headers=staff, files={
            "file": ("electricity.pdf", b"%PDF-1.4\nvalid-test-pdf", "application/pdf"),
        })
        self.assertEqual(uploaded.status_code, 201, uploaded.text)
        target = f"/admin/users/{user_id}?department_id={department_id}"
        self.assertEqual(self.client.delete(target, headers=staff).status_code, 403)
        self.assertEqual(self.client.delete(target, headers=other_admin).status_code, 403)
        self.assertEqual(self.client.delete(f"/admin/users/{user_id}?department_id={other_department}", headers=other_admin).status_code, 404)
        owner_id = self.client.get("/users/me", headers=admin).json()["user_id"]
        self.assertEqual(self.client.delete(f"/admin/users/{owner_id}", headers=admin).status_code, 403)

        self.assertEqual(self.client.delete(target, headers=admin).status_code, 204)
        team = self.client.get(f"/admin/users?department_id={department_id}", headers=admin).json()
        self.assertNotIn(user_id, [person["user_id"] for person in team])
        self.assertEqual(self.client.get("/users/me", headers=staff).status_code, 401)
        self.assertEqual(self.client.post("/auth/login", json=credentials).status_code, 401)
        with Session(self.engine) as db:
            self.assertIsNotNone(db.scalar(select(UserSession).where(UserSession.user_id == user_id)).revoked_at)
        bill = self.client.get("/bills", headers=admin).json()[0]
        self.assertEqual(bill["id"], uploaded.json()["id"])
        self.assertEqual(bill["uploaded_by"], user_id)

    def test_google_drive_config_requires_bill_upload_access(self):
        admin = self.owner("drive-owner@example.com")
        department_id = self.department(admin, "Drive team")
        configured = self.client.get("/bills/google-drive/config", headers=admin)
        self.assertEqual(configured.status_code, 200, configured.text)
        self.assertFalse(configured.json()["configured"])
        created = self.client.post("/admin/users", headers=admin, json={
            "name": "Compliance", "email": "drive-compliance@example.com",
            "password": "a-strong-password", "role": "compliance_manager", "department_id": department_id,
        })
        self.assertEqual(created.status_code, 201, created.text)
        login = self.client.post("/auth/login", json={
            "email": "drive-compliance@example.com", "password": "a-strong-password",
        })
        headers = {"Authorization": f"Bearer {login.json()['access_token']}"}
        self.assertEqual(self.client.get("/bills/google-drive/config", headers=headers).status_code, 403)

    def test_signup_and_verified_purchase_send_transactional_emails(self):
        with patch("app.main.send_welcome_email") as welcome, patch("app.credits.send_purchase_receipt", return_value=True) as receipt:
            headers = self.owner("email-owner@example.com")
            welcome.assert_called_once_with("Owner", "email-owner@example.com")
            department_id = self.department(headers, "Email team")
            self.purchase(headers, "starter", department_id)
            receipt.assert_called_once()
            self.assertEqual(receipt.call_args.args[0:2], ("Owner", "email-owner@example.com"))


if __name__ == "__main__":
    unittest.main()
