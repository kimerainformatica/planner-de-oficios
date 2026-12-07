# Arquitetura

Visão técnica do PLANNER ACQUA: como as partes se encaixam, onde fica cada regra e por quê.

## Visão geral

```mermaid
flowchart LR
    N[Navegador<br/>React + TypeScript] -- "/api (JSON + JWT)" --> A[FastAPI<br/>python -m app :3112]
    N -- "telas (frontend/dist)" --> A
    A -- SQLAlchemy / PyMySQL --> B[(MySQL 8.4<br/>banco oficios :3307)]
    A -- arquivos --> S[/backend/storage/]
    A -. verificação diária .-> S
```

- **Um processo só:**
  - a API FastAPI responde em `/api/*`;
  - entrega as telas já compiladas (`frontend/dist`), com fallback para `index.html`, para que as rotas do React
    funcionem ao recarregar;
  - documenta a si mesma em `/docs` (Swagger).
- **Banco:** MySQL 8.4 em produção. Os testes da API usam SQLite em memória, e os testes de tela usam SQLite em
  arquivo temporário.
- **Arquivos:** ficam no disco (`STORAGE_DIR`) com nome aleatório. O banco guarda os metadados e o hash SHA-256.
- **Tarefa em segundo plano:** uma thread inicia a verificação dos arquivos 60 s depois de ligar e repete a cada
  `VERIFICACAO_HORAS`. Ela só existe quando o sistema sobe por `python -m app`, nunca nos testes.

## Back-end (`backend/app`)

| Arquivo / pasta | Papel |
|---|---|
| `__main__.py` | Ponto de entrada: configura o log, recusa subir na rede com a `JWT_SECRET` padrão, agenda a verificação e chama o uvicorn |
| `main.py` | Cria o app FastAPI, registra os routers, o CORS e o serviço das telas |
| `config.py` | Configuração (`pydantic-settings`, lê `backend/.env`) |
| `database.py` | Engine e sessão do SQLAlchemy |
| `models.py` | Tabelas (SQLAlchemy 2, `Mapped`) |
| `schemas.py` | Entrada e saída da API (Pydantic v2) |
| `seguranca.py` | Hash de senha (PBKDF2-SHA256, 600 mil iterações) e JWT (HS256) |
| `deps.py` | Dependências: sessão do banco, usuário atual (valida o token e a `sessao_versao`), exigência de admin ou master |
| `routers/` | Uma rota por assunto: `auth`, `usuarios`, `oficios`, `anexos`, `lixeira` (com a verificação), `tipos`, `dashboard`, `feriados`, `exclusoes`, `auditoria`, `manutencao`, `preventivas`, `documentos_modelos` (modelos e pastas), `documentos` (com a verificação pública em `/api/publico`) |
| `services/` | Regras de negócio, sem HTTP (veja abaixo) |

### Serviços

