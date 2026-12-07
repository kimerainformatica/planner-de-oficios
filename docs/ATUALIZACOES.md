# Atualizações

O que mudou em cada versão, da mais nova para a mais antiga, e o que fazer no servidor para aplicar.

| Versão | Data | Ramo | Resumo |
|---|---|---|---|
| 2.7 | 07/12/2026 | `feature/2.7-integracao-visao-clinica` | Login único com a Visão Clínica: o PLANNER ACQUA é o dono dos usuários e dos acessos (inclusive os da Visão Clínica), com reconciliação automática, saída única e assinatura dos relatórios com a senha daqui |
| 2.6.1 | 06/12/2026 | `main` | O MASTER renomeia os cargos da lista (tela Usuários → Cargos) |
| 2.6 | 06/12/2026 | `main` | Senha provisória com troca obrigatória no primeiro acesso, registro no conselho de classe (CRO, COREN, CRM…) para os cargos da saúde e cargos com os nomes da folha de pagamento; o sistema passa a se chamar PLANNER ACQUA, com o visual da Visão Clínica |
| 2.5 | 05/12/2026 | `main` | Acervo da Qualidade (controle de documentos ONA, lista mestra, busca no texto e OCR), os documentos do acervo construídos no app e os cargos da unidade |
| 2.4 | 25/11/2026 | `feature/2.4-planner-de-documentos` | Planner de documentos: modelos da instituição, assinatura escolhida em cada documento, pastas, prazos com alerta, etapas e quadro |
| 2.3 | 20/11/2026 | `feature/2.3-controle-de-tetos` | Módulo Documentos: ofícios e memorandos no modelo da unidade, com assinatura no app (memorandos) e pelo GOV.BR (ofícios), verificação e integração ao Planner |
| 2.2 | 14/11/2026 | `feature/2.2-preventivas-prazos-diagnostico` | Prazos em dias e horas corridas; seção Diagnóstico técnico, com relatório externo e do sistema interligados e editáveis |
| 2.1 | 14/11/2026 | `feature/2.2-preventivas-prazos-diagnostico` | Manutenção preventiva com ateste, avisos internos e nome da unidade |
| 2.0 | 13/11/2026 | `feature/modulos-manutencao-clinica` | Módulos, Manutenção Clínica (helpdesk) e solicitação de peças integrada ao Planner |
| 1.1 | 04/11/2026 | `main` | Documentação dos recursos de servidor e do custo de cada visual |
| 1.0 | 26/10/2026 | `main` | Planner de Ofícios: sistema, testes e documentação |

## 2.7 · Login único com a Visão Clínica

### O que mudou

- **Um login para os dois sistemas:** quem tem acesso à Visão Clínica vê os cartões dela no **Início** (Visão
  Clínica, Faturamento Clínico, Auditorias) e entra lá sem digitar a senha de novo. O PLANNER ACQUA gera um passe
  assinado (60 s, uso único) e a Visão Clínica abre a sessão dela com ele. Os dois sistemas continuam separados
  (bancos, servidores e portas próprios); só o cadastro das pessoas passa a ser um só.
- **Um cadastro de acessos:** os módulos da Visão Clínica são módulos como os daqui (`VC_CLINICA`,
  `VC_FATURAMENTO`, `VC_AUDITORIAS`), no mesmo campo **Acesso aos módulos** da tela Usuários (bloco *Visão Clínica ·
  mesmo login*): *Sem acesso* ou *Usa*; em Auditorias também *Usa e aprova os relatórios (diretoria)*. Só o MASTER
  libera esses acessos, e só o MASTER altera a conta de quem usa a Visão Clínica. A lista de usuários mostra os
  acessos de lá (*Auditorias · usa*, *Auditorias · aprova relatórios*).
- **Mudanças valem lá na hora:** nome, cargo, conselho, acessos, bloqueio e senha mudados aqui são avisados à Visão
  Clínica. Tirar um acesso, bloquear ou trocar a senha encerra as sessões abertas lá.
- **Reconciliação:** se um aviso se perder (a Visão Clínica reiniciando ou fora do ar), a cada
  `INTEGRACAO_RECONCILIAR_MINUTOS` (5) este servidor manda a lista completa e a Visão Clínica acerta quem estiver
  diferente; enquanto ela não responder, tenta de novo a cada 30 s. Quem sumiu da lista fica inativo lá.
- **Saída única:** *Sair* em um dos sistemas sai dos dois.
- **Assinatura dos relatórios de auditoria:** quem é vinculado assina lá com a **senha do PLANNER ACQUA** (a Visão
  Clínica pergunta a este servidor se a senha confere, com os mesmos bloqueios do login). Senha provisória não assina.
- **Etapa 3 (opcional, na Visão Clínica):** com `LOGIN_UNICO_OBRIGATORIO=1` no `server/.env` dela, as senhas locais
  de quem é vinculado são retiradas e o login de lá passa a conferir a senha aqui. Sem a variável (etapa 2), a senha
  antiga de lá continua valendo como reserva.
- **Vínculo das contas que já existiam:** `python scripts/vincular_visao_clinica.py` (em `backend`) liga cada usuário
  da Visão Clínica ao daqui pelo login (ou `--par login_vc=login_planner`), traz os acessos de lá para cá sem nunca
  diminuir os daqui e mostra o que faria; `--aplicar` grava.

### Banco de dados

