# SPEC — Segurança e bugs da versão web (varredura de 26/11/2026)

Varredura lendo o código dos dois repositórios (back `plataforma-conta-grafica`, front `Front_end`) e testando a produção por fora, sem gravar nada e sem criar conta.

**Resumo em uma frase:** hoje qualquer pessoa na internet consegue criar conta no site e, com a conta, gravar, mudar e apagar CGR, SR, PR e PV. Isso acontece porque o cadastro está aberto e os perfis estão desligados. Os itens S1 a S3 resolvem isso e vêm antes de tudo.

## 1. Como a varredura foi feita

| O quê | Como |
|---|---|
| Login, token e perfis | Leitura de `Src/api/auth.py`, `Src/api/perfis.py`, `Src/api/routers/auth.py` e `usuarios.py`. |
| Rotas e erros | Leitura de `Src/api/main.py`, `errors.py`, `serve.py` e dos routers com upload. |
| Upload de pastas e arquivos | Leitura de `Src/api/uploads.py`, `routers/auditoria.py`, `ret.py`, `conciliacao.py` e `excel_final.py`. |
| SQL | Busca por SQL montado com f-string: só aparecem nomes de tabela e coluna vindos do código; os valores vão sempre por `?`. **Sem injeção de SQL.** |
| Segredos no Git | `config.env` está versionado, mas a senha de e-mail está vazia, hoje e no histórico. Nenhum `.env`, chave ou token versionado. |
| Repositórios | Os dois estão **públicos** no GitHub, e o back versiona `seed/pmpv_data.db`. |
| Produção (só leitura) | Testes de CORS, rotas sem token, `/docs` e `POST /auth/cadastro` com nome inválido. Nenhuma conta foi criada. |
| Front | Token guardado no `localStorage`. Não há `dangerouslySetInnerHTML` nem `eval`. `vercel.json` só tem o rewrite, sem cabeçalhos de segurança. |

**O que já está bom e não muda:**
- As senhas usam scrypt com sal.
- O login gasta o mesmo tempo quando o e-mail não existe, o que dificulta descobrir quem tem conta.
- O token expira em 12 h.
- O perfil é lido do banco a cada requisição.
- O CORS só aceita o site da Vercel.
- Toda rota exige login, menos `/api/auth/*` e `/api/health`.
- O erro 500 não mostra caminho de arquivo nem traceback.
- O upload recusa `..` e caminhos absolutos, também dentro do .zip.
- O "quem fez" da trilha usa `ContextVar`, então uma requisição não se mistura com outra.

## 2. Achados

| Id | Gravidade | Achado | Onde |
|---|---|---|---|
| S1 | **Crítica** | Cadastro aberto em produção. O padrão do código é aberto (`PERMITIR_CADASTRO` vale "1" quando não está definido). | `auth.py:114`; variável no Railway |
| S2 | **Crítica** | Perfis desligados (`PERFIS_ATIVOS` vale "0" por padrão): todo usuário logado pode tudo, inclusive `DELETE /pr`, `DELETE /scg` e `DELETE /periodos`. Somado ao S1, um estranho pode apagar dados. | `perfis.py:131` |
| S3 | **Alta** | Não sabemos se alguém de fora já criou conta: o cadastro está aberto desde que o site entrou no ar. | banco de produção |
| S4 | Alta | O banco seed, com dados reais de CGR, PMPV e notas, está num repositório público. | `seed/pmpv_data.db` |
| S5 | Média | Login e cadastro não têm limite de tentativas. Isso permite tentar senhas em massa e, como o scrypt gasta CPU, também derrubar o servidor com muitos pedidos. | `routers/auth.py` |
| S6 | Média | O upload não tem limite de tamanho. Um .zip que explode ao descompactar (até 20.000 arquivos, sem limite de bytes) pode encher o disco e derrubar o serviço. | `uploads.py:37-52` |
| S7 | Média | Sem `JWT_SECRET` fixo, o segredo fica guardado no próprio banco: quem tem um backup do banco consegue forjar tokens. Na primeira subida, duas requisições ao mesmo tempo podem dar erro 500. | `auth.py:118-128` |
| S8 | Baixa | `/docs` e `/openapi.json` são públicos e mostram o mapa de todas as rotas. | `main.py:20` |
| S9 | Baixa | O site não manda cabeçalhos de segurança (CSP, proibição de abrir o site dentro de outro, `nosniff`, `Referrer-Policy`). Sem CSP, um XSS futuro roubaria o token do `localStorage`. | `Front_end/vercel.json` |
| S10 | Baixa | As dependências nunca passaram por auditoria de falhas conhecidas (`pip-audit`, `npm audit`). | `requirements-api.txt`, `package-lock.json` |
| S11 | Baixa | `forwarded_allow_ips="*"` aceita o cabeçalho `X-Forwarded-For` de qualquer um. Só importa quando o S5 limitar por IP: por isso o limite também conta por e-mail. | `serve.py:46` |

