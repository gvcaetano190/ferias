"""
Integração Profissional com Kanbanize/Businessmap API v2.
Backend Seguro: Estrutura Sequencial + Busca de Cards Paralela + CRUD completo.
"""

import sys
from pathlib import Path
from typing import Dict, List, Any, Optional
import concurrent.futures

try:
    import requests
    from requests.adapters import HTTPAdapter
    from urllib3.util.retry import Retry
    HAS_REQUESTS = True
except ImportError:
    HAS_REQUESTS = False

class KanbanizeAPI:
    """Cliente API Businessmap/Kanbanize V2."""
    
    def __init__(self, base_url: str, api_key: str):
        self.base_url_original = base_url.strip().rstrip('/').split('/api')[0]
        self.api_key = api_key.strip()
        
        self.session = requests.Session()
        self.session.headers.update({
            "apikey": self.api_key,
            "Content-Type": "application/json",
            "Accept": "application/json"
        })

        # Retry conservador e pool maior para concorrência
        retries = Retry(total=2, backoff_factor=0.2, status_forcelist=[500, 502, 503, 504])
        adapter = HTTPAdapter(max_retries=retries, pool_connections=100, pool_maxsize=100)
        self.session.mount('https://', adapter)
        self.session.mount('http://', adapter)
    
    def _make_request(self, endpoint: str, method: str = "GET", params: Dict = None, json_data: Dict = None, data: Any = None, timeout: int = 10) -> Dict:
        if not HAS_REQUESTS:
            return {"sucesso": False, "mensagem": "Instale 'requests'.", "status_code": 0, "dados": None}
        
        endpoint_clean = endpoint.lstrip('/')
        if not endpoint_clean.startswith('api/v2'):
            endpoint_clean = f"api/v2/{endpoint_clean}"
            
        url = f"{self.base_url_original}/{endpoint_clean}"
        
        try:
            response = self.session.request(
                method.upper(), 
                url, 
                params=params, 
                json=json_data, 
                data=data, 
                timeout=timeout
            )
            
            # Status de sucesso: 200 (OK), 201 (Created), 202 (Accepted), 204 (No Content)
            if response.status_code in (200, 201, 202, 204):
                if response.status_code == 204:
                    return {"sucesso": True, "dados": None, "mensagem": "Sucesso", "status_code": 204}
                try:
                    resp_json = response.json()
                    final_data = resp_json.get('data', resp_json)
                    
                    pagination = None
                    if isinstance(final_data, dict):
                        pagination = final_data.get('pagination')
                        if 'data' in final_data:
                            final_data = final_data['data']
                    
                    if not pagination:
                        pagination = resp_json.get('pagination')

                    return {
                        "sucesso": True, 
                        "dados": final_data, 
                        "paginacao": pagination, 
                        "mensagem": "Sucesso",
                        "status_code": response.status_code
                    }
                except ValueError:
                    # Em alguns casos a API pode não retornar JSON num 200/201
                    return {
                        "sucesso": True, 
                        "dados": response.text, 
                        "mensagem": "Resposta não é JSON", 
                        "status_code": response.status_code
                    }
            
            return {
                "sucesso": False, 
                "mensagem": f"Erro na requisição: {response.text}", 
                "status_code": response.status_code,
                "dados": None
            }
        except Exception as e:
            return {"sucesso": False, "mensagem": f"Erro Conexão: {str(e)}", "status_code": 0, "dados": None}

    # --- ESTRUTURA (Sequencial e Rápida) ---
    def listar_boards(self) -> Dict:
        return self._make_request("boards", timeout=10)

    def listar_workflows(self, board_id: int) -> Dict:
        return self._make_request(f"boards/{board_id}/workflows", timeout=4)

    def listar_colunas(self, board_id: int) -> Dict:
        return self._make_request(f"boards/{board_id}/columns", timeout=4)

    def listar_lanes(self, board_id: int) -> Dict:
        return self._make_request(f"boards/{board_id}/lanes", timeout=4)

    def descobrir_estrutura_board(self, board_id: int) -> Dict:
        """Busca workflows, columns e lanes e retorna de forma organizada."""
        estrutura = {"workflows": [], "colunas": [], "lanes": []}
        
        # Workflows
        w_res = self.listar_workflows(board_id)
        if w_res.get("sucesso"):
            estrutura["workflows"] = w_res["dados"]
            
        # Colunas
        c_res = self.listar_colunas(board_id)
        if c_res.get("sucesso"):
            estrutura["colunas"] = c_res["dados"]
            
        # Lanes
        l_res = self.listar_lanes(board_id)
        if l_res.get("sucesso"):
            estrutura["lanes"] = l_res["dados"]
            
        return {"sucesso": True, "dados": estrutura, "status_code": 200, "mensagem": "Estrutura recuperada"}

    # --- CRUD DE CARDS ---
    def criar_card(self, board_id: int, **campos) -> Dict:
        """Cria um novo card."""
        payload = {"board_id": board_id}
        payload.update(campos)
        return self._make_request("cards", method="POST", json_data=payload, timeout=10)

    def atualizar_card(self, card_id: int, **campos) -> Dict:
        """Atualiza campos de um card existente."""
        return self._make_request(f"cards/{card_id}", method="PATCH", json_data=campos, timeout=10)

    def deletar_card(self, card_id: int) -> Dict:
        """Deleta um card."""
        return self._make_request(f"cards/{card_id}", method="DELETE", timeout=10)

    def mover_card(self, card_id: int, board_id: int = None, workflow_id: int = None, column_id: int = None, lane_id: int = None, position: int = None) -> Dict:
        """Move o card para o local de destino especificado alterando suas propriedades."""
        payload = {}
        if board_id is not None: payload["board_id"] = board_id
        if workflow_id is not None: payload["workflow_id"] = workflow_id
        if column_id is not None: payload["column_id"] = column_id
        if lane_id is not None: payload["lane_id"] = lane_id
        if position is not None: payload["position"] = position

        if not payload:
            return {"sucesso": False, "mensagem": "Nenhum destino especificado para mover o card.", "status_code": 400, "dados": None}

        return self.atualizar_card(card_id, **payload)

    # --- BUSCA DE CARDS E FUNÇÕES AUXILIARES ---
    def buscar_detalhe_unico(self, card_id: int):
        return self._make_request(f"cards/{card_id}", timeout=20)

    def buscar_historico_card(self, card_id: int) -> Dict:
        """Busca histórico de movimentação do card (quando entrou em cada coluna)."""
        return self._make_request(f"cards/{card_id}/history", timeout=20)

    def buscar_cards_simples(self, board_ids=None, workflow_ids=None, column_ids=None, page=1, per_page=100, fields=None):
        """Busca cards resumidos do board."""
        params = {"page": page, "per_page": per_page}
        if board_ids: params["board_ids"] = ','.join(map(str, board_ids)) if isinstance(board_ids, list) else board_ids
        if workflow_ids: params["workflow_ids"] = ','.join(map(str, workflow_ids)) if isinstance(workflow_ids, list) else workflow_ids
        if column_ids: params["column_ids"] = ','.join(map(str, column_ids)) if isinstance(column_ids, list) else column_ids
        if fields: params["fields"] = fields

        return self._make_request("cards", params=params, timeout=15)

    def buscar_card_por_texto(self, termo: str, board_ids=None) -> Dict:
        """
        Busca cards contendo um termo no título usando in_current_position_since e title.
        Como a API pode não ter text search simples via GET, vamos buscar resumos e filtrar localmente.
        Se o termo for numérico, tenta buscar pelo ID diretamente também.
        """
        termo_str = str(termo).lower()
        
        # Se for um número, talvez seja um ID
        if termo_str.isdigit():
            res_id = self.buscar_detalhe_unico(int(termo_str))
            if res_id.get("sucesso"):
                return {"sucesso": True, "dados": [res_id["dados"]], "status_code": 200, "mensagem": "Encontrado por ID"}

        # Busca ampla nos boards especificados
        res_lista = self.buscar_cards_simples(board_ids=board_ids, fields="card_id,title,board_id,workflow_id,column_id")
        if not res_lista.get("sucesso"):
            return res_lista

        cards = res_lista.get("dados", [])
        encontrados = [c for c in cards if termo_str in str(c.get("title", "")).lower() or termo_str == str(c.get("card_id"))]

        return {"sucesso": True, "dados": encontrados, "status_code": 200, "mensagem": f"{len(encontrados)} card(s) encontrado(s)"}

    def buscar_cards_completos_paralelo(self, board_ids: List[int], workflow_ids=None, column_ids=None, page=1, per_page=200, max_workers: int = 20, sem_detalhes: bool = False):
        """Busca cards com ou sem detalhes completos."""
        if sem_detalhes:
            fields_param = "card_id,title,description,owner_user_id,color,board_id,workflow_id,column_id,position,created_at,last_modified,in_current_position_since"
        else:
            fields_param = None
            
        res_lista = self.buscar_cards_simples(board_ids, workflow_ids, column_ids, page, per_page, fields=fields_param)
        
        if not res_lista.get("sucesso"):
            return res_lista
            
        cards_resumo = res_lista.get("dados", [])
        if not cards_resumo or sem_detalhes:
            return res_lista
            
        cards_detalhados = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
            futures = {executor.submit(self.buscar_detalhe_unico, c['card_id']): c for c in cards_resumo}
            
            for future in concurrent.futures.as_completed(futures):
                try:
                    res = future.result()
                    if res.get("sucesso"):
                        cards_detalhados.append(res.get("dados"))
                    else:
                        cards_detalhados.append(futures[future])
                except Exception:
                    cards_detalhados.append(futures[future])
                    
        return {
            "sucesso": True,
            "dados": cards_detalhados,
            "paginacao": res_lista.get("paginacao"),
            "status_code": 200,
            "mensagem": "Busca paralela concluída"
        }

    # --- RESOLVEDORES DE NOMES ---
    def encontrar_workflow_por_nome(self, board_id: int, nome_workflow: str) -> Optional[int]:
        res = self.listar_workflows(board_id)
        if not res.get("sucesso"): return None
        for w in res.get("dados", []):
            if w.get("name", "").strip().lower() == nome_workflow.strip().lower():
                return w.get("workflow_id")
        return None

    def encontrar_coluna_por_nome(self, board_id: int, nome_coluna: str) -> Optional[int]:
        res = self.listar_colunas(board_id)
        if not res.get("sucesso"): return None
        for c in res.get("dados", []):
            if c.get("name", "").strip().lower() == nome_coluna.strip().lower():
                return c.get("column_id")
        return None

    def encontrar_lane_por_nome(self, board_id: int, nome_lane: str) -> Optional[int]:
        res = self.listar_lanes(board_id)
        if not res.get("sucesso"): return None
        for l in res.get("dados", []):
            if l.get("name", "").strip().lower() == nome_lane.strip().lower():
                return l.get("lane_id")
        return None

    def mover_card_por_nomes(self, card_id: int, board_id: int, nome_workflow: str = None, nome_coluna: str = None, nome_lane: str = None) -> Dict:
        """Resolve os nomes para IDs e move o card."""
        workflow_id = None
        column_id = None
        lane_id = None

        if nome_workflow:
            workflow_id = self.encontrar_workflow_por_nome(board_id, nome_workflow)
            if not workflow_id:
                return {"sucesso": False, "mensagem": f"Workflow '{nome_workflow}' não encontrado no board {board_id}", "status_code": 404, "dados": None}

        if nome_coluna:
            column_id = self.encontrar_coluna_por_nome(board_id, nome_coluna)
            if not column_id:
                return {"sucesso": False, "mensagem": f"Coluna '{nome_coluna}' não encontrada no board {board_id}", "status_code": 404, "dados": None}

        if nome_lane:
            lane_id = self.encontrar_lane_por_nome(board_id, nome_lane)
            if not lane_id:
                return {"sucesso": False, "mensagem": f"Lane '{nome_lane}' não encontrada no board {board_id}", "status_code": 404, "dados": None}

        return self.mover_card(card_id, board_id=board_id, workflow_id=workflow_id, column_id=column_id, lane_id=lane_id)