| Migração | O que faz |
|---|---|
| `0025_acessos_visao_clinica` | Amplia o enum `usuario_modulos.modulo` com `VC_CLINICA`, `VC_FATURAMENTO` e `VC_AUDITORIAS` (ADMIN em `VC_AUDITORIAS` = aprova os relatórios) |

Na Visão Clínica, a migração 17 cria `usuarios.planner_id` e `usuarios.planner_versao` e a tabela
`integracao_passes` (passes já usados).

### Como aplicar no servidor

1. Faça o **backup** dos dois bancos e das pastas.
2. Atualize o código e, em `backend`, rode `alembic upgrade head` (deve mostrar `0025 (head)`).
3. No `backend/.env`: `VISAO_CLINICA_URL` (endereço da Visão Clínica, ex.: `http://192.168.70.141:3002`) e
   `INTEGRACAO_SEGREDO` (gere com `python -c "import secrets; print(secrets.token_urlsafe(48))"`).
4. No `server/.env` da Visão Clínica: `PLANNER_URL` (endereço deste sistema) e o **mesmo** `INTEGRACAO_SEGREDO`.
5. Gere as telas (`npm run build` em `frontend`), reinicie os dois sistemas e rode o vínculo (primeiro sem
   `--aplicar`, para conferir).

### Testes

- **API:** acessos da Visão Clínica como módulos (só o MASTER libera; ADMIN só em Auditorias), passe, aviso de
  mudança, saída única, lista da reconciliação, aviso perdido acordando a reconciliação, conferência da senha
  (certa, errada, pedido reusado, chave/emissor/tipo errados, senha provisória, bloqueio 429, integração desligada) e
  o plano do vínculo.
- **Ponta a ponta (ambiente de teste):** entrada pelo cartão, mudanças e bloqueio refletidos lá, saída única,
  reconciliação depois de a Visão Clínica ficar fora do ar, troca de senha encerrando as sessões lá e a etapa 3.

## 2.6.1 · Nomes dos cargos editáveis pelo MASTER

### O que mudou

- **Renomear cargos:** em **Usuários**, o MASTER tem o botão **Cargos**, com a lista agrupada como no campo de
  seleção, uma busca e, em cada cargo, o nome editável, quantas pessoas o têm e o conselho que ele exige. O nome novo
  vale na lista de usuários, no menu e nos documentos criados daqui em diante; o código do cargo não muda, então quem
  tem o cargo continua com ele, e os documentos já emitidos mantêm o nome da época. O botão ↺ volta ao nome original.
  Dois cargos não podem ter o mesmo nome, e cada renomeação fica no histórico de atividades (*Cargo renomeado*).
- Os administradores de módulo continuam escolhendo o cargo no cadastro, já com os nomes novos, mas não renomeiam.

### Banco de dados

| Migração | O que faz |
|---|---|
| `0024_nomes_dos_cargos` | Tabela `cargos_nomes` (código do cargo → nome dado pelo MASTER). Sem linha, vale o nome padrão |

### Como aplicar no servidor

1. Faça o **backup do banco**.
2. Atualize o código e, em `backend`, rode `alembic upgrade head`. Confira com `alembic current`: deve mostrar
   `0024 (head)`.
3. Gere as telas (`npm run build` em `frontend`) e reinicie o sistema.

### Testes

- **API:** renomear (nome novo na lista, no cadastro, no menu e nos documentos novos; o documento já feito mantém o
  da época), só o MASTER, nome repetido, curto ou comprido demais, cargo inexistente e a volta ao nome padrão.
- **Tela:** o MASTER renomeia um cargo, vê o nome original e volta a ele.

## 2.6 · Primeiro acesso, registro no conselho, cargos com os nomes reais e PLANNER ACQUA

### O que mudou

- **Senha provisória e troca obrigatória:** a senha criada ou redefinida por um administrador é **provisória**. No
  próximo acesso a pessoa vê a tela **Primeiro acesso** e escolhe uma senha só dela (pede a provisória, a nova e a
  confirmação) antes de abrir qualquer módulo. Na edição do usuário, o administrador pode marcar ou desmarcar
  *Pedir uma nova senha no próximo acesso*.
- **Registro no conselho de classe:** os cargos da saúde exigem o registro (conselho, número e UF):
  dentistas, ASB e TSB → **CRO**; enfermeiros(as), técnico(a) de enfermagem e coordenação da qualidade → **COREN**;
  médico(a) → **CRM**; técnico(a) em radiologia → **CRTR**; diretor(a) técnico(a) e clínico(a) → **CRO, CRM ou
  COREN**. O administrador informa no cadastro; se ficar em branco, a pessoa informa no primeiro acesso. O registro
  aparece na lista de usuários ("COREN-MA 123456").
- **Bloqueio no servidor:** enquanto faltar a troca da senha ou o registro, a API só responde à tela de primeiro
  acesso (o resto devolve `403`), não apenas a tela.
- **Minha conta:** link novo no menu de todos os módulos. A pessoa troca a própria senha (pedindo a atual; as
  sessões em outros computadores são encerradas) e mantém o registro no conselho.
- **Cargos com os nomes da folha de pagamento:** os nomes passam a ser os da folha ("Diretor(a)", "Enfermeiro(a)",
  "Coordenador(a) de Recursos Humanos", "Gerente Operacional", "Cirurgião(ã)-Dentista – Ortodontia"…). Os códigos
  não mudaram, então ninguém perde o cargo. Cargos novos: Diretor(a), Supervisor(a) de Suprimentos, Enfermeiro(a),
  Técnico(a) de Enfermagem, Médico(a), Técnico(a) em Saúde Bucal e Técnico(a) em Radiologia (41 cargos em 7
  grupos). Os documentos já feitos não mudam: o nome do cargo fica gravado neles.