| Serviço | Responsabilidade |
|---|---|
| `prazos.py` | Dias corridos entre datas, data limite de cada nível de alerta, classificação e feriados nacionais (inclui a Páscoa móvel) |
| `oficios.py` | Transições de status, etapa de recebimento, reabertura, correções, desfazer e ajuste quando o tipo muda |
| `tipos.py` | Tipos iniciais, validação do tipo de um ofício e `exige_recebimento` |
| `armazenamento.py` | Gravação dos arquivos (nome aleatório, hash, limite de tamanho e extensões) e envio para a lixeira |
| `integridade.py` | Verificação dos arquivos (existe? mesmo hash?) e agendamento |
| `limite_login.py` | Contagem de senhas erradas por login + IP e bloqueio temporário (em memória) |
| `analise.py` | Indicadores e agrupamentos do painel. É a mesma rotina para a tela, o Excel e o PDF |
| `exportacao.py` | Gera o Excel (openpyxl, com gráficos nativos) e o PDF (ReportLab) |
| `exclusoes.py` | Exclusão de ofício com remoção dos arquivos, inclusive os da lixeira |
| `auditoria.py` | Registro de atividades (ação, descrição, antes → depois) e os nomes legíveis das ações |
| `modulos.py` | Catálogo dos módulos e quem administra o quê |
| `manutencao.py` | Helpdesk: papéis (operacional, técnico, admin), visibilidade por empresa, transições do chamado e situação do prazo |
| `relatorio_tecnico.py` | PDF do relatório técnico (ReportLab) |
| `preventivas.py` | Datas dos planos de preventiva, situação de cada uma e avisos internos |
| `documentos.py` | Documentos: numeração (continua a do Planner no ofício), hash do conteúdo, código de verificação, permissões, etapas e prazos, e o PDF no modelo da unidade (ReportLab, com timbrado, Arial/Times New Roman e QR code), montado pela estrutura do modelo (externo, interno ou simples) |
| `modelos_documento.py` | Modelos de documento: o ofício e o memorando da instalação, o formato copiado para o documento na emissão e a validação ao criar |
| `acervo.py` | Acervo: ficha lida do nome e do cabeçalho, texto para a busca (pypdf, docx, xlsx e OCR), versões, lista mestra e a entrada do documento controlado emitido |
| `ocr.py` | OCR do Windows em português (pywinrt + pypdfium2), opcional: preto e branco (Otsu) e leitura linha a linha |
| `construcao.py` | Lê Word, Excel, PDF e digitalizado e monta o texto do documento controlado (seções, tabelas, figuras, capa e histórico); classifica cada arquivo (documento, formulário ou arquivo) e cria o rascunho |
| `cargos.py` | Cargos da unidade (código, nome da folha de pagamento e grupo; o nome que o MASTER der, guardado em `cargos_nomes`, vale no lugar dele), o catálogo de especialidades dos dentistas, o conselho de classe que cada cargo exige (validação e texto do registro) e a conversão do cargo escrito à mão |
| `assinatura_govbr.py` | Confere os PDFs assinados no GOV.BR (pyHanko): mesmo documento, assinatura íntegra e certificado da cadeia em `backend/certificados/`, sem internet |
| `visao_clinica.py` | Integração com a Visão Clínica: acessos de lá, passe de entrada, aviso de mudança, reconciliação periódica (thread iniciada em `__main__.py`) e leitura dos pedidos assinados por ela (conferência de senha) |

## Módulos

A plataforma é uma base de módulos: **Ofícios** (`OFICIOS`), **Manutenções Integradas** (`MANUTENCAO`) e **Documentos** (`DOCUMENTOS`).
Os módulos da Visão Clínica (`VC_CLINICA`, `VC_FATURAMENTO`, `VC_AUDITORIAS`; `Modulo.da_visao_clinica`) usam o
mesmo `usuario_modulos`, mas não têm rotas aqui: o Início mostra cartões que abrem a Visão Clínica com o passe.

### Integração com a Visão Clínica (login único)

O PLANNER ACQUA é o dono dos usuários. A Visão Clínica (Node, outro servidor e outro banco) guarda uma cópia de quem é
vinculado (`usuarios.planner_id`, `planner_versao`). Todas as mensagens são JWT HS256 com `INTEGRACAO_SEGREDO`,
60 s e `jti` de uso único:

| `typ` | De → para | Quando |
|---|---|---|
| `passe` | Planner → VC (pelo navegador) | Cartão do Início: `/api/auth/planner?passe=…` abre a sessão de lá |
| `sincronizacao` | Planner → VC (`/api/integracao/usuarios`) | Cadastro mudou ou a pessoa saiu; `encerrar_sessoes` encerra as sessões de lá |
| `reconciliacao` | Planner → VC (`/api/integracao/reconciliar`) | A cada `INTEGRACAO_RECONCILIAR_MINUTOS` (30 s depois de uma falha): lista completa; quem sumiu fica inativo |
| `conferir_senha` | VC → Planner (`/api/integracao/visao-clinica/conferir-senha`) | Assinatura de relatório e, na etapa 3, login de quem é vinculado |

`versao` (= `sessao_versao`) sobe quando a senha muda; lá, uma versão maior encerra as sessões abertas.

- **Acesso:** `usuario_modulos` guarda o papel (`ADMIN` ou `CLIENTE`) de cada usuário em cada módulo. `usuarios.perfil` é
  global: `MASTER` (acesso total) ou `CLIENTE`. `Usuario.perfil_no(modulo)`, `tem_acesso(modulo)` e `eh_admin_no(modulo)`
  (em `models.py`) respondem a todas as perguntas de permissão. Elas leem o banco a cada requisição, então uma mudança
  de acesso vale na hora.
