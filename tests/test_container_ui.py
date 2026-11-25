"""Packaged UI must be reachable without replacing the root API contract."""
from fastapi.testclient import TestClient
from backend.app.main import app, frontend_dist

def test_packaged_ui_assets_and_api_remain_available():
    assert (frontend_dist/'index.html').is_file(), 'Build frontend before packaging acceptance'
    with TestClient(app) as client:
        response=client.get('/ui')
        assert response.status_code==200
        assert 'text/html' in response.headers['content-type']
        assert '<div id="root">' in response.text
        assert client.get('/').json()['status']=='online'
        for file in (frontend_dist/'assets').glob('*.js'):
            assert client.get('/assets/'+file.name).status_code==200
        assert client.get('/api/v1/no-such-route').status_code==404