- **PLANNER ACQUA:** o sistema muda de nome (login, menu, título da aba, PDFs e relatórios). O antigo "Planner de
  Ofícios" passa a ser o módulo **Ofícios**; os endereços (`/`, `/oficios`…) não mudam.
- **Visual da Visão Clínica:** um menu lateral único para os três módulos, com os botões de troca de módulo no topo,
  os grupos do módulo aberto e o grupo *Sistema* (Início, Usuários, Minha conta). No computador o menu recolhe aos
  ícones (botão no canto ou **Ctrl + B**, a escolha fica no navegador); no celular vira uma gaveta. A tela **Início**
  substitui a escolha de módulos: um cartão por módulo, com as funções e os contadores. Botões, campos, tabelas e
  janelas ficaram mais compactos e sem animações de "pulo", e o login mostra os três módulos.
- **Mais leve:** cada tela é baixada só quando é aberta, e os contadores do menu consultam só o módulo aberto.

### Banco de dados

| Migração | O que faz |
|---|---|
| `0023_primeiro_acesso` | `usuarios.trocar_senha` (quem já existe começa sem a obrigação) e `usuarios.conselho`, `conselho_numero` e `conselho_uf` |

### Como aplicar no servidor

1. Faça o **backup do banco**.
2. Atualize o código e, em `backend`, rode `alembic upgrade head`. Confira com `alembic current`: deve mostrar
   `0023 (head)`.
3. Gere as telas (`npm run build` em `frontend`) e reinicie o sistema.
4. Em **Usuários**, marque *Pedir uma nova senha no próximo acesso* para quem recebeu uma senha provisória antes da
   2.6. Quem tem cargo da saúde sem registro já será pedido no próximo acesso.

### Testes

- **API:** testes novos do primeiro acesso (senha provisória, bloqueio da API, registro exigido pelo cargo, só o
  registro pendente, minha conta) e dos cargos (a lista nova, os conselhos de cada cargo, o registro no cadastro e os
  nomes da folha de pagamento convertidos em cargo).
- **Front-end:** checagem de tipos e `npm run build` sem erros; os testes de tela seguem o menu novo.

## 2.5 · Acervo da Qualidade, documentos construídos no app e cargos

A partir da 2.5 o `main` tem todas as versões (2.0 a 2.5). Os ramos `feature/…` ficam só como histórico.

### O que mudou

- **Acervo** (módulo Documentos): os arquivos da instituição, em pastas e subpastas, com a ficha de cada um (título,
  código, versão, emissão, próxima revisão, tipo e setor). Busca no nome, no código e **no texto dos arquivos**;
  filtros por pasta, tipo, setor, situação e revisão. Redator e administrador enviam arquivos; quem enviou ou o
  administrador muda a ficha e põe **versões novas** (a anterior fica obsoleta, guardada); só o administrador apaga.
- **Controle de documentos (ONA):** a **Lista mestra** mostra os documentos vigentes com código, versão, emissão e
  próxima revisão, e sai em Excel para a auditoria. O documento perto da revisão (`ACERVO_DIAS_REVISAO`, padrão 60
  dias) ou vencido aparece marcado.
- **Documento controlado:** modelo com **capa, sumário, cabeçalho de controle** (código, versão, emissão, validade) e
  **histórico de revisões**; emitido no app, entra sozinho no acervo, na pasta dele, e deixa obsoleta a versão
  anterior. Modelo sem capa = **formulário** (só o cabeçalho de controle e o título). Opções novas: **página deitada**,
  **aprovação** própria do documento e **imagens** no texto.
- **Marcação nova no texto do controlado:** `## ` subseção, `1. ` e `a) ` itens numerados, `  - ` subitem,
  tabelas com `|` (`<` junta com a célula da esquerda, `^` com a de cima), `[imagem N]` e `**negrito**`.
- **Importação:** `python -m scripts.importar_acervo` traz uma pasta inteira (com as subpastas) para o acervo.
- **OCR dos digitalizados:** os PDFs escaneados e as imagens são lidos pelo OCR do Windows, em português, na própria
  máquina (nada sai dela), e passam a ser achados pela busca. O item lido por OCR fica marcado.
- **Construir no app:** os documentos do acervo (Word, Excel, PDF e digitalizados) viram **rascunhos controlados**
  no app, cada um na pasta do arquivo, com as seções, tabelas, figuras, a capa e o histórico do original. O rascunho é
  a **versão seguinte** do arquivo; emitido, o arquivo original fica obsoleto. O **Mapa da construção** (tela e Excel)
  diz o que cada arquivo vira (documento com capa, formulário ou fica como arquivo) e por quê. Registros (atas,
  portarias, certificados), desenhos (fluxogramas, mapas), apresentações e o que o app já faz ficam como arquivo. Em
  cada arquivo há o botão **Construir no app**; para todos de uma vez, `python -m scripts.construir_acervo`.
- **Cargos da unidade:** o cargo do usuário deixa de ser texto livre e passa a ser escolhido numa lista de 34 cargos
  em 6 grupos (direção e gerência, administrativo, TI, qualidade e enfermagem, atendimento, assistência
  odontológica; os de dentista, um por especialidade). O cargo aparece na lista de usuários, embaixo do nome no menu e
  no bloco de assinatura dos documentos. Não dá acesso a nada.

