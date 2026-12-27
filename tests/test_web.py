from fastapi.testclient import TestClient

from app.api.main import app


def test_page_and_its_files_are_served_with_a_content_policy():
    client = TestClient(app)
    page = client.get("/")
    assert page.status_code == 200
    assert "default-src 'self'" in page.headers["content-security-policy"]
    for path in ("/static/app.js", "/static/style.css"):
        assert path in page.text
        assert client.get(path).status_code == 200


def test_page_never_renders_server_text_as_html():
    script = TestClient(app).get("/static/app.js").text
    assert "innerHTML" not in script and "insertAdjacentHTML" not in script
