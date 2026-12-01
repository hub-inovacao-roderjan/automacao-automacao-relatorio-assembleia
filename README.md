# Relatório de presença de assembleias

Requer Python 3.11 ou superior. Execute na raiz do projeto.

```powershell
.venv/Scripts/python.exe -m pip install -e ".[test]"
.venv/Scripts/python.exe main.py
.venv/Scripts/python.exe main.py --listar
.venv/Scripts/python.exe main.py --listar --de 2026-11-01 --ate 2026-11-27 --debug
.venv/Scripts/python.exe main.py --exportar 92507067098 --de 2026-11-24 --ate 2026-11-24 --condominio 512
```

Sem argumentos, o CLI valida a autenticação. A listagem e a exportação consultam os últimos 30 dias por padrão. Use o mesmo período da listagem ao exportar. Para reuniões recorrentes, selecione pela data e pelo anfitrião ou passe `--ocorrencia` com o UUID exibido na listagem.

No Windows, `py main.py --listar` também usa a `.venv` do projeto se o launcher iniciar o Python global. Instale as dependências na `.venv` com o primeiro comando acima.

## Integração com o PortalHub

Crie a `.venv` na raiz do app com Python 3.11 ou superior e instale as dependências com `.venv/Scripts/python.exe -m pip install -e .`. O PortalHub inicia `run.py` sob demanda em `127.0.0.1:8233`. A interface fica no catálogo de Aplicações do PortalHub.

Copie `.env.example` para `.env` nesta pasta e preencha as chaves Zoom e o DSN, se utilizar o Firebird. A API usa exclusivamente esse arquivo para credenciais, DSN e habilitação. Use valores literais. Habilite `ASSEMBLY_REPORTS_ENABLED=true` na homologação quando a configuração estiver pronta. Consulte [PENDENCIAS.md](PENDENCIAS.md).

O PDF usa os nomes e as unidades revisados na tela. O CSV detalhado mantém uma linha por conexão do Zoom.

## Acesso ao Zoom

O aplicativo deve ser Server-to-Server OAuth. A configuração padrão usa `ZOOM_ACCOUNT_ID`, `ZOOM_CLIENT_ID` e `ZOOM_CLIENT_SECRET` para consultar os seis anfitriões na mesma conta. Para outra topologia, copie o [exemplo de configuração](config/zoom.example.toml) para `config/zoom.local.toml`.

| Organização no Zoom | Configuração |
|---|---|
| Seis usuários da mesma conta | Um perfil com `mode = "direct"` e os seis e-mails em `hosts`. |
| Subcontas acessíveis pela conta Master | Um perfil por subconta com `mode = "master"`, `target_account_id` da subconta, os anfitriões correspondentes e `env_prefix = "ZOOM"` compartilhado. |
| Subcontas com credenciais próprias | Um perfil direto por subconta com prefixo próprio, como `ZOOM_ADM01`, e as três variáveis correspondentes no ambiente ou no `.env`. |

Cada anfitrião deve aparecer em um único perfil. Se a API retornar identificadores de anfitriões no lugar dos e-mails, informe `host_ids = { "ID_DO_USUARIO" = "adm01@roderjan.com.br" }` no perfil, ajustando para os dados reais.

Ative no aplicativo os escopos granulares `report:read:list_history_meetings:admin`, `report:read:meeting:admin` e `report:read:list_meeting_participants:admin`. Para Master, use as variantes `:master`. Confira a licença para relatórios e se o aplicativo tem acesso às contas configuradas. [Meetings API](https://developers.zoom.us/docs/api/meetings/) · [Meetings Master API](https://developers.zoom.us/docs/api/meetings/ma/)

Na validação inicial desta instalação, o Zoom emitiu o token, mas retornou HTTP 400, código 4711, na consulta de histórico. Confira os escopos de relatório no Marketplace antes do teste com reuniões reais. [Erros OAuth do Zoom](https://developers.zoom.us/docs/integrations/oauth-error-messages/)

## Cadastro e arquivos gerados

### Preview da tela do PortalHub

Na raiz do projeto, execute:

```powershell
.venv/Scripts/python.exe preview/run.py
```

Abra http://127.0.0.1:8765 para escolher uma reunião fictícia, editar nomes e unidades e baixar o PDF com os dados revisados. O preview lê a amostra em `preview/participants.csv` e usa o gerador de PDF do app. Para usar outra porta, passe `--port 8766`.

Configure `OWNERS_ODBC_DSN=Systemar` no `.env` para usar o Firebird. A exportação usa o Windows ODBC com o driver na mesma arquitetura do Python. O programa tenta identificar o condomínio pelo assunto da reunião. Se houver dúvida, passe `--condominio CÓDIGO` ou configure um alias revisado em `config/condominios.local.toml`, a partir de [condominios.example.toml](config/condominios.example.toml).

O catálogo consulta `MAR_EMP`, `SGC_UNI` e `SGC_PRP`. Para cada unidade, usa o maior `PRP_DDMMAA` até o dia local da assembleia. Confirme com o responsável pelo ERP se essa data representa a vigência antes de usar essa regra para validar presença histórica.

Para nomes como “iPhone Carlos” e “Samsung Rafael”, o programa busca o texto após o prefixo e aceita um primeiro nome único no condomínio. Um nome de dispositivo sozinho pode ser resolvido por e-mail do cadastro ou por vínculo com um registro identificado na mesma ocorrência. Ambiguidades ficam em revisão.

Para usar um CSV de cadastro, passe `--cadastro CAMINHO`. Ele deve estar em UTF-8 e conter `unit,official_name` e, opcionalmente, `aliases` separados por `|`. Sem DSN configurado, o caminho padrão é `data/local/owners.csv`. Preserve zeros à esquerda em códigos e unidades.

Cada exportação cria uma pasta própria em `output/teste/`, ou no caminho passado em `--saida`. O PDF reúne os participantes que entraram na reunião nas colunas Condômino, Unidade e Assinatura. Quando há correspondência com o cadastro, usa o nome oficial. Se o Zoom informar uma unidade válida no nome, como `Flávio - Apto 803`, o PDF apresenta o código cadastrado na coluna Unidade. Se não for possível identificar a unidade, o campo fica em branco. A assinatura fica em branco para preenchimento manual. O CSV registra uma linha por conexão para conferência. Use `--debug` para detalhar requisições e tentativas.

```powershell
.venv/Scripts/python.exe -m pytest -q
```
