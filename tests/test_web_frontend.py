"""FastAPI contracts introduced for the browser-based service desk."""

from fastapi.testclient import TestClient

from api import app


def test_web_assets_identity_and_scoped_analytics(isolated_env):
    employee = {"Authorization": "Bearer dev-employee-token"}
    reviewer = {"Authorization": "Bearer dev-reviewer-token"}
    with TestClient(app) as client:
        page = client.get("/")
        assert page.status_code == 200
        assert "script-src 'self'" in page.headers["content-security-policy"]
        assert "<script type=\"module\"" in page.text
        for asset in ("api.js", "app.js", "dom.js", "styles.css"):
            response = client.get(f"/web/assets/{asset}")
            assert response.status_code == 200
            assert "dev-reviewer-token" not in response.text
        assert client.get("/me").status_code == 401
        assert client.get("/me", headers=employee).json() == {
            "user_id": "EMP001", "role": "employee"
        }
        assert client.get("/me", headers=reviewer).json()["role"] == "reviewer"
        employee_stats = client.get("/analytics", headers=employee).json()
        employee_list = client.get("/incidents?include_historical=true", headers=employee).json()
        assert employee_stats["total_incidents"] == employee_list["total"]
        assert all(item["employee_code"] == "EMP001" for item in employee_list["items"])
        assert client.get("/analytics", headers=reviewer).json()["total_incidents"] == 50
        assert client.get("/approvals", headers=employee).status_code == 403
