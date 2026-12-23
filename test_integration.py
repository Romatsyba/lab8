"""Integration-тести HTTP endpoint-ів REST API кав'ярні."""


def test_products_endpoint_returns_seeded_products(client):
    response = client.get("/api/v1/products")
    data = response.get_json()
    assert response.status_code == 200
    assert isinstance(data, list)
    assert len(data) == 7
    assert data[0]["name"]


def test_product_creation_requires_api_key(client):
    response = client.post("/api/v1/products", json={
        "name": "Раф", "description": "Кава", "price": 90, "stock": 5,
        "category_id": 1
    })
    assert response.status_code == 401
    assert response.get_json()["error"]["status"] == 401


def test_product_can_be_created_and_read(client, api_headers):
    payload = {
        "name": "Раф", "description": "Кава з вершками", "price": 90,
        "stock": 5, "category_id": 1
    }
    created = client.post("/api/v1/products", json=payload, headers=api_headers)
    assert created.status_code == 201
    product_id = created.get_json()["id"]

    received = client.get(f"/api/v1/products/{product_id}")
    assert received.status_code == 200
    assert received.get_json()["name"] == "Раф"


def test_unknown_product_returns_404(client):
    response = client.get("/api/v1/products/99999")
    assert response.status_code == 404
    assert response.get_json()["error"]["status"] == 404
