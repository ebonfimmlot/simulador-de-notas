# Simulador Acadêmico Inteligente

Aplicação web local para acompanhar disciplinas, interpretar planos de ensino e simular médias. O primeiro uso previsto é individual, com disciplinas do Canvas LMS da PUCPR. O motor de cálculo e as integrações são módulos independentes para uma futura incorporação ao Átrio.

## Instalação no Windows

Pré-requisitos: Python 3.11 ou superior, Node.js 22 ou superior com npm, Git e PowerShell. Abra a pasta do projeto no VS Code. Execute a partir da raiz:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd --prefix frontend ci
Copy-Item .env.example .env
```

O arquivo `.env` é opcional e pode ficar em branco para a demonstração. Se ele já existir, preserve o arquivo.

### Executar em um endereço

```powershell
npm.cmd --prefix frontend run build
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

Abra [127.0.0.1:8000](http://127.0.0.1:8000/). Mantenha o terminal aberto. Encerre o servidor com Ctrl+C.

### Desenvolvimento com recarga

No primeiro terminal, execute:

```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000 --reload --no-access-log
```

No segundo terminal:

```powershell
npm.cmd --prefix frontend run dev
```

Abra [127.0.0.1:5173](http://127.0.0.1:5173/). O Vite encaminha `/api` para o FastAPI. Em instalações com npm disponível como `npm` apenas, substitua `npm.cmd` por `npm`.

## Demonstração e simuladores

A **Visão geral** abre no modo **Demonstração**, com três disciplinas fictícias: Desenvolvimento Web, Sistemas Ciberfísicos e Lógica Matemática. Selecione uma disciplina e altere as notas pelos campos ou sliders. Os campos aceitam valores como `7,5`. Bônus e recuperações aparecem nos níveis em que a regra os permite. Use **Salvar cenário** para guardar os valores simulados e **Cenários** para carregá-los depois. Uma nota manual funciona como correção local persistente. **Limpar simulação** remove os valores temporários. **Restaurar notas de origem** remove as correções da disciplina atual e limpa a simulação aberta.

Em **Regras e plano**, edite os pesos e critérios no editor JSON e confirme a nova versão. A ação **Restaurar demonstração** em Configurações redefine exemplos, correções, análises e cenários desse modo. A aba **Canvas** do dashboard mostra as disciplinas importadas.

## Configurar Canvas e IA

1. Confirme com a PUCPR qual método de acesso à API é aprovado para este uso. Se a instituição autorizar um token para o teste local, abra **Conta → Configurações → Integrações aprovadas** no Canvas para conferir o status e a validade. A Instructure orienta que aplicações usem métodos de autenticação aprovados. Se a PUCPR exigir OAuth, a integração precisará de autorização e configuração institucional. [Guia da Instructure](https://community.instructure.com/en/kb/articles/662901-how-do-i-manage-api-access-tokens-in-my-user-account)
2. Na aplicação local, abra **Configurações**, informe o endereço HTTPS base da instituição e o token. Salve e use **Testar conexão**. Clique em **Sincronizar Canvas** para importar as disciplinas ativas.
3. Para a interpretação de planos, crie uma chave no portal do provedor escolhido e use o identificador de um modelo habilitado na sua conta com saída JSON. Em **Inteligência artificial**, selecione Gemini ou OpenAI, preencha modelo e chave, salve e teste. O teste de IA faz uma chamada ao provedor.
4. Abra a disciplina e escolha um plano ou comunicado em **Regras e plano**, ou selecione um PDF local. Faça a análise, confira a evidência e os vínculos das avaliações e confirme a regra. O painel de comunicados coloca a versão anterior ao lado da sugestão. A sincronização e a análise deixam as versões confirmadas intactas até a confirmação.

Guarde as credenciais no Gerenciador de Credenciais do Windows pela interface ou use variáveis de ambiente locais. Chaves e tokens aparecem apenas durante a digitação e podem ser removidos na tela de configurações. Para remover definitivamente uma credencial configurada via ambiente, apague também seu valor na origem e reinicie o servidor.

| Variável | Finalidade |
| --- | --- |
| `APP_NAME` | Nome mostrado no aplicativo |
| `CANVAS_URL` | Origem HTTPS da instituição |
| `CANVAS_TOKEN` | Token pessoal de acesso |
| `CANVAS_EXPIRY` | Data opcional no formato `AAAA-MM-DD` |
| `AI_PROVIDER` | `gemini` ou `openai` |
| `AI_KEY` | Chave do provedor |
| `AI_MODEL` | Identificador do modelo |
| `ACADEMIC_DATABASE` | Caminho opcional do SQLite. Padrão `data/academic.db` |

## Estrutura e testes

```text
backend/
  engine.py         Regras declarativas e cálculos com Decimal
  integrations.py   Cliente Canvas e extração de documentos
  ai.py             Adaptadores Gemini e OpenAI e validação de propostas
  storage.py        Modelos SQLAlchemy e sessão SQLite
  main.py           Rotas FastAPI e fluxos de aplicação
  demo.py           Três disciplinas demonstrativas
frontend/           Interface React, TypeScript, Vite e Tailwind CSS
tests/              Testes de cálculos, serviços e rotas com mocks
docs/               Documentação técnica
```

```powershell
.\.venv\Scripts\python.exe -m pytest -q
npm.cmd --prefix frontend run build
```

O SQLite armazena importações, correções, cenários, propostas e versões. Para backup local, encerre o servidor e copie o arquivo do banco. As credenciais do cofre ficam no perfil do Windows. O banco contém informações acadêmicas e deve permanecer privado.

## Limitações e evolução

- A disponibilidade de recursos depende das permissões da conta do Canvas. A consulta de comunicados usa uma janela de 180 dias, e a agenda usa os prazos das avaliações importadas. Datas informadas só em texto precisam de conferência manual.
- A busca por planos usa títulos, módulos e o plano nativo da disciplina. PDFs precisam de texto selecionável e têm limite de 10 MB e 150 páginas. A análise de comunicados é iniciada por documento.
- Os vínculos sugeridos entre o plano e as avaliações do Canvas usam nomes correspondentes. Títulos diferentes ou ambíguos exigem revisão de `canvas_id`. Correções e cenários que dependem de avaliações removidas ou de escalas antigas podem precisar de adaptação após uma mudança estrutural.
- Recuperações suportadas: substituição, maior nota e média entre as duas notas. Políticas fora dessas operações, como descartar as piores notas, ficam indicadas para revisão. A confirmação de requisitos como frequência depende de verificação acadêmica.
- O editor de regras é JSON. Possíveis evoluções incluem edição visual, OCR, calendário completo, descarte declarativo, migrações e OAuth 2.0 com autorização da instituição.
- As integrações podem ser testadas por mock. A disponibilidade dos endpoints e os formatos efetivamente retornados pela PUCPR, o download com permissões de estudante e os modelos habilitados nas contas de IA precisam ser verificados com credenciais locais.

Veja o [motor de cálculo](docs/motor.md) e o [fluxo de integração](docs/integracoes.md).

## GitHub Pages

O guia público está em `docs/index.html`. No repositório publicado, selecione **Settings → Pages → Deploy from a branch**, escolha o branch padrão e a pasta **/docs**. O aplicativo e os testes de conexão rodam no servidor local do Windows. Preencha as credenciais em **Configurações** no aplicativo local.