**Bugs encontrados na mesma varredura:**

| Id | Gravidade | Bug | Onde |
|---|---|---|---|
| BG1 | Baixa | Se a geração do arquivo falhar, a pasta temporária não é apagada. Em disco cheio, isso piora o problema (já tivemos `Errno 28`). | `auditoria.py:259-272`, `conciliacao.py:100-107`, `excel_final.py:58-68` e `:86-98` |
| BG2 | Baixa | Uma falha de rede ao abrir o site apaga o token e desconecta o usuário. Só um 401 deveria desconectar. | `Front_end/src/auth/AuthContext.tsx:53` |
| BG3 | Baixa | `auth._conn()` roda CREATE TABLE e confere a migração a cada requisição, e não fecha a conexão de forma explícita. | `auth.py:36-59` |
| B5 | Baixa | O aviso "incluída à mão antes" aparece em todas as notas faltantes (pendente desde 25/11). | ver `docs/plano.md` do front |
| B6 | Baixa | `Layout.tsx` trava a rolagem: falta conferir as telas longas no celular (pendente desde 25/11). | idem |

## 3. Correções

### Fase 0: hoje, só no painel do Railway, sem código (faz o Leandro)
1. **S1:** pôr `PERMITIR_CADASTRO=0`.
2. **S7:** pôr `JWT_SECRET`, um texto aleatório com 64 ou mais caracteres. Para gerar: `python -c "import secrets; print(secrets.token_hex(32))"`. Todos terão de entrar de novo uma vez.
3. **S3:** entrar como administrador e abrir `GET /api/usuarios` (o Claude pode mostrar como). Conferir se cada conta é de alguém da equipe. Se aparecer uma conta estranha:
   - ver na trilha (`/trilha`) o que ela gravou;
   - avisar antes de apagar qualquer coisa.
4. **S2:** dar os perfis certos a cada pessoa (`PUT /api/usuarios/{id}/perfis`). Depois, pôr `PERFIS_ATIVOS=1`. Ligar antes de dar os perfis tranca a equipe para fora.
5. Fazer o backup do volume `/data` antes dos passos 3 e 4.

### Fase 1: back, código pequeno com teste — FEITA em 26/11 (`tests/test_seguranca.py`)
- **S1, padrão seguro:** o padrão de `cadastro_aberto()` passa a ser fechado (`"0"`), e o cadastro só abre com `PERMITIR_CADASTRO=1`. Se o banco ainda não tem nenhum usuário, o cadastro fica aberto para criar o 1º administrador; isso evita trancar uma instalação nova.
  - Teste: sem a variável e com um usuário no banco, a resposta é 403; com o banco vazio, a resposta é 201.
- **S5, limite de tentativas:** limite em memória (o Railway roda uma instância só), sem biblioteca nova. A chave é o e-mail e também o IP.
  - Login: no máximo 5 erros em 15 minutos por e-mail e 30 por IP. Ao passar disso, a resposta é 429 com "Muitas tentativas. Espere alguns minutos e tente de novo."
  - Cadastro: no máximo 3 por hora por IP.
  - Acertar a senha zera o contador do e-mail.
  - Teste: o 6º erro dá 429; o acerto zera.
- **S6, limites de upload** em `gravar_envio`:
  - antes de extrair um .zip, somar `info.file_size`; acima de 2 GB descompactados, ou com uma entrada acima de 200 MB, a resposta é 422 com frase clara;
  - recusar entrada com taxa de compressão acima de 100 para 1;
  - teste com um zip falso gerado no teste, sem arquivo grande no disco.
- **S7:** se `PLATAFORMA_DB` está definido (ou seja, é servidor) e falta `JWT_SECRET`, registrar um aviso no log ao subir. O desktop e os testes continuam como estão.
- **S8:** só ligar `/docs` e `/openapi.json` quando `API_DOCS=1` (`docs_url=None`, `redoc_url=None`, `openapi_url=None` no caso contrário). No local, o `README` ensina a ligar.
- **BG1:** nas 4 rotas de arquivo, criar o arquivo dentro de `try/except` e apagar a pasta temporária se der erro, antes de relançar.
- **BG3:** criar as tabelas de login uma vez só, numa flag do módulo, e fechar a conexão com `contextlib.closing`.