### Banco de dados

| Migração | O que faz |
|---|---|
| `0021_acervo` | Cria `acervo_arquivos` (ficha, texto lido, versões, situação, `ocr`) e `documentos_imagens`; `modelos_documento.capa`; `documentos.acervo_origem_id` (o arquivo de que o documento foi construído) e o corpo do documento em `MEDIUMTEXT` |
| `0022_cargos` | `usuarios.cargo` passa a guardar o código do cargo (até 40 caracteres). O texto antigo vira o código do cargo com as mesmas palavras ("GERENTE OPERACIONAL" → Gerência Operacional); o que não corresponde fica vazio, com aviso no log |

As duas foram ensaiadas num MySQL separado com uma cópia do banco do servidor: subida, volta e subida de novo, com
todos os documentos lidos, o PDF gerado e o hash da emissão conferido.

### Como aplicar no servidor

1. Faça o **backup do banco** e da pasta `storage`.
2. Atualize o código para o `main` e, em `backend`, rode `.venv\Scripts\pip install -r requirements.txt` (bibliotecas
   novas: `pypdf`, `pypdfium2` e os pacotes `winrt-*` do OCR) e `alembic upgrade head`. Confira com `alembic current`:
   deve mostrar `0022 (head)`.
3. Opcional, no `backend/.env`: `ACERVO_MAX_MB` (padrão 60), `ACERVO_DIAS_REVISAO` (60) e `ACERVO_OCR` (true).
4. Gere as telas (`npm run build` em `frontend`) e reinicie o sistema.
5. Para trazer o acervo de uma pasta (como administrador do módulo Documentos), em `backend`:
   `python -m scripts.importar_acervo "<pasta>" --pasta-raiz Qualidade --login <login>` (simula) e depois com
   `--aplicar`. Depois, `python -m scripts.construir_acervo --login <login> --ocr --aplicar --mapa mapa.xlsx` lê os
   digitalizados e constrói os rascunhos.
6. Em **Usuários**, confira o cargo de cada pessoa (o log da migração 0022 lista os que ficaram vazios).

### Testes

- **API:** 166 testes passando. Os novos cobrem o acervo (envio, ficha, versões, obsoleto, busca no texto, lista
  mestra, importação), o documento controlado (capa, sumário, histórico, formulário, página deitada, imagens, tabela
  longa quebrando a página), a construção a partir do Word, da planilha, do PDF e do digitalizado (OCR), o mapa e os
  cargos (a lista, o que o servidor aceita, o cargo no documento e a conversão do texto antigo).
- **Front-end:** checagem de tipos e `npm run build` sem erros. Telas conferidas no navegador com o acervo real da
  Qualidade numa cópia local: 466 arquivos mapeados, 176 construídos no app e os PDFs gerados sem erro (972 páginas nos 175 conferidos).

## 2.4 · Planner de documentos

### O que mudou

- **Modelos de documento da instituição:** em **Modelos de documento** (administrador do módulo) se cadastram os
  modelos que a instituição já usa: declaração, relatório, ata, termo, circular… Cada um define o cabeçalho (*externo*,
  como o ofício; *interno*, como o memorando; ou *simples*, só com o título), a numeração (01/2026, 001/2026…), o recuo,
  se imprime o assunto, se a data vai no fim, o rótulo da matrícula, o vocativo, o fecho, o texto com que o rascunho
  começa e a assinatura sugerida. *Ver exemplo em PDF* mostra o modelo antes de salvar. O ofício e o memorando viram os
  dois primeiros modelos, com a estrutura e a numeração de sempre.
- **Novo documento:** escolhe-se o modelo, e o rascunho já vem com o texto dele. No texto, uma linha que começa com
  `# ` vira título de seção e com `- `, item de lista.
- **Assinatura escolhida em cada documento:** no rascunho, *No app, com a senha* ou *No GOV.BR*; o modelo só sugere.
  Um memorando pode ser assinado pelo GOV.BR (e um ofício, no app).
- **Pastas:** o administrador cria as pastas; quem elaborou (ou o administrador) põe o documento numa pasta a qualquer
  momento. A lista e o quadro filtram por pasta.
- **Prazos com alerta:** cada documento pode ter uma data-limite, que conta até ele ser concluído: *Vence em N dias*,
  *Vence hoje*, *Atrasado*. Fica em atenção a partir de 3 dias antes (`DOCUMENTOS_DIAS_ATENCAO`). O menu ganha
  **Prazos**, com o número de documentos seus vencidos ou vencendo.
- **Etapas e quadro:** *Rascunho → Aguardando assinatura → Assinado → Concluído* (ou *Cancelado*). A lista ganha
  filtros por modelo, pasta, etapa e prazo e a ordem pelo prazo; o **Quadro** mostra as etapas lado a lado.
- **Concluir:** quando o documento foi assinado (à mão ou eletronicamente) e entregue, ou o assunto foi resolvido,
  *Concluir* tira o documento das pendências (inclusive de *Para assinar*) e para o prazo. *Reabrir* desfaz.
- **Os emitidos não mudam:** a emissão guarda o formato do modelo; mudar o modelo depois só vale para os documentos
  novos. Os emitidos antes da 2.4 continuam exatamente como saíram.
- **Correções:** as abas *Todos / Elaborados por mim / Para assinar* da lista ficavam desalinhadas; no tema escuro, um
  seletor desabilitado repetia a seta.

