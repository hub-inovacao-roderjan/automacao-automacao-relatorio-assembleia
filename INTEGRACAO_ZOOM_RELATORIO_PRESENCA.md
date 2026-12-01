# Integração com a API do Zoom para relatório de presença

Referência para a IA responsável pela implementação. Documentação oficial consultada em 27/11/2026. A viabilidade foi confirmada na documentação. A licença, os escopos e a disponibilidade dos dados ainda precisam ser validados na conta do Hub.

## Objetivo e escopo

Implementar uma integração direta com a API REST do Zoom para listar reuniões encerradas da conta, selecionar uma ocorrência e baixar um relatório com os dados da reunião e de seus participantes. A implementação deve funcionar sem n8n, com as chamadas do Zoom feitas pelo backend. Se houver uma aplicação existente, aproveite suas convenções de autenticação, configuração e exportação. Para uma implementação nova no Hub, Python com FastAPI é uma opção.

O escopo cobre reuniões do Zoom Meetings. O endpoint `/meetings/{meetingId}/jointoken/local_archiving` emite um token para captura de áudio e vídeo em tempo real. A consulta de presença usa os endpoints de relatórios. [Zoom Meetings API](https://developers.zoom.us/docs/api/meetings/)

## Autenticação no backend

Crie e ative um aplicativo **Server-to-Server OAuth** no Zoom App Marketplace da conta que hospeda as reuniões. O plano **Pro ou superior** é pré-requisito documentado para os relatórios de detalhe e de participantes. Configure as credenciais no gerenciador de segredos ou no ambiente do backend.

| Variável sugerida | Valor |
|---|---|
| `ZOOM_ACCOUNT_ID` | Account ID do aplicativo |
| `ZOOM_CLIENT_ID` | Client ID do aplicativo |
| `ZOOM_CLIENT_SECRET` | Client Secret do aplicativo |

Envie `POST https://zoom.us/oauth/token` com autenticação HTTP Basic, usando o Client ID como usuário e o Client Secret como senha. Envie `grant_type=account_credentials` e `account_id` como formulário `application/x-www-form-urlencoded`. Use `Authorization: Bearer <access_token>` nas chamadas da API. A base REST é `https://api.zoom.us/v2`.

Reutilize o token até pouco antes do vencimento indicado em `expires_in`, normalmente uma hora. Para renovar, faça outra solicitação com `account_credentials`. Mantenha o token e as credenciais no backend, fora do repositório, do navegador e dos logs. [Server-to-Server OAuth](https://developers.zoom.us/docs/internal-apps/s2s-oauth/)

## Endpoints e escopos

Os caminhos abaixo são relativos à base `https://api.zoom.us/v2`.

| Operação | Caminho | Escopo granular |
|---|---|---|
| Listar reuniões realizadas | `GET /report/history_meetings` | `report:read:list_history_meetings:admin` |
| Obter o resumo da ocorrência | `GET /report/meetings/{meetingUUID}` | `report:read:meeting:admin` |
| Listar a presença da ocorrência | `GET /report/meetings/{meetingUUID}/participants` | `report:read:list_meeting_participants:admin` |
| Resolver ocorrências quando só houver o ID numérico | `GET /past_meetings/{meetingId}/instances` | `meeting:read:list_past_instances:admin` |
| Consultar presença em reunião com uma única pessoa, se necessário | `GET /past_meetings/{meetingUUID}/participants` | `meeting:read:list_past_participants:admin` |

Os dois últimos escopos só são necessários se os respectivos caminhos fizerem parte da implementação. Os parâmetros de rota dos relatórios aparecem como `meetingId` na documentação do Zoom e aceitam o UUID da ocorrência.

[Zoom Meetings API — Reports e Meetings](https://developers.zoom.us/docs/api/meetings/)

## Fluxo de consulta e exportação

### 1. Listar por período

- Receba as datas inicial e final em `YYYY-MM-DD`. Chame `/report/history_meetings` com `from`, `to` e `meeting_type=meeting`. Use `search_key` se houver busca por assunto ou ID numérico.
- A API retorna até um mês por consulta. Para um período maior, divida a busca em janelas mensais e elimine duplicatas pelo UUID.
- Leia a lista `history_meetings`. Exiba assunto, início, anfitrião e ID numérico. Guarde `meeting_uuid` como valor da seleção.
- Percorra `next_page_token` até acabar, com os mesmos filtros da primeira chamada. Trate retorno vazio como ausência de reuniões no período.

### 2. Selecionar a ocorrência

- Use o `meeting_uuid` selecionado nas chamadas de resumo e presença. O ID numérico pode se repetir em reuniões recorrentes e, quando usado diretamente nos relatórios, retorna a ocorrência mais recente.
- Se a entrada for apenas o ID numérico, liste as ocorrências encerradas por `/past_meetings/{meetingId}/instances` e permita a escolha pela data e hora.
- Guarde o UUID original. Ao montar os caminhos de relatório, codifique o UUID como um segmento de URL. Codifique duas vezes se começar com `/` ou contiver `//`. O endpoint alternativo `/past_meetings/{meetingUUID}/participants` documenta dupla codificação para qualquer `/` no UUID. Confira a URL final produzida pelo cliente HTTP.

### 3. Montar a lista de presença

- Consulte o resumo e todas as páginas de `participants` usando o UUID selecionado. Preserve os horários originais na leitura e aplique `America/Sao_Paulo` na exibição e na exportação.
- Use uma linha por entrada no relatório detalhado. O Zoom pode retornar outra linha quando a pessoa reconecta. O campo `user_id` pode mudar entre entradas.
- Conte presença a partir de `status=in_meeting`. Se incluir registros `in_waiting_room`, sinalize-os e exclua seu tempo do cálculo de presença. Preserve campos ausentes como vazios. O e-mail pode vir vazio, inclusive para convidados externos.
- Se houver uma visão consolidada, use `participant_user_id`, `registrant_id` quando solicitado ou outro identificador confiável. Mantenha registros sem identificação segura separados. Quando houver intervalos sobrepostos para uma mesma pessoa identificada, calcule a união dos intervalos para evitar dupla contagem.
- O relatório padrão documenta reuniões com duas ou mais pessoas, incluindo o anfitrião. Para atender reuniões com apenas uma pessoa, use o endpoint alternativo e valide se a conta possui a opção **Show one person meetings and webinars on Dashboard and Reports** habilitada.

### 4. Gerar o arquivo

Gere o arquivo na aplicação a partir do JSON. Formato sugerido para o primeiro uso no Hub, **Excel (.xlsx)** com as abas abaixo.

| Aba | Colunas sugeridas |
|---|---|
| Reunião | ID numérico, UUID, assunto, anfitrião, início, fim, duração em minutos, quantidade de participantes informada pelo Zoom |
| Participantes | Nome de exibição, e-mail, entrada, saída, duração em segundos, situação |

Se precisar de CSV, gere um arquivo com uma linha por entrada e repita os dados da reunião em cada linha. Use UTF-8 e preserve campos textuais como texto na exportação. Em Excel, mantenha os identificadores como texto e deixe a unidade das durações explícita no cabeçalho.

Para validar a exportação manualmente, compare com o CSV do portal do Zoom na mesma ocorrência. Confira a opção de consolidação do portal antes de comparar o número de linhas. [Histórico de reuniões e exportação no portal do Zoom](https://support.zoom.com/hc/pb/article?id=zm_kb&sysparm_article=KB0082659)

## Erros e validação

| Resposta ou cenário | Tratamento |
|---|---|
| Token expirado ou rejeitado | Solicite outro token e repita a chamada uma vez. Se persistir, registre o erro sem o token. |
| Permissão insuficiente | Confira os escopos concedidos, a licença e se a reunião pertence à conta autorizada. Preserve o código de erro do Zoom nas informações de diagnóstico. |
| Ocorrência inexistente, expirada ou inacessível | Confira o UUID selecionado, a codificação e a janela de disponibilidade do endpoint. |
| HTTP 429, falha de rede ou erro transitório | Respeite `Retry-After` quando enviado e limite as tentativas com espera progressiva. Se a paginação falhar, sinalize a exportação como indisponível até recuperar todas as páginas. |

[Limites da API do Zoom](https://developers.zoom.us/docs/api/rate-limits/)

Antes de concluir a implementação, valide com uma reunião recente da conta. Compare assunto, horário e presença com o portal. Exercite também uma reunião recorrente com duas ocorrências, paginação, reconexão, participante sem e-mail, sala de espera e período vazio. Registre quais cenários rodaram com credenciais reais e quais foram verificados com respostas simuladas.

## Cadastro Firebird

Na exportação com DSN configurado, o cadastro usa `MAR_EMP` para identificar o condomínio, `SGC_EDF` para restringir a busca aos edifícios, `SGC_UNI` para as unidades e `SGC_PRP` para nome e e-mail dos proprietários. A consulta relaciona unidade e proprietário por `EMP_CODIGO` e `UNI_CODIGO` e seleciona o maior `PRP_DDMMAA` até o dia local da assembleia. A interpretação dessa data como início da vigência ainda precisa ser confirmada com o responsável pelo ERP.

Foram gerados CSV e PDF com as ocorrências reais de Itatiaia e Mediterraneo. O Firebird retornou 13 e 21 unidades com proprietário, respectivamente. As duas ocorrências ficaram sem correspondências confirmadas com o Zoom. Os testes automatizados usam nomes fictícios para verificar prefixos de aparelho, coincidências únicas, conflitos e reconexões.
