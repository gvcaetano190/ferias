import pytest
import requests
from apps.kanbanize.client import KanbanizeAPI

@pytest.fixture
def api(mocker):
    # Mocka a Session para evitar requisições reais
    mocker.patch("apps.kanbanize.client.requests.Session")
    return KanbanizeAPI("https://test.kanbanize.com", "fake_key")

def test_get_sucesso(api, mocker):
    mock_resp = mocker.Mock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"data": [{"board_id": 1}], "pagination": None}
    
    api.session.request = mocker.Mock(return_value=mock_resp)
    
    res = api.listar_boards()
    assert res["sucesso"] is True
    assert res["status_code"] == 200
    assert len(res["dados"]) == 1
    
    api.session.request.assert_called_once_with(
        "GET", 
        "https://test.kanbanize.com/api/v2/boards", 
        params=None, 
        json=None, 
        data=None, 
        timeout=10
    )

def test_post_json_sucesso(api, mocker):
    mock_resp = mocker.Mock()
    mock_resp.status_code = 201
    mock_resp.json.return_value = {"data": {"card_id": 123}}
    
    api.session.request = mocker.Mock(return_value=mock_resp)
    
    res = api.criar_card(board_id=1, title="Test")
    assert res["sucesso"] is True
    assert res["status_code"] == 201
    assert res["dados"]["card_id"] == 123
    
    api.session.request.assert_called_once_with(
        "POST", 
        "https://test.kanbanize.com/api/v2/cards", 
        params=None, 
        json={"board_id": 1, "title": "Test"}, 
        data=None, 
        timeout=10
    )

def test_patch_json_sucesso(api, mocker):
    mock_resp = mocker.Mock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"data": {"card_id": 123, "title": "Updated"}}
    
    api.session.request = mocker.Mock(return_value=mock_resp)
    
    res = api.atualizar_card(123, title="Updated")
    assert res["sucesso"] is True
    assert res["status_code"] == 200
    
    api.session.request.assert_called_once_with(
        "PATCH", 
        "https://test.kanbanize.com/api/v2/cards/123", 
        params=None, 
        json={"title": "Updated"}, 
        data=None, 
        timeout=10
    )

def test_delete_204(api, mocker):
    mock_resp = mocker.Mock()
    mock_resp.status_code = 204
    # 204 não tem json()
    
    api.session.request = mocker.Mock(return_value=mock_resp)
    
    res = api.deletar_card(123)
    assert res["sucesso"] is True
    assert res["status_code"] == 204
    
def test_erro_401_no_leak(api, mocker):
    mock_resp = mocker.Mock()
    mock_resp.status_code = 401
    mock_resp.text = "Unauthorized"
    
    api.session.request = mocker.Mock(return_value=mock_resp)
    
    res = api.listar_boards()
    assert res["sucesso"] is False
    assert res["status_code"] == 401
    assert "fake_key" not in res["mensagem"]
    assert "Unauthorized" in res["mensagem"]

def test_erro_404(api, mocker):
    mock_resp = mocker.Mock()
    mock_resp.status_code = 404
    mock_resp.text = "Not found"
    
    api.session.request = mocker.Mock(return_value=mock_resp)
    
    res = api.buscar_detalhe_unico(99999)
    assert res["sucesso"] is False
    assert res["status_code"] == 404

def test_timeout_conexao(api, mocker):
    api.session.request = mocker.Mock(side_effect=requests.exceptions.Timeout("Read timeout"))
    
    res = api.listar_boards()
    assert res["sucesso"] is False
    assert res["status_code"] == 0
    assert "Erro Conexão" in res["mensagem"]
    assert "Read timeout" in res["mensagem"]

def test_mover_card_sem_destino(api):
    # Não faz mock da request porque deve falhar antes
    res = api.mover_card(card_id=123)
    assert res["sucesso"] is False
    assert res["status_code"] == 400
    assert "Nenhum destino" in res["mensagem"]

def test_mover_card_com_destino(api, mocker):
    mock_resp = mocker.Mock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {"data": {"card_id": 123}}
    
    api.session.request = mocker.Mock(return_value=mock_resp)
    
    res = api.mover_card(card_id=123, column_id=5, workflow_id=2)
    assert res["sucesso"] is True
    assert res["status_code"] == 200
    
    api.session.request.assert_called_once_with(
        "PATCH", 
        "https://test.kanbanize.com/api/v2/cards/123", 
        params=None, 
        json={"column_id": 5, "workflow_id": 2}, 
        data=None, 
        timeout=10
    )
