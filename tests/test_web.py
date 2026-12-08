import importlib

from fastapi.testclient import TestClient

from app.seed import seed_demo


def client_for(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "web.db"))
    monkeypatch.setenv("EXPORT_DIR", str(tmp_path / "exports"))
    monkeypatch.setenv("APP_ENV", "development")
    from app import main
    main = importlib.reload(main)
    seed_demo(main.db, companies=20)
    return TestClient(main.app), main


def test_all_pages_and_call_to_meeting(tmp_path, monkeypatch):
    client, main = client_for(tmp_path, monkeypatch)
    for path in ("/health", "/", "/calls", "/companies", "/contacts", "/sequences", "/meetings", "/linkedin", "/readiness", "/imports"):
        response = client.get(path)
        assert response.status_code == 200, (path, response.text[:200])
    batch = main.db.fetch_one("SELECT id FROM daily_batches WHERE delivery_date='2027-01-04'") if False else None
    batch = main.db.fetch_one("SELECT id FROM daily_batches LIMIT 1")
    assert batch is None  # demo seed without campaign intentionally has no batch
    company = main.db.fetch_one("SELECT id FROM companies LIMIT 1")["id"]
    assert client.get(f"/companies/{company}").status_code == 200
    contact = main.db.fetch_one("SELECT id FROM contacts LIMIT 1")["id"]
    response = client.post("/meetings", data={"csrf": main.csrf_token(main.settings.app_secret_key), "contact_id": contact, "scheduled_for": "2027-01-15T15:00:00-05:00", "status": "booked", "source": "test", "notes": "web test"}, follow_redirects=False)
    assert response.status_code == 303
    assert main.db.fetch_one("SELECT source FROM meetings WHERE source='test'")["source"] == "test"


def test_web_requires_timezone_and_production_auth(tmp_path, monkeypatch):
    client, main = client_for(tmp_path, monkeypatch)
    contact = main.db.fetch_one("SELECT id FROM contacts LIMIT 1")["id"]
    response = client.post("/meetings", data={"csrf": main.csrf_token(main.settings.app_secret_key), "contact_id": contact, "scheduled_for": "2027-01-15T15:00:00", "status": "booked", "source": "test"})
    assert response.status_code == 400
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("APP_ADMIN_TOKEN", "a-secure-test-token-over-24-chars")
    assert client.get("/").status_code == 401
    assert client.get("/", auth=("admin", "a-secure-test-token-over-24-chars")).status_code == 200