- **Rotas de um módulo:** o `APIRouter` do módulo declara `dependencies=[Depends(exige_acesso_ao(Modulo.X))]`
  (`deps.py`). Para algo só dos administradores do módulo, use `exige_admin_do(Modulo.X)`. O Planner usa
  `ACESSO_OFICIOS`, e `AdminDep`/`eh_admin` significam "administrador do Planner".
- **Gestão de usuários:** `routers/usuarios.py` (regras no cabeçalho do arquivo). `GestorDep` = master ou admin de algum módulo.
- **Catálogo:** `services/modulos.py` (nome, descrição e rota de cada módulo) e `GET /api/modulos`.
- **Front-end:** depois do login, `/modulos` (o Início) mostra o que o usuário pode abrir (com um só módulo, entra
  direto). Uma casca só (`components/Casca.tsx`) envolve todas as telas: o menu de cada módulo está em
  `components/menu.tsx` (`useMenu`, `useSistema`, `MODULO_MENU`), e o módulo do menu vem do endereço
  (`moduloDaRota`). Ofícios mantém os endereços de sempre (`/`, `/oficios`…); Manutenção em `/manutencao`,
  Documentos em `/documentos`; `/usuarios` e `/conta` são compartilhadas. As telas são carregadas sob demanda
  (`React.lazy` em `App.tsx`).

### Criar um módulo novo

1. Acrescente o valor em `Modulo` (`models.py`) e uma migração que amplie o enum `modulo` do banco.
2. Registre nome, descrição e rota em `CATALOGO` (`services/modulos.py`).
3. Crie o router com `exige_acesso_ao(Modulo.X)` e registre em `main.py`.
4. No front-end: `Modulo` (`types.ts`), `MODULOS` (`utils/modulos.ts`), o módulo em `MODULO_MENU` e os grupos em
   `useMenu` (`components/menu.tsx`), o prefixo em `moduloDaRota` e as rotas em `App.tsx` dentro de
   `<ComAcesso modulo="X" />`. O Início e o menu passam a mostrá-lo sozinhos.

## Modelo de dados

```mermaid
erDiagram
    usuarios ||--o{ usuario_modulos : "acessa módulos"
    usuarios ||--o{ oficios : "é dono"
    tipos_oficio ||--o{ oficios : classifica
    oficios ||--o{ historico_status : "tem eventos"
    oficios ||--o{ anexos : "tem documentos"
    historico_status ||--o| anexos : "evidência do evento"
    oficios ||--o{ anexos_lixeira : "versões anteriores"
    oficios ||--o{ solicitacoes_exclusao : "pedidos"
    usuarios ||--o{ auditoria : "fez"
    oficios ||--o{ auditoria : "sobre"

    usuarios {
        int id PK
        string login UK
        string senha_hash
        enum perfil "MASTER (global) | CLIENTE (comum)"
        bool ativo
        int sessao_versao "vai no JWT"
    }
    usuario_modulos {
        int id PK
        int usuario_id FK
        enum modulo "OFICIOS | MANUTENCAO"
        enum perfil "ADMIN | CLIENTE"
    }
    tipos_oficio {
        string codigo PK
        string nome
        string nome_curto
        bool exige_entrega
        bool ativo
        int ordem
    }
    oficios {
        int id PK
        int dono_id FK
        string numero "único por dono + ano"
        date data_oficio
        string protocolo "único por dono"
        string tipo FK
        enum destinatario_tipo "SES | ACQUA | OUTROS"
        string destinatario_setor
        enum status
        date inicio_prazo
        date data_resposta
        date data_recebimento
    }
    historico_status {
        int id PK
        int oficio_id FK
        enum status_anterior
        enum status_novo
        date data_resposta
        date data_recebimento
        datetime anulado_em "desfeito por admin"
    }
    anexos {
        int id PK
        int oficio_id FK
        enum tipo
        int ciclo "0 ou id do evento"
        string caminho
        string hash_sha256
    }
    anexos_lixeira {
        int id PK
        int oficio_id FK
        string motivo "SUBSTITUIDO | REMOVIDO"
        datetime descartado_em
    }
    feriados {
        int id PK
        date data UK
        string descricao
    }
    solicitacoes_exclusao {
        int id PK
        int oficio_id FK "vira NULL ao excluir"
        string referencia
        enum status "PENDENTE | APROVADA | RECUSADA | CANCELADA"
    }
    auditoria {
        int id PK
        int usuario_id FK
        int oficio_id FK
        string acao
        json detalhes "antes → depois"
    }
```