### Banco de dados

| Migração | O que faz |
|---|---|
| `0020_planner_de_documentos` | Cria `modelos_documento` (com o ofício e o memorando) e `pastas_documento`. Em `documentos`, o `tipo` passa a ser o código do modelo e entram `formato`, `pasta_id`, `prazo`, `concluido_em` e `concluido_por_id`. Os emitidos guardam o formato em que saíram |

Ensaiada num MySQL separado com uma cópia do banco do servidor: subida, volta e subida de novo, com todos os documentos
lidos, o PDF gerado e o hash da emissão conferido. Voltar para a 0019 só é possível sem documentos de outros modelos.

### Como aplicar no servidor

1. Faça o **backup do banco** e da pasta `storage`.
2. Troque para o ramo `feature/2.4-planner-de-documentos` e rode `alembic upgrade head` em `backend`. Confira com
   `alembic current`: deve mostrar `0020 (head)`. Não há bibliotecas novas.
3. Opcional: `DOCUMENTOS_DIAS_ATENCAO` no `backend/.env` (padrão 3).
4. Gere as telas (`npm run build` em `frontend`) e reinicie o sistema.
5. Como administrador do módulo, cadastre os modelos da instituição em **Modelos de documento** (confira cada um em
   *Ver exemplo em PDF*) e as pastas em **Pastas**.

### Testes

- **API:** 147 testes passando. Os 7 novos cobrem os modelos (cadastro só pelo administrador; ofício e memorando fixos;
  desativar e apagar), um documento de modelo novo do rascunho à emissão (texto do modelo, cabeçalho simples, data no
  fim, sem a linha do assunto), o formato guardado na emissão, o ofício e o memorando saindo como antes, a marcação de
  seções e listas, as pastas, os prazos, as etapas, o quadro, concluir e reabrir, e o memorando assinado pelo GOV.BR.
- **Front-end:** checagem de tipos e `npm run build` sem erros. Telas conferidas no navegador com dados de
  demonstração (lista, quadro, novo documento, modelo com prévia, rascunho, emitido, pastas e o celular no tema
  escuro), e os PDFs de uma declaração e de um relatório.

## 2.3 · Módulo Documentos (ofícios e memorandos)

### O que mudou

- **Novo módulo Documentos**, com acesso próprio: *Redator* (redige e assina) ou *Administrador* (vê todos, cancela
  e cuida do timbrado). Quem só redige não precisa usar o Planner.
- **Ofícios e memorandos redigidos no app.** O PDF reproduz os modelos da unidade (*Ofício modelo padrão* e
  *Memorando modelo padrão*):
  - A4, margens de 3 cm nas laterais e 2,5 cm em cima e embaixo, timbrado no topo e marca-d'água em página inteira;
  - número, data por extenso, destinatário (ofício) ou De/Para (memorando), assunto e assinaturas em Arial 12;
  - corpo (vocativo, parágrafos e fecho) em **Times New Roman 12**, justificado, espaçamento 1,5, com recuo na 1ª
    linha de **1,75 cm no ofício** e **1,25 cm no memorando**;
  - páginas numeradas a partir da 2ª.
- **Rascunho → emissão:** o rascunho é salvo sozinho e tem prévia do PDF ao lado. Na emissão o documento recebe o
  próximo número da sequência de quem elaborou (o ofício continua a numeração do Planner, ex.: 012/2026), a data de
  hoje e um **código de verificação** com QR code no rodapé. O texto fica travado.
- **Integração com o Planner de Ofícios:** no ofício, *Registrar no Planner de Ofícios ao emitir* (ligado para quem
  usa o Planner). Com ela, o ofício emitido entra no Planner como pendente de resposta, com o tipo e o destinatário
  escolhidos, e os prazos começam a contar. No Planner, o ofício tem o botão *Documento gerado* (ou *PDF do
  documento*, para quem acompanha o ofício sem ter o módulo), e o menu do Planner ganha o atalho *Redigir ofício*
  para quem tem o módulo.
- **Assinaturas:** o PDF sai com o espaço para assinar à mão (quem elaborou e o *De acordo*). No **memorando** (interno),
  depois da emissão, cada um também pode **assinar no app**, confirmando a senha; o carimbo aparece no PDF no lugar da
  assinatura à mão. O menu mostra quantos documentos esperam a sua assinatura.
- **Assinatura pelo GOV.BR nos ofícios** (externos): a pessoa baixa o PDF, assina no portal com a conta prata ou ouro e
  envia o arquivo de volta. O sistema confere se é o mesmo documento, se a assinatura está íntegra, se o certificado é
  do GOV.BR e se é da pessoa certa. Quem recebe confere em validar.iti.gov.br. Os ofícios já emitidos não mudam.
- **CPF no cadastro** (opcional): só para conferir quem assinou pelo GOV.BR; aparece sempre mascarado.
- **Verificação pública** (`/verificar/<código>`, sem login): mostra se o documento é autêntico, se foi cancelado e
  se o registro foi alterado depois da emissão (o hash do conteúdo é gravado na emissão).
- **Cancelar e refazer:** o emitido pode ser cancelado com o motivo (continua consultável, marcado como cancelado);
  *Fazer um novo a partir deste* cria um rascunho com o mesmo texto.
- **Timbrado:** o administrador do módulo envia o cabeçalho e a marca-d'água em **Timbrado**. Valem para todos os
  documentos.
