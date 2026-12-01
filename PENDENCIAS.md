# Pendências de homologação no PortalHub

- Provisionar a `.venv` com Python 3.11 ou superior na pasta do app e instalar as dependências de `pyproject.toml`.
- Criar o `.env` na pasta do app a partir de `.env.example`. Provisionar as credenciais Zoom Server-to-Server OAuth e o DSN de leitura do Firebird ou o cadastro em `data/local/owners.csv`.
- Conferir os escopos, a licença Zoom e a disponibilidade dos seis anfitriões conforme `INTEGRACAO_ZOOM_RELATORIO_PRESENCA.md`. A validação anterior registrada no README retornou o código Zoom 4711 ao consultar o histórico.
- Confirmar com o responsável pelo ERP a interpretação de `PRP_DDMMAA` para assembleias passadas.
- Habilitar `ASSEMBLY_REPORTS_ENABLED=true` no `.env` do app no ambiente de homologação. A integração externa é desabilitada por padrão.
- Conferir uma ocorrência recente e duas recorrentes. Validar consulta vazia, paginação e falhas, revisão com unidade vazia, PDF revisado, CSV por conexão e bloqueio de acesso para usuários sem permissão.
- Confirmar os setores consumidores antes de ampliar o acesso no PortalHub. O acesso inicial foi atribuído a Admin.