Decisões importantes:

- **O alerta não fica gravado:** é calculado na hora a partir de `inicio_prazo` (ou `data_resposta`, na etapa de
  entrega). Assim, mudar os limites vale na hora para todos os ofícios.
- **Unicidade por dono:** `(dono_id, numero, ano)` e `(dono_id, protocolo)`. Clientes diferentes podem repetir
  números.
- **Um anexo por vaga:** `(oficio_id, tipo, ciclo)` é único. Documento do ofício e de referência usam `ciclo = 0`.
  Uma evidência usa o `id` do evento do histórico.
- **O histórico nunca é apagado** pelas correções: `anulado_em`, `anulado_por_id` e `anulado_motivo` marcam o que
  foi desfeito.
- **Auditoria legível depois de exclusões:** a auditoria e os pedidos guardam uma `referencia` em texto, e as chaves
  estrangeiras viram `NULL` quando o ofício é excluído.
- **Tipos como tabela:** os tipos viraram tabela na migração 0009. O ofício aponta para `tipos_oficio.codigo` com
  `ON DELETE RESTRICT`, então um tipo em uso não se apaga.

### Migrações (`backend/alembic/versions`)

| Nº | Conteúdo |
|---|---|
| 0001 | Estrutura inicial |
| 0002 | Tipo, destinatário e evidência da resposta |
| 0003 | Perfil master, pedidos de exclusão e auditoria |
| 0004 | Tipos Peças e Mobiliários |
| 0005 | Etapa de recebimento |
| 0006 | Correções dos administradores (desfazer) |
| 0007 | Entrega para Serviços e Outros |
| 0008 | Lixeira de anexos |
| 0009 | Tipos cadastráveis (tabela `tipos_oficio`) |
| 0010 | `sessao_versao` (trocar a senha encerra as sessões) |
| 0011 | Módulos: tabela `usuario_modulos`. Quem já existia vira cliente/administrador do Planner de Ofícios |
| 0012 | Helpdesk das Manutenções Integradas: `empresas_manutencao` (MSI, REALIZA PREDIAL, REALIZA CLIMATIZAÇÃO), perfil `TECNICO` com `usuario_modulos.empresa_id`, `chamados`, `chamado_interacoes` e `relatorios_tecnicos` |
| 0013 | Tempo de solução do chamado (`solucao_horas_uteis`, `solucao_horas_corridas`) e `oficios.chamado_id` (solicitação de peças/equipamentos) |
| 0014 | Regra: todo operacional da Manutenção (cliente/admin) recebe acesso de cliente ao Planner, se não tinha |
| 0015 | Manutenção preventiva: `planos_preventiva` (periodicidade por empresa) e `preventivas` (datas, realização, ateste) |
| 0016 | Prazos corridos: refaz `chamados.prazo_em`, tira `solucao_horas_uteis`, cria `chamado_interacoes.ocorrido_em` e o tipo `CORRECAO` |
| 0017 | Documentos: `documentos` (ofícios e memorandos redigidos no app) e `documento_assinaturas`; `usuarios.cargo` e `usuarios.matricula` |
| 0018 | Módulo `DOCUMENTOS` (acesso próprio) e `documentos.registrar_no_planner` (integração com o Planner) |
| 0019 | Assinatura GOV.BR: `documentos.forma_assinatura` e arquivos guardados, dados do certificado em `documento_assinaturas` e `usuarios.cpf` |
| 0020 | Planner de documentos: `modelos_documento` e `pastas_documento`; `documentos.tipo` passa a ser o código do modelo; `formato`, `pasta_id`, `prazo`, `concluido_em` e `concluido_por_id` |
| 0021 | Acervo: `acervo_arquivos` (com `ocr`) e `documentos_imagens`; `modelos_documento.capa`; `documentos.acervo_origem_id` e o corpo em `MEDIUMTEXT` |
| 0022 | Cargos: `usuarios.cargo` passa a ser o código do cargo (40 caracteres); o texto antigo é convertido |
| 0023 | Primeiro acesso: `usuarios.trocar_senha` e o registro no conselho (`conselho`, `conselho_numero`, `conselho_uf`) |
| 0024 | Nomes dos cargos: `cargos_nomes` (código → nome dado pelo MASTER; sem linha, vale o padrão) |
| 0025 | Acessos da Visão Clínica: o enum `usuario_modulos.modulo` ganha `VC_CLINICA`, `VC_FATURAMENTO` e `VC_AUDITORIAS` |