- **Usuários:** cadastro com **cargo** e **matrícula/ID**, que já vêm preenchidos no bloco de assinatura.
- **Novo nome:** o módulo Manutenção Clínica passa a se chamar **Manutenções Integradas** (menu, telas, mensagens e
  relatório técnico em PDF). Nada muda nos dados nem nos acessos.

### Banco de dados

| Migração | O que faz |
|---|---|
| `0017_documentos` | Cria `documentos` e `documento_assinaturas` e acrescenta `usuarios.cargo` e `usuarios.matricula` |
| `0018_modulo_documentos` | Acrescenta o módulo `DOCUMENTOS` e a coluna `documentos.registrar_no_planner` |
| `0019_assinatura_govbr` | Forma de assinatura e arquivos guardados em `documentos`, dados do certificado em `documento_assinaturas` e `usuarios.cpf`. Os ofícios em rascunho passam para o GOV.BR |

Nada do que existe muda. Ninguém recebe o módulo sozinho: o master libera quem vai usar. Voltar a 0016 apaga os
documentos; a volta segura é o backup.

### Como aplicar no servidor

1. Faça o **backup do banco** e da pasta `storage`.
2. Troque para o ramo (`git fetch` e `git checkout feature/2.3-controle-de-tetos`), instale as bibliotecas (`pip install -r requirements.txt`: a nova é o pyHanko) e rode `alembic upgrade head` em `backend`. Confira com
   `alembic current`: deve mostrar `0019 (head)`.
3. No `backend/.env`, informe `DOCUMENTOS_CIDADE` e `DOCUMENTOS_UF` (ex.: `São Luís` e `MA`) e
   `DOCUMENTOS_URL_PUBLICA` (ex.: `http://192.168.0.10:3112`): o PDF do ofício fica guardado com esse endereço no QR code.
4. Gere as telas (`npm run build` em `frontend`) e reinicie o sistema.
5. Entre como master: em **Usuários**, libere o módulo **Documentos** (Redator ou Administrador) e preencha o cargo
   e a matrícula de quem assina; em **Documentos → Timbrado**, confira o cabeçalho e a marca-d'água.

### Testes

- **API:** 140 testes passando. Os 23 novos cobrem o rascunho e a emissão com o cadastro no Planner, a numeração que
  continua a do Planner (por pessoa e por tipo), o *De acordo* e a assinatura com a senha, quem vê o quê, o acesso ao
  módulo, o ofício sem registro no Planner, o redator sem o Planner, o PDF pelo ofício do Planner, a verificação
  pública (inclusive a alteração do registro), o cancelamento, a duplicação e o timbrado. A
  assinatura GOV.BR é testada com uma cadeia de certificados de mentira: uma e duas assinaturas e a recusa de certificado
  de fora, vencido ou de outra pessoa, de outro documento, de conteúdo alterado antes ou depois de assinar e de cópia
  antiga.
- **Front-end:** checagem de tipos e `npm run build` sem erros. Telas conferidas no navegador com dados de
  demonstração (lista, rascunho com prévia, emissão, assinaturas, verificação no computador e no celular, timbrado,
  usuários e o ofício no Planner).

## 2.2 · Prazos corridos e data do diagnóstico

### Prazos em dias e horas corridas

- **Planner de Ofícios:** o prazo de resposta e o de entrega passam a ser em **dias corridos**, da data do ofício
  (ou da resposta). Sábados, domingos e feriados contam. Os limites continuam em `DIAS_ATENCAO` (30) e
  `DIAS_CRITICO` (45), agora em dias corridos: ajuste no `.env` se quiser outros valores.
- **Manutenção Clínica:** o prazo do diagnóstico passa a ser em **horas corridas** da abertura (24 h = 1 dia), sem
  expediente. O tempo de solução também fica só em horas corridas.
- **Feriados:** não entram mais em nenhum prazo. A tela saiu do menu; o cadastro e a API continuam.
- **Chamados que já existiam:** a migração 0016 refaz o prazo de todos com a regra nova. A situação de cada um (no
  prazo, atrasado, cumprido) é recalculada.

### Seção Diagnóstico técnico

- No chamado, tudo o que é do diagnóstico fica numa seção só, abaixo dos dados: registrar, ver, editar e complementar.
  Saíram o botão *Relatório técnico* do topo e a opção *É uma resposta técnica* da caixa de comentário.
- **Registrar:** *Relatório externo* (o arquivo da empresa, com resumo opcional) ou *Relatório no modelo do sistema*,
  que pode levar o arquivo externo junto, no mesmo registro.
- **Editar depois**, no próprio registro: data e hora, resumo ou campos do relatório, e substituir o relatório externo.
  O arquivo anterior fica guardado na linha do tempo. Toda edição fica registrada como *Correção*.
- **Complementos:** outros relatórios depois do diagnóstico, sem mudar a data dele.

### Data e hora do diagnóstico

- No relatório externo (o laudo da empresa), o técnico informa **quando o diagnóstico foi feito**. É essa data que
  conta para o prazo, e não a hora em que o registro foi feito no sistema.
- No relatório técnico, a data e a hora do atendimento contam como a do diagnóstico.
- **Corrigir depois:** o técnico da empresa ou o administrador clica em **Editar**, no registro da seção *Diagnóstico
  técnico*. O prazo e o tempo de solução são recalculados e a correção fica na linha do tempo, com a data antiga e a
  nova.

### Banco de dados e configuração

