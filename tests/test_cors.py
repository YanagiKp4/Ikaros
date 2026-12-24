def test_cors_preflight_allows_approved_origin_and_request(client):
    response = client.options(
        "/health",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "Authorization",
        },
    )

    assert response.headers["access-control-allow-origin"] == (
        "http://localhost:5173"
    )
    assert "GET" in response.headers["access-control-allow-methods"]
    assert "authorization" in response.headers[
        "access-control-allow-headers"
    ].lower()


def test_cors_preflight_does_not_allow_unapproved_origin(client):
    response = client.options(
        "/health",
        headers={
            "Origin": "http://evil.example",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "Authorization",
        },
    )

    assert response.headers.get("access-control-allow-origin") != (
        "http://evil.example"
    )


def test_cors_allows_health_request_from_approved_origin(client):
    response = client.get(
        "/health",
        headers={"Origin": "http://localhost:5173"},
    )

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "service": "IKAROS",
        "version": "1.0.0",
    }
    assert response.headers["access-control-allow-origin"] == (
        "http://localhost:5173"
    )


def test_cors_does_not_bypass_authentication_for_protected_endpoint(client):
    response = client.get(
        "/tasks",
        headers={"Origin": "http://localhost:5173"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Authentication required"
    assert response.headers["access-control-allow-origin"] == (
        "http://localhost:5173"
    )


def test_cors_does_not_allow_unapproved_origin_on_real_request(client):
    response = client.get(
        "/health",
        headers={"Origin": "http://evil.example"},
    )

    assert response.status_code == 200
    assert response.headers.get("access-control-allow-origin") != (
        "http://evil.example"
    )