- **S12, só ARPE (pedido do Leandro, 26/11):** só têm acesso `teste@gmail.com` e e-mails `@arpe.pe.gov.br` (domínio exato). Vale no cadastro (422), no login (401 igual ao de senha errada) e em toda requisição (conta antiga de fora perde o acesso na hora). `DOMINIOS_PERMITIDOS` e `EMAILS_PERMITIDOS` trocam a lista sem código. **Limite:** o sistema não confirma o e-mail; com o cadastro aberto, alguém poderia inventar um endereço @arpe.pe.gov.br. Por isso: cadastro fechado (o administrador cria as contas) ou `PERFIS_ATIVOS=1` (conta nova nasce só "consulta").

### Fase 2: front — FEITA em 26/11 (rota `GET /api/auth/cadastro-aberto` no back; `src/auth/sessao.ts` testado)
- **S9, cabeçalhos no `vercel.json`:**
  - `Content-Security-Policy` com `default-src 'self'`, `connect-src` para o próprio site e a API do Railway, `font-src` e `style-src` para o Google Fonts, `frame-ancestors 'none'` e `base-uri 'self'`;
  - o script do tema em `index.html` vai para `public/tema.js`, para não precisar de `'unsafe-inline'` em script;
  - `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin` e `Permissions-Policy: camera=(), microphone=(), geolocation=()`.
  - **Conferir no Chrome headless isolado**: as telas abrem, o tema não pisca, as fontes carregam e o console não mostra erro de CSP.
- **BG2:** no `AuthContext`, só apagar o token quando o erro for 401. Numa falha de rede, manter o token e mostrar "sem conexão com o servidor". Teste no Vitest.
- **S1 no front:** se o cadastro der 403, esconder "Criar conta" e mostrar a frase do back (já vem pronta).

### Fase 3: decisão do Leandro (sem código até decidir)
- **S4, repositório público com dados reais:**
  - **(a) Recomendada:** tornar o repositório do back **privado** (o Railway continua com acesso pelo app do GitHub). Custo zero e não mexe no histórico.
  - **(b)** Tirar o `seed/pmpv_data.db` do repositório e do histórico (`git filter-repo` e force push, que é destrutivo e precisa de confirmação). O que já foi publicado deve ser tratado como vazado.
  - O front pode continuar público: não tem dado nem segredo.
- **S10:** rodar `pip-audit -r requirements-api.txt` e `npm audit --omit=dev`, e atualizar só o que tiver falha conhecida.
- **Fica para depois:**
  - derrubar o token ao trocar a senha ou os perfis (coluna `versao_token`);
  - "esqueci a senha";
  - limite em banco ou Redis, se um dia rodar mais de uma instância.

## 4. Critérios de aceite
1. `POST /api/auth/cadastro` em produção dá **403**.
2. Com `PERFIS_ATIVOS=1`, um usuário só com "consulta" recebe **403** em `POST /api/auditoria/salvar` e em `DELETE /api/pr`.
3. Em produção, `GET /docs` e `GET /openapi.json` dão **404**.
4. O 6º login errado seguido com o mesmo e-mail dá **429**.
5. Um .zip com mais de 2 GB descompactados dá **422** e não grava nada no disco.
6. O site devolve os cabeçalhos CSP, `nosniff` e `Referrer-Policy`, e as telas abrem sem erro no console.
7. pytest e vitest verdes, com testes novos para S1, S5, S6, S8, BG1 e BG2, e nenhum teste grava no banco real.

## 5. Ordem e tamanho
| Ordem | Item | Quem | Tempo |
|---|---|---|---|
| 1 | Fase 0 (Railway, usuários, perfis, backup) | Leandro | 20 min |
| 2 | S1 (padrão), S8, S7 (aviso), BG3 | back | 30 min |
| 3 | S5 (limite de tentativas) | back | 40 min |
| 4 | S6 (limites do zip) e BG1 | back | 40 min |
| 5 | S9 (cabeçalhos), BG2 e "Criar conta" | front | 45 min |
| 6 | S4 e S10 | decisão do Leandro | — |

Commits separados por repositório, sem Co-Authored-By. O Leandro faz o commit e o push.