| Migração | O que faz |
|---|---|
| `0016_prazos_corridos` | Refaz `chamados.prazo_em` em horas corridas, tira `solucao_horas_uteis`, cria `chamado_interacoes.ocorrido_em` e o tipo de interação `CORRECAO` |

- `MANUTENCAO_EXPEDIENTE_INICIO` e `MANUTENCAO_EXPEDIENTE_FIM` deixam de existir. Se estiverem no `.env`, são
  ignoradas.
- Voltar a 0016 não restaura o prazo antigo em horas úteis. A volta segura é o backup.

### Como aplicar no servidor

1. Faça o **backup do banco**.
2. Troque para o ramo (`git fetch` e `git checkout feature/2.2-preventivas-prazos-diagnostico`) e rode
   `alembic upgrade head` em `backend`. Confira com `alembic current`: deve mostrar `0016 (head)`.
3. Gere as telas (`npm run build` em `frontend`) e reinicie o sistema.

### Testes

- **API:** 117 testes passando. Os de prazo foram refeitos para dias e horas corridas, e há testes novos para a data
  do diagnóstico informada, a correção (permissões, limites, recálculo do prazo e do tempo de solução) e o relatório.

## 2.1 · Preventivas, avisos e unidade

### Manutenção preventiva

- **Planos:** o administrador cadastra cada rotina de preventiva de uma empresa técnica e define a periodicidade
  (a cada N dias, semanas ou meses), a primeira data e a tolerância. O contrato prevê a preventiva sem fixar os
  períodos, então eles ficam registrados aqui.
- **Agenda:** o sistema cria as datas sozinho e mostra a situação de cada uma: programada, para realizar agora,
  atrasada, realizada (no prazo ou com atraso) e não realizada.
- **Realização com evidência:** o técnico da empresa registra a data, quem executou e o que foi feito, e anexa o
  checklist ou a ordem de serviço.
- **Ateste:** o operacional ou o administrador confirma o serviço. O técnico não atesta.
- **Previsto x realizado por empresa:** tabela com o cumprimento de cada empresa no mês, para a fiscalização.

### Avisos internos

- O servidor não envia e-mail, então as pendências ficam no item **Avisos** do menu, com o número ao lado.
- Cada pessoa vê o que é dela: chamados com o diagnóstico atrasado ou vencendo, preventivas atrasadas ou para
  realizar agora e, para quem fiscaliza, preventivas aguardando ateste.

### Nome da unidade

- Cada unidade tem o próprio servidor. O nome configurado aparece no login, no menu e no PDF do relatório técnico.

### Banco de dados e configuração

| Migração | O que faz |
|---|---|
| `0015_preventivas` | Tabelas `planos_preventiva` e `preventivas` |

| Variável | Padrão | O que faz |
|---|---|---|
| `UNIDADE_NOME` | vazio | Nome da unidade deste servidor (ex.: `SORRIR PRAIA GRANDE`) |
| `UNIDADE_DESCRICAO` | vazio | Descrição que aparece abaixo do nome, no login |

### Como aplicar no servidor

1. Faça o **backup do banco**.
2. Troque para o ramo `feature/2.2-preventivas-prazos-diagnostico` e rode `alembic upgrade head`. Ele já leva até a
   2.2: `alembic current` mostra `0016 (head)`.
3. Acrescente `UNIDADE_NOME` (e, se quiser, `UNIDADE_DESCRICAO`) ao `backend/.env`.
4. Gere as telas (`npm install` e `npm run build` em `frontend`) e reinicie o sistema.
5. Cadastre os planos de preventiva em **Manutenção Clínica → Preventivas → Novo plano**.

Voltar a 0015 (`alembic downgrade -1`) apaga os planos e os registros das preventivas. A volta segura é o backup.

### Testes

- **API:** 117 testes passando (eram 106). Os novos cobrem as datas dos planos, a mudança de periodicidade, a
  visibilidade do técnico, a realização com evidência, o ateste, o previsto x realizado e os avisos por papel.

## 2.0 · Módulos e Manutenção Clínica

### Módulos e acesso

- O sistema passa a ter **módulos**: *Planner de Ofícios* e *Manutenção Clínica*. Depois do login, a tela
  **Módulos** mostra os que a pessoa pode abrir. Com um só, ela entra direto.
- O papel é definido **por módulo**, no cadastro do usuário:

  | Módulo | Papéis |
  |---|---|
  | Planner de Ofícios | Administrador, Cliente |
  | Manutenção Clínica | Administrador, Operacional, Técnico (com a empresa) |

- O **master** tem acesso total e edita o acesso aos dois módulos. Só ele cria administradores e outros masters.
- O **administrador** de um módulo cadastra e edita pessoas **só no próprio módulo**.
- **Regra do operacional:** todo operacional (operacional ou administrador da Manutenção) também tem o Planner. Ao
  habilitar alguém na Manutenção, o Planner vem como cliente. A tela não deixa tirar, e a API recusa (`400`).
- O **técnico** usa só a Manutenção e vê só os chamados da própria empresa.
- Ninguém altera o próprio acesso, e o sistema mantém pelo menos um master ativo.

### Manutenção Clínica (helpdesk)

- **Abertura do chamado** pelo operacional:
  - empresa técnica, título e descrição do problema;
  - local, equipamento e data/hora em que ocorreu.
- **Empresas técnicas** cadastráveis pelo administrador. Já vêm MSI, REALIZA PREDIAL e REALIZA CLIMATIZAÇÃO, cada uma
  com o próprio prazo (padrão de 24 horas).