## Segurança

| Tema | Como é tratado |
|---|---|
| Senhas | PBKDF2-SHA256 com sal aleatório e 600 mil iterações. A senha nunca é guardada nem registrada em log |
| Sessão | JWT HS256 com validade de `JWT_EXPIRA_MINUTOS`. O token leva o id, o perfil e a `sessao_versao`; trocar a senha incrementa a versão e invalida os tokens antigos |
| Chave | O sistema se recusa a subir na rede com a `JWT_SECRET` padrão ou curta |
| Força bruta | 5 senhas erradas seguidas por login + IP → HTTP 429 por 5 minutos (configurável) |
| Autorização | Cada rota verifica o perfil. O cliente só enxerga os próprios ofícios (filtro no back-end, não na tela) |
| Arquivos | Extensões permitidas, tamanho máximo, nome aleatório no disco (o nome original fica só no banco), hash SHA-256 conferido diariamente, pasta `storage` com permissões do Windows restritas |
| CORS | Liberado para `localhost` e as faixas de rede interna (10.x, 172.16–31.x, 192.168.x), além de `CORS_ORIGINS` |
| Banco | Usuário próprio com acesso só ao banco `oficios`. O MySQL portátil aceita conexões só da própria máquina |
| Segredos | `.env`, banco, documentos, logs e backups ficam fora do repositório (`.gitignore`) |

## Front-end (`frontend/src`)

| Pasta | Papel |
|---|---|
| `api/` | `client.ts` (fetch com token, erros em português, download de arquivos) e `endpoints.ts` (uma função tipada por rota) |
| `auth/` | `AuthContext`: login, usuário atual, perfil, saída automática quando o token expira |
| `components/` | `Casca` e `menu` (menu lateral único dos módulos), ícones próprios animados (`Icones.tsx`), gráficos SVG (`graficos.tsx`), campos do ofício, upload, lixeira, seletor de tema, toasts, modal e badges (`ui.tsx`) |
| `pages/` | Uma tela por rota: Login, Painel, Ofícios, Novo ofício, Pedidos de exclusão, Atividades, Usuários, Feriados, Tipos de ofício, Arquivos |
| `pages/oficio/` | A tela do ofício, dividida em dados, anexos, histórico e janelas (resposta, correção, edição e exclusão) |
| `styles/` | CSS por assunto: `base` (cores e tipografia), `icones`, `layout` (casca e menu), `componentes`, `oficio`, `painel`, `admin`, `login`, `modulos`, `helpdesk`, `documentos` e, por último, `acabamento` (a densidade da Visão Clínica) |
| `utils/` | Formatação (datas, dias, rótulos), tema, tipos de ofício e download |

- **Dados:** TanStack Query, com cache, revalidação ao voltar para a aba e invalidação após cada alteração.
- **Rotas:** React Router. Os filtros do painel e da lista ficam no endereço, então podem ser compartilhados.
- **Gráficos:** SVG próprio, com cores validadas para daltonismo, tooltip, tabela alternativa e um eixo só.

### Visual "Correnteza"

- **Cores:** variáveis CSS em `styles/base.css`.
  - Identidade ACQUA: verde-água `#35bdaf` e azul-petróleo `#257e9c`.
  - Primária `#0f7c72`, para o texto branco ter contraste.
  - Menu em verde-petróleo `#0b3d44`.
- **Tema:** `data-theme="light|dark"` no `<html>`. Um script em `index.html` aplica o tema antes de desenhar a
  página, e o hook `utils/tema.ts` guarda a escolha em `localStorage` (`planner-tema`).
- **Fontes:** Sora (títulos e números) e Plus Jakarta Sans (texto), instaladas via `@fontsource`. Ficam dentro do
  build e funcionam sem internet.
- **Ícones:**
  - os do menu e das ações são próprios (`components/Icones.tsx`): traço de 1,75 e um detalhe na cor da marca, com
    um movimento por ícone no hover, definido em `styles/icones.css`;
  - os demais vêm do lucide-react.
- **Movimento:** entrada das telas, contadores que contam do zero (`NumeroAnimado`), barras que crescem, pílulas
  deslizantes, janelas com mola e o login com o símbolo animado. Com `prefers-reduced-motion`, tudo fica parado.
