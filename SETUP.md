# Guia de Configuração e Instalação do Projeto (Setup)

Este guia orienta passo a passo como subir o projeto "Ferias" e toda a sua infraestrutura de IA e comunicação em outra máquina.

---

## 1. Requisitos do Sistema
* Python 3.10 ou superior.
* Docker e Docker Compose instalados.
* [LM Studio](https://lmstudio.ai/) (para execução local do modelo de linguagem).

---

## 2. Preparação do Ambiente Python e Django

1. **Clonar o Repositório**:
   ```bash
   git clone <URL_DO_REPOSITORIO>
   cd ferias
   ```

2. **Criar e Ativar o Ambiente Virtual (Virtualenv)**:
   ```bash
   # Criar o ambiente virtual
   python3 -m venv .venv

   # Ativar no macOS/Linux
   source .venv/bin/activate

   # Ativar no Windows (Prompt de Comando)
   .venv\Scripts\activate.bat
   ```

3. **Instalar Dependências**:
   ```bash
   pip install --upgrade pip
   pip install -r requirements.txt
   ```

4. **Configurar o Arquivo de Variáveis de Ambiente (`.env`)**:
   Copie o arquivo de exemplo na raiz do projeto e crie o seu `.env`:
   ```bash
   cp .env.example .env
   ```
   Abra o arquivo `.env` criado e configure os valores das credenciais, principalmente:
   * `BUSINESSMAP_BASE_URL` e `BUSINESSMAP_API_KEY` (Credenciais do Kanbanize).
   * Parâmetros do LM Studio (se necessário alterar IPs ou portas).
   * Usuários e credenciais locais do TOTVS/NinjaOne (caso utilize as integrações).

5. **Executar as Migrações do Banco de Dados**:
   ```bash
   python manage.py migrate
   ```

6. **Iniciar o Servidor de Desenvolvimento**:
   ```bash
   python manage.py runserver 0.0.0.0:8000
   ```

---

## 3. Instalação e Configuração do LLM (LM Studio)

O projeto está configurado para consumir o modelo **Qwen** localmente.

1. **Baixar o LM Studio**:
   Acesse [lmstudio.ai](https://lmstudio.ai/) e faça o download/instalação correspondente ao seu sistema operacional.

2. **Baixar o Modelo Qwen 9B**:
   * Abra o LM Studio.
   * Na barra de pesquisa lateral, procure por: `qwen2.5` ou `qwen3.5`.
   * Selecione um modelo do tamanho de **9B** ou **7B** instruct (em formato GGUF, recomendando quantização `Q4_K_M` ou `Q5_K_M` para boa relação qualidade/performance).
   * O identificador padrão esperado na env é: `qwen/qwen3.5-9b` (ou o nome exato que o LM Studio mapear para o seu modelo).

3. **Subir o Servidor Local de Inferência**:
   * No menu lateral esquerdo do LM Studio, clique no ícone de **Local Server** (ícone de tomada/servidor).
   * Selecione o modelo Qwen baixado no seletor do topo para carregá-lo na memória.
   * *(Opcional)* No menu de configurações à direita, habilite **GPU Offload** se a máquina possuir placa de vídeo dedicada (Nvidia/Apple Silicon) para acelerar a inferência.
   * Habilite a opção **Enable Thinking** se estiver usando um modelo da linha `Qwen-2.5-Instruct` configurado para raciocínio.
   * Clique em **Start Server** na porta padrão `1234`. O endpoint local estará disponível em `http://localhost:1234/v1`.

---

## 4. Inicialização da Evolution API (WhatsApp)

O ambiente conta com uma infraestrutura local da **Evolution API v2** empacotada em Docker Compose (PostgreSQL, Redis e Evolution API).

1. **Navegar até a pasta do docker**:
   ```bash
   cd docker/evolution-homolog
   ```

2. **Subir os Containers**:
   ```bash
   docker compose up -d
   ```
   Isso subirá os seguintes serviços:
   * **`evolution-homolog-api`** (Porta `8081`)
   * **`evolution-homolog-redis`** (Cache de sessões do WhatsApp)
   * **`evolution-homolog-postgres`** (Banco de dados dedicado da Evolution)

3. **Verificar se os containers estão rodando**:
   ```bash
   docker compose ps
   ```

4. **Configuração da Instância e Conexão**:
   * Acesse o Manager embutido da Evolution API em: `http://localhost:8081/manager/`.
   * Crie uma instância de teste de homologação usando os dados que estão mapeados no projeto:
     * **Nome da Instância**: `lang-homolog`
     * **Token de Autenticação**: `3FCF57842FBA-4E96-8721-25A93254C4BB`
   * Conecte o celular lendo o QRCode gerado na tela.

5. **Configuração do Webhook**:
   Para que as mensagens recebidas no WhatsApp sejam encaminhadas para o Django, configure o Webhook da sua instância `lang-homolog` no painel do Manager:
   * **URL de Destino**: `http://<SEU_IP_LOCAL>:8000/bot/webhook/` (ou `http://host.docker.internal:8000/bot/webhook/` se estiver rodando o Django de dentro de outro container).
   * **Eventos a habilitar**: `MESSAGES_UPSERT`, `MESSAGES_UPDATE`, `CONNECTION_UPDATE`.

6. **Configuração do Grupo de Testes**:
   Obtenha o JID do grupo de WhatsApp homologado no qual o robô responderá e configure no seu `.env` do Django:
   ```env
   BOT_ALLOWED_GROUP=120363387414003541@g.us
   ```

---

## 5. Estrutura de Portas do Ambiente Local

* **Django**: `http://localhost:8000`
* **LM Studio (OpenAI-compatible API)**: `http://localhost:1234`
* **Evolution API (WhatsApp Gateway)**: `http://localhost:8081`
* **Evolution Postgres**: Porta interna `5432` (mapeada no compose)
* **Evolution Redis**: Porta interna `6379` (mapeada no compose)