- **Prazo de diagnóstico em horas úteis:** expediente das 08:00 às 18:00, de segunda a sexta, sem os feriados do
  Planner. A situação é calculada na hora: no prazo, vencendo (4 h úteis ou menos), atrasado, cumprido, cumprido com
  atraso.
- **Login do técnico:**
  - vê só os chamados da própria empresa e tem o próprio painel (**Meu painel**);
  - assume o chamado e responde com um comentário, um arquivo externo ou um **relatório técnico** no modelo do
    sistema, com PDF;
  - a resposta técnica ou o relatório contam como diagnóstico.
- **Andamento:** concluir (exige diagnóstico), reabrir e cancelar com motivo, com toda a linha do tempo registrada.
- **Tempo de solução:** ao concluir, o chamado grava quanto demorou do diagnóstico à solução, em horas úteis e
  corridas. O painel mostra a média por empresa. Reabrir apaga esse tempo, e ele é gravado de novo na próxima
  conclusão.
- **Painel** com contagens, desempenho por empresa e os chamados mais perto do prazo.
- **Quadro de acompanhamento** em quatro etapas: aguardando diagnóstico, em execução, aguardando peças, concluídos.
  Tem filtros e indicadores e se atualiza a cada 30 segundos.

### Peças e equipamentos, integrados ao Planner

- No chamado, o operacional abre uma **solicitação de peças ou equipamentos**. Ela é cadastrada como **ofício no
  Planner** (tipos *Peças para Manutenção/Engenharia Clínica* e *Equipamentos*), ligada ao chamado.
- O **documento é anexado no Planner**, no próprio ofício. O chamado lista os documentos para download, inclusive
  para o técnico, e tem o atalho "Anexar o documento no Planner de Ofícios".
- **Espelhamento:** cada ação no ofício entra na linha do tempo do chamado como "Planner de Ofícios · …", com o autor:
  - anexos enviados ou removidos;
  - resposta, entrega e correções;
  - desfazer e exclusão.
- O chamado fica em **Aguardando peças** enquanto algum ofício estiver pendente de resposta ou de entrega. Com a
  entrega registrada no Planner, volta sozinho à etapa em que estava.
- No Planner, o ofício mostra o **chamado** da Manutenção a que está ligado, com um link para ele.
- **Ofícios que já existem no Planner** (14/11/2026): o botão **Vincular ofício existente** liga ao chamado um
  ofício já cadastrado, sem cadastrar de novo.
  - A busca mostra os ofícios que a pessoa vê no Planner e que ainda não têm chamado.
  - Cada ofício fica em um chamado só. **Desvincular do chamado** desfaz, e o ofício continua no Planner.
  - Não muda o banco: usa a ligação `oficios.chamado_id` da migração 0013.

### Banco de dados

| Migração | O que faz |
|---|---|
| `0011_modulos` | Cria `usuario_modulos` e passa o perfil de cada usuário (não master) para o módulo Planner |
| `0012_helpdesk_manutencao` | Cria empresas técnicas (com as 3 iniciais), chamados, relatórios técnicos e a linha do tempo. Inclui o papel Técnico |
| `0013_solucao_e_pecas` | Tempo de solução no chamado e ligação ofício → chamado (`oficios.chamado_id`) |
| `0014_operacional_no_planner` | Dá o Planner, como cliente, a todo operacional que ainda não o tinha |

A 0014 só acrescenta acessos e não os retira ao voltar (`downgrade`). Para desfazer a atualização, restaure o backup.

### Configuração nova (opcional)

| Variável | Padrão | O que faz |
|---|---|---|
| `MANUTENCAO_EXPEDIENTE_INICIO` | `08:00` | Início do expediente usado no prazo dos chamados |
| `MANUTENCAO_EXPEDIENTE_FIM` | `18:00` | Fim do expediente (`00:00` = meia-noite) |
| `MANUTENCAO_ALERTA_HORAS` | `4` | Horas úteis restantes para o chamado aparecer como "vencendo" |

### Como aplicar no servidor

1. Faça o **backup do banco** com `mysqldump` (veja [INSTALACAO.md](INSTALACAO.md#6-backup)).
2. Troque para o ramo: `git fetch` e `git checkout feature/modulos-manutencao-clinica`. Depois da aprovação, ele entra no
   `main`.
3. `cd backend`, `.venv\Scripts\pip install -r requirements.txt` e `.venv\Scripts\alembic upgrade head`. Confira com
   `alembic current`: deve mostrar `0014 (head)`.
4. `cd ..\frontend`, `npm install` e `npm run build`.
5. Reinicie com `parar.bat` e `iniciar.bat`, e peça aos usuários um **Ctrl+F5**.
6. Na tela **Usuários**, habilite cada pessoa na Manutenção: operacionais, técnicos (com a empresa) e administradores.

O ramo parte do `main` (visual "Correnteza"). O `visual-classico` ainda não tem esta versão.

### Testes

- **API:** 106 testes passando (eram 62). Os novos cobrem módulos e acessos, horas úteis, prazo, visibilidade do
  técnico, relatório em PDF, tempo de solução, quadro, solicitação de peças e o espelhamento do Planner no chamado.
- **Front-end:** checagem de tipos (`tsc --noEmit`) sem erros e `npm run build` concluído.
- **Telas (Playwright):** os testes foram ajustados para a tela de Módulos, mas **não foram executados** nesta
  versão.
