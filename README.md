## Busca de ofertas pelo navegador (extensão 0.5.0)

Mercado Livre (login obrigatório), Magalu (desafio anti-robô) e Amazon (página vazia para clientes sem navegador) bloqueiam a busca feita pelo servidor. Com a extensão 0.5.0 instalada, **Descobrir Ofertas** abre a busca da loja numa aba em segundo plano do Chrome, lê os anúncios renderizados (link, título, preço, preço anterior e imagem) e envia em `candidatosNavegador` para `POST /ofertas/descobrir`. O ProjetoIA valida o link e o modelo pesquisado e não consulta a loja pelo servidor. Sem a extensão, o fluxo anterior continua.

Para atualizar: em `chrome://extensions`, clique em **Recarregar** na extensão e aceite as novas permissões (Mercado Livre, Magalu e Amazon). Para o Mercado Livre, deixe o Chrome logado na sua conta.

## Hospedagem no Cloudflare (busca de ofertas)

Ao sair do Railway, confira `GET /ofertas/descobrir/status` (com `X-API-Key`). A resposta lista em `pendencias` o que falta no ambiente novo.

- **Token do Mercado Livre:** o refresh token é de uso único. Em Cloudflare Containers o disco some a cada reinício, e o token da variável de ambiente deixa de renovar. Configure `ML_TOKEN_ENCRYPTION_KEY`, `ML_TOKEN_STORE_R2_BUCKET` (bucket R2 privado), `R2_ENDPOINT`, `R2_ACCESS_KEY_ID` e `R2_SECRET_ACCESS_KEY`, e refaça o login em `/mercadolivre/oauth/autorizar`. Com Cloudflare Tunnel num computador próprio, `ML_TOKEN_STORE_PATH` em disco local continua valendo.
- **`ML_REDIRECT_URI`:** troque o domínio do Railway pelo novo, aqui e no app do Mercado Livre.
- **Índice web:** DuckDuckGo e Bing costumam bloquear IPs de servidor. Copie `BRAVE_SEARCH_API_KEY` e, se usar, `OPENAI_API_KEY` com `OPENAI_WEB_SEARCH=true`.
- **Prazo:** `OFFER_SEARCH_DEADLINE_SECONDS` (padrão 22, 10–60) precisa ficar abaixo de `PRODUTO_IA_OFFERS_TIMEOUT_MS` no backend (padrão 45000).

## Agente e extensão 0.4.0

Nomes técnicos, pesquisa de Produtos com ficha em metadados e captura da página estão no [guia do catálogo técnico](docs/technical-catalog-20261023.md).

## Descobrir Ofertas

O ProjetoIA aceita o nome do produto ou uma pergunta como “Onde comprar uma RTX 4060?”. Para Mercado Livre, Magalu e Amazon, o serviço consulta a loja e usa índices web para achar anúncios individuais quando a busca direta fica sem ofertas confirmadas. A identidade e o preço são conferidos no anúncio. Um resultado do índice ainda sem preço confirmado fica pendente.

Configure `BRAVE_SEARCH_API_KEY` no ambiente do ProjetoIA para habilitar o índice opcional do Brave Search. Ele é consultado quando os índices públicos não encontram títulos compatíveis. Se necessário, a busca web da OpenAI também pode ser usada com `OPENAI_API_KEY` e `OPENAI_WEB_SEARCH=true`.

## Agente e extensão 0.3.0

Operações persistentes, retomada, cancelamento, chaves por dispositivo e métricas de uso estão no [guia de atualização](docs/platform-upgrade-20261021.md). Consulte o guia antes das notas históricas abaixo; a fila precisa de volume persistente.

## v14.22.0 — descoberta ampliada e continuação após cadastro

A descoberta consulta as fontes de apoio mesmo quando o primeiro catálogo preenche o lote e intercala os candidatos das fontes antes de limitar a lista. As GPUs de referência do TechPowerUp também participam da descoberta, além de enriquecer placas do PC-Kombo.

`POST /descobrir-hardwares` aceita até 100 itens por página e `hardwaresCadastrados` (`nome`, `marca`, `modelo`). Os modelos conhecidos são excluídos antes da paginação e do detalhamento. Após cadastrar um lote, reinicie a busca na página 1 para consultar o conjunto atualizado de candidatos novos. O backend ainda valida duplicidade por MPN/GTIN no cadastro.

O teto de coleta passou de 200 para 2.000 candidatos por consulta (`DISCOVERY_MAX_CANDIDATES`, opcional, 300–10.000). O Pangoly pode percorrer até 20 páginas (`DISCOVERY_MAX_CATALOG_PAGES`, 4–100), encerrando quando a listagem acaba ou se repete. Marca e `consulta` permitem procurar um modelo/família fora da janela da busca geral. Os limites não garantem um catálogo mundial completo: fontes bloqueadas, orçamento e teto são informados por `buscaParcial`, `fontesConsultadas` e `limiteBuscaAtingido`.

As fontes dividem o orçamento de coleta. Fallback cloud não inicia quando o tempo disponível é inferior ao necessário para inicializar o navegador. O enriquecimento e suas regras de evidência permanecem no fluxo existente.

Publique ProjetoIA, backend e frontend, nessa ordem. Não há migração de banco. As duas raízes do ProjetoIA incluem a alteração, com o catálogo de ventoinhas do Pangoly também sincronizado na segunda raiz.

## v14.21.2 — coleta de páginas nos quatro fluxos

- **Extensão:** os cadastros de novos itens, nas rotas v1 e v2, ativam `detalharPagina`. A captura local e o caminho comercial de itens já existentes continuam sendo aproveitados.
- **Chat:** o backend deve enviar a mesma opção em `/admin/chatbot/analisar-cadastro`, tanto para Produto quanto Hardware. A confirmação do cadastro permanece no fluxo existente.
- **Descobrir Ofertas:** a pesquisa inicial usa a API da Shopee; ao analisar/cadastrar um resultado, o importador já solicita a coleta detalhada.
- **Descobrir Hardwares:** o detalhamento dos candidatos ativa a coleta complementar nos provedores técnicos. Reaproveita o HTML recebido, completa descrição/imagem/ficha quando há lacunas e mantém a identidade da fonte. Os campos coletados em páginas adicionais conservam sua URL de evidência.

Na busca de Hardwares em lote, a coleta complementar usa apenas o tempo restante de um orçamento contado desde o início da leitura primária: duas vezes `DISCOVERY_DETAIL_SOURCE_TIMEOUT_SECONDS`, limitado a 12s (8s por padrão). A leitura primária conserva seus timeouts existentes; esse orçamento limita as tentativas adicionais. A coleta complementar também respeita o tempo restante da busca e desliga o Chromium local no lote. No detalhe individual, respeita `noBrowser` e `PAGE_COLLECTION_BUDGET_SECONDS`. PDFs e APIs estruturadas mantêm seus parsers; nenhum preço ou oferta entra no cadastro de Hardware. O cache diferencia o orçamento do lote e do detalhe.

Publique ProjetoIA e backend para completar a extensão/chat. Não há migração de banco ou mudança obrigatória no pacote da extensão. A lógica de coleta por link segue abaixo.

## v14.21.1 — scraping e crawling limitado por link

`POST /analisar` aceita `detalharPagina: true`. Na importação administrativa, o backend ativa essa opção para ler descrição, imagem, identificadores e ficha técnica em JSON-LD, microdados e HTML visível. Se a ficha estiver incompleta, o Chromium tenta renderizar o conteúdo dinâmico e abrir abas de descrição/especificações.

A coleta pode seguir até duas páginas extras de detalhes na mesma origem, em um único nível, respeitando `robots.txt` e confirmando o produto por canonical, identificadores ou título. Páginas de busca, recomendações e checkout são excluídas. Na Shopee, preço e link afiliado continuam vindo da API oficial; a página só complementa os dados do produto. Bloqueios não viram nome/descrição e preservam o resultado parcial para revisão ou captura local.

Configuração opcional: `PAGE_COLLECTION_BUDGET_SECONDS=30` (5–45 segundos), `PAGE_CRAWL_MAX_EXTRA_PAGES=2` (0–3). O HTML é limitado a 2 MiB por resposta; há até cinco saltos de redirecionamento, validação de endereço público a cada salto e cache de cinco minutos. O orçamento de coleta limita as tentativas de HTTP/navegação; DNS e inicialização do navegador dependem do ambiente. `noBrowser: true` desliga a renderização. A consulta comercial padrão continua sem o crawling complementar. Nenhuma nova chave de API é necessária para o coletor local; o Chromium deve estar instalado, como nos Dockerfiles existentes.

Publique primeiro o ProjetoIA e depois o backend. As fontes da raiz e de `produto_IA` incluem a mesma implementação. O frontend aproveita o contrato existente de prévia/preenchimento.

## Atualização v14.20.15 SAFE

- Consulta comercial de preço (`/analisar` com `categoria=null` e `enrich=false`) não chama mais Gemini.
- Gemini técnico continua automático na descoberta e em link de Hardware com categoria explícita, ou quando `enrich=true`.
- Scrapers e lógica de preço não foram alterados.

# v14.20.10 — booleanos desconhecidos não saem como null

- PROCESSADOR: booleanos sem informação confirmada são omitidos do payload final em vez de enviados como `null`.
- Campos protegidos: `possuiVideoIntegrado`, `suportaEcc`, `coolerIncluso`, `multiplicadorDesbloqueado` e `suporteOverclock`.
- Valores confirmados `true` e `false` continuam sendo enviados normalmente.
- Mantém a regra da v14.20.9: `tiposMemoriaSuportados` sempre existe como array; quando não informado, envia `[]`.
- Objetivo: evitar `PrismaClientValidationError: Argument coolerIncluso must not be null` e equivalentes, sem inventar dados técnicos.

# v14.20.9 — tiposMemoriaSuportados vazio como []

- PROCESSADOR e PLACA_MAE sempre serializam `tiposMemoriaSuportados` como array.
- Quando a IA não confirmar DDR3/DDR4/DDR5, envia `[]` ("não informado").
- Nunca envia `null`, string simples, array composto ou frequência sem normalizar.
- Exemplos: `"DDR5" -> ["DDR5"]`, `["DDR4/DDR5"] -> ["DDR4", "DDR5"]`, `["DDR5-5600"] -> ["DDR5"]`.
- Hardware não é bloqueado apenas porque o tipo de memória ficou `[]`, conforme o backend atualizado.

# v14.20.7 — campo obrigatório tiposMemoriaSuportados

- PROCESSADOR e PLACA_MAE: `tiposMemoriaSuportados` só sai no payload HTTP como array não vazio de `DDR3`, `DDR4` e/ou `DDR5`.
- Normaliza `DDR4`, `ddr4`, `Ddr4`, `DDR 4`, `DDR4/DDR5`, `DDR4 + DDR5` e `DDR5-5600`.
- Se o dado obrigatório não puder ser confirmado, o candidato é removido da resposta HTTP de descoberta em vez de enviar `null`/`[]` ao backend.
- Processadores passam a priorizar CPU-Monkey, CPU-World e WikiChip e podem tentar até 5 fontes dentro do mesmo orçamento quando o tipo de memória estiver ausente.
- O resumo do PC-Kombo agora também captura DDR e a frequência máxima de memória quando presentes no card do processador.

## v14.20.6 - normalização ampla e fichas técnicas

- Normaliza variações de enum, unidade, booleano e data antes do DTO.
- Reforça parser de placa-mãe, GPU, armazenamento, fonte e gabinete.
- Fichas abaixo de 65% podem tentar uma terceira fonte dentro do mesmo orçamento global.
- 291 testes passam na raiz e em `produto_IA`.

## v14.20.4 - fichas mais ricas + payload compatível com DTO

- Reforça RAM, placa de vídeo e placa-mãe sem regredir o processador.
- RAM: melhora formato, capacidade por módulo, quantidade de módulos, frequência, CL e flags técnicas quando confirmadas.
- GPU: mescla o catálogo do PC-Kombo com referência do TechPowerUp para completar campos sem fazer uma busca externa por item.
- Placa-mãe: melhora leitura de memória, SATA, M.2, PCIe e saídas de vídeo.
- `camposAindaAusentes` acompanha todas as lacunas reais da ficha.
- Nova barreira final de normalização para o DTO do CriaByte: enums, datas, booleanos, números e listas são enviados no formato aceito pelo backend.
- `tiposMemoriaSuportados` nunca envia `DDR4/DDR5` como um único enum; vira `['DDR4', 'DDR5']`.
- `dataLancamento` só é enviada quando houver data completa confiável em ISO 8601; ano/mês isolado ou data ambígua vira `null`.
- Valores técnicos ambíguos/inválidos viram campo ausente em vez de causar erro 400 no cadastro.
- A mesma normalização também protege o fluxo por URL (Magalu/Mercado Livre).
- Health: `14.20.4-railway`.

## v14.20.3 - correção das 9 categorias de Hardware

- Corrige e amplia a extração técnica em `PROCESSADOR`, `PLACA_MAE`, `MEMORIA_RAM`, `PLACA_VIDEO`, `ARMAZENAMENTO`, `FONTE`, `GABINETE`, `COOLER` e `VENTOINHA`.
- RAM passa a interpretar capacidade total, quantidade do kit e capacidade por módulo em formatos reais do PC-Kombo, além de DDR, frequência, CL, tensão, ECC, registrada, XMP/EXPO e RGB quando informados.
- GPU passa a priorizar placas reais do catálogo PC-Kombo e usar o catálogo do TechPowerUp como fonte técnica; os dados da própria linha do catálogo já alimentam GPU/chip, VRAM, tipo de memória, barramento, PCIe e clock sem abrir cada ficha individual.
- GPU também reconhece melhor arquiteturas, TDP/TGP, fonte recomendada, dimensões, slots, conectores e saídas HDMI/DisplayPort.
- Placa-mãe, SSD/HDD, fonte, gabinete, cooler e ventoinha ganharam parsers de catálogo mais completos para aproveitar os dados disponíveis antes do enriquecimento externo.
- A reconciliação entre nome do catálogo e página de detalhe ficou mais tolerante a sufixos técnicos (`Specs`, kit, capacidade/frequência), sem aceitar identidade fraca ou inventar campos.
- `fontes` mostra apenas fontes realmente aproveitadas; falhas permanecem em `fontesDetalhadas` para diagnóstico.
- Mantém os limites rápidos da v14.20.2 e evita Surfsky quando o HTTP/catálogo já entregou informação útil.
- Health: `14.20.3-railway`.

## v14.20.2 - ficha completa + busca mais rápida

- A descoberta devolve **todos os campos técnicos previstos no schema da categoria**; o que não foi confirmado fica `null`.
- `camposAusentes`, `camposObrigatoriosAusentes` e `camposEssenciaisAusentes` são recalculados a partir do schema completo.
- `fontes` volta em formato simples para o frontend (`["PC-Kombo", "CPU-Monkey"]`) e `fontesDetalhadas` mantém diagnóstico/URL.
- Enriquecimento em lote ficou seletivo: evita consultar novamente a própria fonte do candidato e prioriza as fontes mais úteis por categoria.
- Meta padrão da busca em lote: 82% de cobertura **sem faltar campos essenciais**; a ficha individual continua podendo tentar 100%.
- Timeout global padrão reduzido para 45s; detalhe por candidato 4s; enriquecimento 6s; máximo 2 fontes extras; 8 workers.
- Nenhum campo é inventado: campos não confirmados permanecem `null` e aparecem em `camposAusentes`.
- Health: `14.20.2-railway`.


## v14.20.1 - hotfix da descoberta

- Mantém `detalhar=true` e `enriquecer=true` por padrão.
- Corrige a regressão da v14.20 que detalhava os candidatos em sequência.
- Detalha vários candidatos em paralelo com concorrência limitada (`DISCOVERY_DETAIL_WORKERS`).
- Aplica orçamento global (`DISCOVERY_TOTAL_TIMEOUT_SECONDS`) para a página não ficar aguardando indefinidamente.
- Em descoberta em lote, Surfsky por candidato fica desligado por padrão (`DISCOVERY_BULK_BROWSER_FALLBACK=false`); o detalhe individual continua podendo usar fallback cloud.
- Mantém consulta às fontes técnicas HTTP e enriquecimento durante a descoberta.

## Atualização v14.20

- Descoberta de Hardwares passa a priorizar **qualidade da ficha técnica**, não apenas velocidade.
- `POST /descobrir-hardwares` usa `detalhar=true` e `enriquecer=true` por padrão.
- Memória RAM passa a usar o catálogo real `pc-kombo.com/us/components/ram` e `/us/product/ram/`.
- Cobertura técnica agora é ponderada por categoria; campos essenciais têm peso maior.
- Status: `PRONTO` a partir de 80% sem lacunas essenciais/conflitos, `PRECISA_REVISAO` entre 55% e 79% ou quando faltar campo essencial, e `FICHA_INCOMPLETA` abaixo de 55%.
- O retorno informa `fonte`, `fonteCatalogo`, `origem` e `urlOrigem` quando a origem é conhecida.
- Cooler inclui `fluxoArCfm` no contrato técnico.
- Os limites de consulta da descoberta ficaram mais generosos e configuráveis para permitir consultar mais fontes antes de devolver a ficha.
- Busca individual Magalu/Mercado Livre e fallbacks existentes permanecem preservados.
- Health: `14.20.1-railway`.

## Atualização v14.17

- Descoberta de Hardware corrigida para usar **catálogos reais por fonte**, em vez de tratar todos os sites como busca genérica.
- PROCESSADOR agora prioriza **PC-Kombo -> CPU-Monkey**, mantendo CPU-World e WikiChip para confirmação/enriquecimento.
- CPU-Monkey usa páginas de família/grupo; buscas como Core i5-9500 podem usar o grupo Intel Core i 9000.
- PC-Kombo usa catálogos diretos de CPU, GPU, placa-mãe, SSD, fonte, gabinete e cooler, e páginas individuais para Producer/MPN/EAN/especificações.
- TechPowerUp continua como catálogo especializado principal para GPU.
- Geizhals, WikiChip, CPU-World e fabricante oficial permanecem como fontes de apoio/confirmação conforme a categoria.
- Busca genérica deixa de ser fonte primária quando existe catálogo técnico conhecido.
- Health: `14.17-railway`.

## Atualização v14.16

- Novo modo **Descoberta de Hardwares** para popular o catálogo técnico do CriaByte sem depender de uma URL de marketplace por item.
- `POST /descobrir-hardwares` descobre vários candidatos por categoria, normaliza ficha técnica e devolve `chaveComparacao` para o backend ocultar o que já está cadastrado.
- `POST /descobrir-hardwares/detalhar` detalha um candidato individual.
- `GET /descobrir-hardwares/fontes` informa categorias/fontes suportadas.
- O fluxo é somente Hardware: **não coleta preço, não cria Produto e não cria Oferta**.
- Fontes iniciais: CPU-Monkey, CPU-World, WikiChip, TechPowerUp, PC-Kombo, Geizhals e fabricante oficial quando aplicável.
- Busca limitada/paginada, com orçamento de tempo para não travar a Railway.
- Health: `14.16-railway`.

## Atualização v14.15

- Regra obrigatória de enriquecimento restaurada: se **qualquer campo técnico esperado** estiver ausente e a identidade for forte, a IA tenta completar nas fontes técnicas.
- O enriquecimento automático não depende mais de um percentual mínimo de cobertura para decidir se deve rodar.
- Proteção contra fila travada permanece: orçamento global de tempo, até 4 fontes no automático, timeout curto por fonte e parada assim que as lacunas forem resolvidas.
- Fabricante oficial pode usar Surfsky como fallback no enriquecimento automático quando HTTP/buscadores bloquearem a Railway.
- Fontes especializadas continuam em HTTP no modo automático para controlar custo e latência; `enrich=true` mantém modo completo.
- Health: `14.15-railway`.

## Atualização v14.14

- Magalu prioriza Surfsky logo após a tentativa HTTP original.
- Mercado Livre sem token prioriza Surfsky antes da API pública.
- Enriquecimento automático agora é limitado e não bloqueia a fila com várias sessões cloud.
- Health: `14.14-railway`.

## Atualização v14.13

O Mercado Livre ganhou um fluxo de coleta dedicado para páginas renderizadas. A IA não encerra mais a coleta só porque a API oficial respondeu parcialmente: se faltarem preço, imagem, identidade ou ficha técnica, o Surfsky abre a mesma PDP, expande características/descrição e complementa os campos ausentes. O parser entende `andes-money-amount`, tabelas/linhas `ui-*-specs`, links curtos `meli.la` e preserva os dados da API como fonte prioritária quando existirem.

## Atualização v14.12

O enriquecimento técnico agora entra automaticamente quando Magalu/Mercado Livre deixam lacunas na ficha. A rotina usa fabricante oficial e fontes técnicas secundárias (CPU-World, CPU-Monkey, WikiChip, TechPowerUp, PC-Kombo e Geizhals), preserva proveniência e conflitos, e ganhou padrões em inglês para páginas como Intel ARK. `ENRICHMENT_AUTO=false` não bloqueia mais esse fallback obrigatório por lacunas; use `ENRICHMENT_DISABLE=true` somente se quiser desligá-lo por completo.

## Atualização v14.10

A v14.10 mantém o Surfsky como fallback cloud e corrige os detalhes encontrados no primeiro teste real bem-sucedido: GPU exata em vez de família genérica, remoção de variante falsa de galeria, falso positivo de ventoinha em GPU e metadados de versão para o backend usar sem hardcode.

# Produto IA — CriaByte (Python)

## Atualização v14.9

A v14.9 usa **Surfsky** como fallback cloud principal para páginas Magalu/Magazine Você que bloqueiam a Railway. A Produto IA cria um perfil one-time via `POST /profiles/one_time`, conecta o Playwright ao `ws_url` retornado e abre a página dentro do Chromium remoto. As variáveis são `SURFSKY_TOKEN`, `SURFSKY_API_URL` e `SURFSKY_PROXY_COUNTRY`. O token fica somente no ambiente da Railway e nunca é retornado pela API.

O Browserless permanece apenas como compatibilidade legada quando suas variáveis antigas ainda existirem.


## Atualização v14.6

A v14.6 adiciona fallback de coleta para ambientes de nuvem: detecta páginas de verificação do Magalu/Magazine Você, tenta Chromium/Playwright e, quando aplicável, a página pública equivalente do Magazine Luiza. Se todos os caminhos estiverem bloqueados, retorna erro estruturado sem inventar dados de produto. O cache de Magalu foi versionado para descartar capturas inválidas antigas.

A v14.2 reforça a normalização do Magalu com casos reais de PC montado, CPU, GPU e placa-mãe: PC Gamer completo tem prioridade sobre componentes internos, marca confirmada no título vence atributo genérico conflitante, GPU separa modelo comercial de MPN e nomes comerciais com espaços não são promovidos a MPN automaticamente.


Coletor de URLs de produtos alinhado ao frontend e ao backend do CriaByte.

Princípios:
- Hardware técnico separado de Oferta/preço.
- Não inventar especificações. Campo sem fonte confirmada fica ausente. A v14 pode complementar lacunas com fonte externa validada, mantendo a origem do dado.
- Imagem é armazenada apenas como URL; o coletor não baixa a imagem.
- Mercado Livre usa API oficial como fonte principal.
- Outras lojas usam JSON-LD/ficha técnica e, se necessário, um único fallback de navegador.
- Cadastro/análise continua com uma URL individual por execução. O recálculo de preços possui um modo em lote separado, sequencial e restrito a Oferta/preço/disponibilidade.

## Categorias cobertas

### Componentes técnicos
`PROCESSADOR`, `PLACA_MAE`, `MEMORIA_RAM`, `PLACA_VIDEO`, `ARMAZENAMENTO`, `FONTE`, `GABINETE`, `COOLER`, `VENTOINHA`.

### Loja / periféricos / setup
`MONITOR`, `MOUSE`, `TECLADO`, `HEADSET`, `FONE`, `MICROFONE`, `WEBCAM`, `CONTROLE`, `MOUSEPAD`, `CADEIRA`, `MESA`, `SUPORTE_MONITOR`, `ILUMINACAO`, `ORGANIZADOR_CABOS`, `ACESSORIO`.

### Especiais
`NOTEBOOK`, `CELULAR`, `PC_MONTADO`.

O arquivo `config/criabyte_categories.json` lista o contrato de campos por categoria.

## Instalação no Codespaces

```bash
cd /workspaces/ProjetoIA/produto_IA
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m playwright install --with-deps chromium
```

## Uso

```bash
python -m src.main "URL_DO_PRODUTO"
```

Sem fallback de navegador:

```bash
python -m src.main "URL_DO_PRODUTO" --no-browser
```

Forçando uma categoria quando você já sabe o destino:

```bash
python -m src.main "URL_DO_PRODUTO" PLACA_MAE --no-browser
python -m src.main "URL_DO_PRODUTO" NOTEBOOK --no-browser
```

## Ritmo de coleta

Os padrões já são conservadores:

```text
REQUEST_MIN_DELAY_SECONDS=1.25
REQUEST_JITTER_SECONDS=0.45
ML_MIN_DELAY_SECONDS=1.0
ML_JITTER_SECONDS=0.35
BROWSER_MIN_DELAY_SECONDS=1.8
BROWSER_JITTER_SECONDS=0.6
HTTP_MAX_RETRIES=2
```

O Mercado Livre também usa cache curto. Produtos técnicos podem ficar em cache por mais tempo; preço/ofertas têm cache curto.

Se `/items/{id}` estiver proibido para a aplicação, o coletor não insiste por padrão em `/sale_price` e `/prices`; ele segue para o catálogo e `/products/{id}/items`. Para testar esses endpoints manualmente:

```text
ML_TRY_RESTRICTED_PRICE_ENDPOINTS=true
```

## Mercado Livre OAuth

Descobrir callback do Codespaces:

```bash
python -m src.auth.mercadolivre_oauth codespace-uri
```

No `.env`:

```text
ML_CLIENT_ID=...
ML_CLIENT_SECRET=SEU_ML_CLIENT_SECRET
ML_REDIRECT_URI=https://...-8765.app.github.dev/callback
ML_USE_PKCE=false
```

Iniciar callback:

```bash
python -m src.auth.ml_callback_server
```

Em outro terminal:

```bash
python -m src.auth.mercadolivre_oauth auth-url
```

Confirmar autenticação:

```bash
python -m src.auth.mercadolivre_oauth whoami
```

Nunca versione `.env`, Client Secret, Access Token ou Refresh Token.

## Testes

```bash
pip install -r requirements-dev.txt
PYTHONPATH=. pytest -q
```

## Magalu bloqueado no Codespaces — captura pelo navegador local

Se o Magalu retornar `403` no Codespaces, não tente contornar o bloqueio. Faça a
captura pelo Chrome do seu próprio computador:

```bash
python -m src.local_browser_capture "URL_DO_MAGALU" --output magalu_capture.json
```

Quando a página carregar, pressione ENTER no terminal. Depois envie o arquivo
`magalu_capture.json` para o Codespaces e processe:

```bash
python -m src.main "URL_DO_MAGALU" --local-capture magalu_capture.json
```

O arquivo guarda HTML/texto/URL/título da página, sem cookies ou senhas. Veja
`CAPTURA_LOCAL_MAGALU.txt` para o passo a passo no Windows.

## v8 — Magalu: GPU, placa-mãe e RAM

A v8 foi validada com capturas reais do Magazine Você/Magalu para placa de vídeo, placa-mãe e memória RAM. O coletor prioriza códigos de fabricante explícitos, extrai mais campos técnicos por categoria e mantém a regra conservadora: campos ausentes não são inventados. Dados de vendedor, entrega, frete e pagamento não entram no resultado de produto.

## v9 — Magalu: armazenamento, fonte, gabinete, coolers, notebook e monitor

A v9 é cumulativa e inclui as correções das v7/v8. Foi validada com capturas reais do Magazine Você/Magalu para SSD, fonte, gabinete, air cooler, water cooler, notebook e monitor. O parser passou a interpretar mais campos do contrato do backend sem completar lacunas por conhecimento externo. Em particular, não transforma versão HDMI 2.1 em contagem de portas, não usa dimensões ambíguas como medidas técnicas e mantém ausentes os campos que a página não informa.

Para uma captura local:

```bash
python -m src.main "URL_DO_PRODUTO" --local-capture arquivo.json
```

O resultado continua focado no produto: vendedor, entrega, frete e pagamento ficam fora do payload coletado.


## v10 — Magalu: 10 testes reais adicionais

A v10 é cumulativa e inclui as versões v7, v8 e v9. Foi validada com dez novas capturas reais: fonte modular, teclado, RAM DDR5 2x16 GB, ventoinha, GPU moderna, headset, mouse, notebook gamer, microfone e placa-mãe Intel.

Além de ampliar os extratores por categoria, a v10 corrige ambiguidades observadas nas páginas reais, como `HDMI 2.1` sendo confundido com quantidade de portas e a serialização do Magalu `DisplayPort 2.1: 3 x HDMI | 2.1: 1x`. A ficha técnica explícita continua tendo prioridade sobre texto promocional conflitante, e campos sem evidência permanecem ausentes.

Validação: 45 testes automatizados aprovados e 10 capturas reais processadas ponta a ponta.

## v11 — Magalu: variações e casos-limite reais

A v11 é cumulativa e substitui as versões anteriores. Foi validada com 13 capturas reais adicionais: fonte não modular, fonte semi-modular, gabinete Mid Tower ATX, monitor OLED, monitor ultrawide, HD SATA 3.5", SSD SATA 2.5", SSD NVMe PCIe 5.0, Intel LGA1700, Intel LGA1851, Ryzen sem vídeo integrado, mouse Bluetooth/USB sem fio e teclado Bluetooth sem fio.

Correções principais da v11:
- `FCLGA1700` é normalizado para `LGA1700` sem alterar sockets AMD.
- HD SATA 3.5" não é confundido com SAS e capacidade em TB é convertida corretamente para GB.
- SSD PCIe 5.0 extrai geração, pistas e velocidades com números contendo separador de milhar.
- `80 Plus Gold` não é tratado como eficiência de 80%; eficiência só entra quando há porcentagem explícita.
- Fontes semi-modulares reconhecem conectores descritos no formato detalhado do Magalu.
- Gabinetes com dimensões `L x W x H` rotuladas são convertidos corretamente para profundidade/largura/altura e preservam compatibilidade ATX/M-ATX/ITX.
- Mouse Bluetooth com receptor USB não é marcado como mouse cabeado.
- Teclado Bluetooth é reconhecido como wireless; `Compacto` é tratado como tamanho, não como tecnologia de switch.
- `S Vídeo` / `S Cooler` em títulos de processadores é interpretado como ausência explícita, sem adivinhar.
- Marca rotulada da ficha prevalece sobre metadados genéricos; MPN continua separado do modelo comercial quando a própria página fornece evidência.

A captura Intel LGA1851 usada no teste não informa explicitamente os tipos de memória suportados. Esse campo permanece ausente por design, em vez de ser preenchido por conhecimento externo.

Validação: 59 testes automatizados aprovados e 13 capturas reais adicionais processadas ponta a ponta.

## v12 — Magalu: robustez de produção

A v12 é cumulativa e substitui a v11. O foco desta versão não é ampliar o número de categorias, e sim tornar a coleta individual do Magazine Você/Magalu mais segura para uso real antes da integração com o banco do CriaByte.

Ajustes principais:
- rejeita URL de busca/listagem que não seja página individual de produto;
- retorna erro controlado para HTTP 404/410;
- detecta captura local incompleta antes de tentar normalizar dados;
- melhora a separação entre preço Pix, preço normal, preço anterior e parcelamento;
- mantém `precoAnterior` vazio quando não existe promoção explícita;
- detecta indisponibilidade sem inventar preço;
- valida GTIN/EAN pelo dígito verificador GS1 e também procura o código na ficha técnica;
- não transforma SKU/código Magalu em MPN;
- captura variantes explicitamente selecionadas no HTML quando disponíveis;
- sinaliza kits/combos e componentes/quantidade detectáveis sem inventar composição;
- mantém a categoria baseada no produto real, não na categoria comercial da loja;
- quando o título é ambíguo, usa ficha técnica/atributos como fallback de classificação;
- produto fora das categorias do CriaByte recebe erro controlado e não vira Hardware;
- gera chaves de comparação por GTIN, `marca + MPN` e `marca + modelo` para preparar futura deduplicação no banco.

O fluxo continua sendo de **uma URL por execução**. Não foi adicionado processamento em lote.

Validação desta versão: **74 testes automatizados aprovados** (59 anteriores + 15 novos testes de robustez da v12).


## v13 — enriquecimento técnico + recálculo de preços em lote

A v13 é cumulativa e substitui a v12. O fluxo principal de cadastro continua sendo **um produto por vez**. Foram adicionados dois recursos separados:

### 1. Enriquecimento técnico opcional

Quando a loja não traz uma especificação e a identidade do produto está confirmada por `GTIN`, `marca + MPN` ou `marca + modelo` forte, a ferramenta pode consultar outras fontes. A ordem é:

1. site oficial do fabricante;
2. TechPowerUp (GPU);
3. PC-Kombo;
4. Geizhals.

Uso:

```bash
python -m src.main "URL_DO_PRODUTO" --enrich
```

O enriquecimento **só preenche campos ausentes**. Se outra fonte discordar de um valor já coletado, a v13 mantém o valor principal e registra o conflito em `enriquecimentoTecnico.conflitos` para revisão. Cada campo complementado registra sua fonte/URL em `origemPorCampo`.

A descoberta externa é conservadora: uma página candidata precisa conter o identificador forte do produto. A ferramenta não tenta contornar 403, CAPTCHA ou outros bloqueios.

Para ativar enriquecimento automaticamente no fluxo individual:

```text
ENRICHMENT_AUTO=true
```

### 2. Recalcular preços em lote

Este modo existe para o botão de manutenção de preços do CriaByte. Ele recebe vários links, mas processa **uma URL por vez**, sem paralelismo e sem alterar ficha técnica. O resultado contém apenas as mudanças de preço/disponibilidade que precisam ser aplicadas às Ofertas.

Aceita JSON, CSV ou TXT:

```bash
python -m src.main --batch-prices ofertas.json
python -m src.main --batch-prices ofertas.csv --batch-output resultado.json
python -m src.main --batch-prices links.txt --batch-output resultado.json
```

Formato recomendado vindo do CriaByte:

```json
{
  "ofertas": [
    {
      "produtoId": "...",
      "ofertaId": "...",
      "nome": "AMD Ryzen 7 7800X3D",
      "url": "https://...",
      "precoAtual": 2199.90,
      "disponivelAtual": true
    }
  ]
}
```

Saída resumida:

```json
{
  "resumo": {
    "total": 10,
    "atualizar": 3,
    "semAlteracao": 6,
    "erros": 1
  },
  "atualizacoes": []
}
```

O módulo de lote prepara as alterações para o CriaByte, mas **não grava diretamente no banco por conta própria**. A aplicação das alterações deve continuar sendo feita pelo backend do CriaByte/botão `Recalcular preços`, usando a lista `atualizacoes`. Assim a Produto IA não precisa conhecer nem guardar credenciais administrativas do banco.

Validação desta versão: **91 testes automatizados aprovados** (74 anteriores + 17 novos testes da v13).

## v14 — integração com o banco real do CriaByte

A v14 é cumulativa e substitui a v13. Ela foi alinhada aos contratos reais do backend enviado em 26/08/2026.

O cadastro principal continua sendo **1 produto/URL por vez**. A diferença é que agora a análise pode consultar o CriaByte antes de sugerir criação ou alteração.

### Fluxo individual v14

```text
URL
 ↓
Magalu / Mercado Livre
 ↓
normalização
 ↓
enriquecimento técnico opcional
 ↓
consulta ao CriaByte
 ↓
Hardware existe?
Produto existe?
Oferta existe?
 ↓
plano de ações seguro
```

Uso:

```bash
python -m src.main "URL_DO_PRODUTO" --enrich --criabyte-plan
```

Salvar o resultado:

```bash
python -m src.main "URL_DO_PRODUTO" --enrich --criabyte-plan --criabyte-output analise_criabyte.json
```

A v14 **não aplica alterações automaticamente**. Ela consulta as rotas administrativas e gera `integracaoCriaByte.acoesSugeridas` no formato esperado pelo backend. Isso permite integrar o mesmo planejamento ao backend e ao frontend depois, sem risco de a ferramenta alterar produção durante o desenvolvimento.

### Identificação de registro existente

Prioridade conservadora:

1. GTIN/EAN exato + marca compatível;
2. MPN exato + marca compatível;
3. marca + modelo exatos;
4. nome muito semelhante + mesma marca é apenas candidato para revisão, nunca match automático.

**Marca diferente não é tratada como o mesmo Produto apenas porque o nome/modelo se parece.**

Se GTIN ou MPN coincidirem mas a marca for diferente, a v14 registra conflito de identidade e bloqueia criação/alteração automática.

### Preenchimento de campos vazios

Quando Hardware ou Produto já existe:

- `null`, string vazia e lista vazia podem ser preenchidos;
- valor já preenchido é preservado;
- valor diferente vira conflito para revisão;
- `false` e `0` são valores válidos e não são tratados como vazios;
- IDs internos e campos do Prisma nunca entram no PATCH.

Para especificações técnicas do Hardware, a v14 monta um **objeto mesclado completo** antes de sugerir o PATCH. Isso é necessário porque os DTOs do backend possuem campos obrigatórios em várias categorias. A ferramenta não envia um fragmento inválido que apagaria ou deixaria de validar a especificação atual.

### Separação Hardware / Produto / Oferta

A v14 mantém a regra rígida:

```text
Hardware = dados técnicos
Produto  = identidade comercial
Oferta   = preço + disponibilidade + URL/parceiro
```

`preco` e `precoAnterior` nunca são enviados em payload de Hardware ou Produto.

Para novo Hardware técnico, a ordem sugerida é:

```text
POST /hardwares
POST /admin/produtos/de-hardware/{hardwareIdCriado}
POST /admin/ofertas
```

Para produto genérico/periférico:

```text
POST /admin/produtos
POST /admin/ofertas
```

A categoria comercial é resolvida pelo `slug` real retornado por `/admin/categorias-produto`, em vez de inventar `categoriaId`.

### Oferta existente

A v14 compara Produto + Parceiro + URL original normalizada. Se a Oferta existe:

```text
PATCH /admin/ofertas/:id
```

O payload usa o contrato real `AtualizarOfertaDto`:

```json
{
  "preco": 1999.90,
  "status": "ATIVA"
}
```

Quando apenas o preço muda, a Produto IA envia somente `preco`. O backend atual já transforma o preço salvo anterior em `precoAnterior` e cria o histórico.

Quando a página confirma indisponibilidade, a atualização usa:

```json
{
  "status": "INDISPONIVEL"
}
```

### Recalcular preços em lote — alinhado ao backend

O modo `--batch-prices` continua processando vários links **sequencialmente e um por vez**, mas agora cada alteração inclui também:

```json
{
  "rotaBackend": "/admin/ofertas/123",
  "metodoBackend": "PATCH",
  "payloadBackend": {
    "preco": 899.90,
    "status": "ATIVA"
  }
}
```

A v14 aceita Oferta que tenha somente `urlOriginal`. `urlAfiliada` é fallback e não é requisito do módulo Python.

**Atenção para a futura integração do backend:** no backend analisado, o método `verificarPrecosOfertas` ainda filtra o lote por `urlAfiliada != null`. Quando a Produto IA for incorporada ao backend, esse filtro deve ser ajustado para permitir Oferta com `urlOriginal`, mantendo `urlAfiliada` apenas como fallback de consulta.

### Limitações tratadas explicitamente

- Nova Oferta indisponível não é criada silenciosamente como `ATIVA`, porque a rota de criação atual fixa o status inicial como `ATIVA`; o plano sinaliza esse caso.
- Hardware e Produto existentes, mas sem vínculo entre si, são sinalizados para revisão em vez de criar duplicidade.
- Notebook e PC Montado continuam exigindo as rotas especializadas do backend.
- `FONE` não envia `especificacaoHeadset`: o backend atual aceita essa tabela específica somente para a categoria `headsets`.

### Validação v14

**104 testes automatizados aprovados.**

A v14 continua incluindo todos os recursos da v11, v12 e v13. Para atualizar o projeto, use diretamente a versão mais nova; não é necessário aplicar as versões anteriores em sequência.

## v14.6 - fallback de captura local

Quando a coleta cloud do Magalu retornar `MAGALU_COLETA_BLOQUEADA`, o serviço
pode receber uma captura feita no Chrome do ADMIN via `POST /analisar-captura`.
A captura local resolve apenas o acesso à página; toda a normalização continua
centralizada na Produto IA da Railway.


## v14.11
Mercado Livre passa a usar Surfsky como fallback cloud antes do navegador genérico da Railway.

## v14.17 - descoberta por catálogo das fontes técnicas

A descoberta de Hardwares não depende mais de tratar todas as fontes como busca
genérica. PC-Kombo, CPU-Monkey e TechPowerUp usam seus catálogos públicos
conhecidos. CPU-World, WikiChip, Geizhals e fabricante oficial permanecem como
fontes de confirmação/enriquecimento. Isso evita o caso em que uma busca de 50
processadores encontrava apenas poucos links inválidos.

## v14.18 - adaptadores por fonte + Open Icecat

A descoberta agora trata PC-Kombo, CPU-Monkey e TechPowerUp com fluxo de catálogo dedicado. Se o HTTP do catálogo vier parcial, a mesma página pode ser renderizada uma vez via Surfsky e os candidatos são mesclados, em vez de aceitar uma lista artificialmente pequena.

Open Icecat é opcional e entra como fonte estruturada de enriquecimento quando já existe GTIN ou marca+MPN. Configure `ICECAT_USERNAME` e, quando disponíveis na conta, `ICECAT_API_TOKEN`/`ICECAT_CONTENT_TOKEN`. Sem Icecat configurado, as demais fontes continuam funcionando normalmente.

## v14.20.11 — fallback Meta AI no WhatsApp quando a ficha vier pobre

A descoberta normal continua sendo a fonte principal. Quando a cobertura técnica do item fica abaixo do limiar configurado (60% por padrão), a resposta de descoberta inclui `metaAiWhatsappFallback.recomendado=true`, `camposAusentes` e um `promptSugerido` para consulta manual ao Meta AI no WhatsApp Web.

A captura local pode ser feita por `capturar_meta_ai_whatsapp.bat`. O texto capturado é processado por `POST /meta-ai-whatsapp/enriquecer`. O fallback só preenche lacunas e nunca sobrescreve um valor já confirmado pelas fontes normais. Use `META_AI_WHATSAPP_FALLBACK_COVERAGE` para ajustar o limiar.


## v14.20.12 SAFE — Meta AI / WhatsApp completa

O fallback Meta AI agora usa parser por schema/aliases, prompt dinâmico somente com campos ausentes, normalização DTO-safe e recálculo de cobertura/status após o enriquecimento. A resposta real do Ryzen 9 7900 passou a reconhecer todos os campos compatíveis, incluindo DDR5-SDRAM -> ["DDR5"]. A mesma arquitetura cobre PROCESSADOR, PLACA_MAE, MEMORIA_RAM, PLACA_VIDEO, ARMAZENAMENTO, FONTE, GABINETE, COOLER e VENTOINHA.

## v14.20.13 — IA técnica externa / Gemini

A Produto IA agora possui uma camada genérica de IA técnica. O provider inicial é o Gemini. O provider apenas pesquisa e devolve texto bruto; o parser/normalizador da Produto IA continua responsável por validar e preencher somente lacunas.

Endpoints:
- `POST /ia-tecnica/enriquecer` — gera a pergunta automaticamente, consulta o provider e devolve uma prévia enriquecida.
- `POST /ia-tecnica/gerar-prompt` — gera somente o prompt técnico para diagnóstico/fluxo manual.

Variáveis principais: `GEMINI_API_KEY`, `GEMINI_MODEL`, `GEMINI_GOOGLE_SEARCH` e `IA_TECNICA_PROVIDER`. Nunca exponha `GEMINI_API_KEY` no frontend.

## v14.20.14 SAFE — Gemini automático sem mudar frontend/backend

A rota histórica de descoberta continua a mesma. Quando `POST /descobrir-hardwares` encontra um Hardware com cobertura técnica abaixo do limiar e `enriquecer=true`, a Produto IA tenta o provider técnico configurado antes de devolver o card. O frontend e o backend não precisam chamar `/ia-tecnica/enriquecer` para o fluxo normal.

O mesmo comportamento foi ligado ao fluxo histórico `POST /analisar` e `POST /analisar-captura`: link, preço, disponibilidade e demais dados comerciais são preservados; o Gemini apenas completa a ficha técnica quando necessário. Se o Gemini estiver sem chave, indisponível, em timeout ou não retornar campos úteis, a análise do link continua funcionando com o payload original normalizado.

Variáveis opcionais:

```text
IA_TECNICA_AUTO=true
IA_TECNICA_AUTO_COVERAGE=0.60
IA_TECNICA_AUTO_MAX_ITEMS=20
IA_TECNICA_AUTO_WORKERS=4
```

`IA_TECNICA_AUTO_COVERAGE` define quando a IA externa entra. A normalização final continua sendo da Produto IA, e o provider preenche somente lacunas.


## Busca técnica 14.20.18

- A ficha do fabricante é consultada primeiro. O MPN entra entre aspas na busca; códigos parciais, variantes OC/Ti/Super/Wi-Fi e kits diferentes não confirmam a mesma identidade. Identificadores explícitos divergentes são rejeitados, inclusive no Icecat.
- Quando a primeira página não existe ou pertence a outro modelo, a coleta tenta até três candidatos dentro do orçamento da fonte. Não repete a tentativa em outra página quando encontra bloqueio.
- JSON-LD preserva unidades, `false` e zero. Tabelas e listas continuam disponíveis, com adaptadores adicionais de pares de especificações para ASUS, MSI, Gigabyte, Corsair e Kingston e fallback genérico.
- PDFs encontrados em domínios oficiais são lidos com [pypdf](https://pypdf.readthedocs.io/): até 8 MiB e 40 páginas, com identificação no início. PDFs digitalizados sem texto, criptografados ou fora desses limites não são interpretados; não há OCR.
- `origemPorCampo` inclui URL, método e trecho quando a extração permite isolá-lo. `trecho: null` significa que não houve evidência individual isolada. `conflitos` preserva divergências sem sobrescrever o valor principal. `problemasConsistencia` aponta intervalos incoerentes, medidas inválidas e inconsistência entre capacidade do kit e módulos.
- A OpenAI continua como complemento após as fontes próprias, usando o prompt existente acrescido de identidade e documentos. O preenchimento automático exige JSON com `especificacoes` e `evidencias` por campo (`url`, `trecho`). Valores sem passagem coletada e compatível com o campo ficam em `camposIaNaoConfirmados`, não no cadastro. Até duas citações oficiais novas podem ser conferidas por HTTP. Respostas interrompidas não são aplicadas. O fluxo manual de colar resposta Meta AI permanece independente.
- O cache técnico usa `HTTP_CACHE_DIR`: buscas encontradas por 30 minutos, buscas vazias/erros por 30 segundos, páginas com atributos por uma hora e páginas vazias/bloqueios por dois minutos; falhas temporárias de página por 15 segundos. Chaves incluem identidade, URL e modo de coleta. `cacheHit`, `diagnostico` e `tentativas` explicam cada resultado. Escritas de cache usam temporários exclusivos para concorrência.

Instale as dependências de `requirements.txt` ao publicar. Não há migração de banco nem chave nova obrigatória. Os contratos de payload existentes são preservados; os diagnósticos são campos adicionais. A cópia `produto_IA/` contém as mesmas alterações.

Validação: `python -m pytest tests -q`. Os testes usam documentos/HTTP simulados e um PDF textual gerado para validar extração, variantes, evidências, conflitos, cache e limites; não comprovam disponibilidade de fabricantes ou aumento de cobertura em produção.

### Coleta estruturada de páginas — outubro/2026

O coletor genérico agora resolve referências `@id` entre scripts JSON-LD (marca,
imagem, oferta e ficha técnica), com limite de profundidade para ciclos. Aceita
`@type` com URL do Schema.org e elimina produtos estruturados duplicados. Quando
não há produto JSON-LD identificável, lê microdados de um único escopo `Product`,
incluindo marca, descrição, GTIN, MPN, oferta, disponibilidade e `additionalProperty`.
Escopos aninhados não sobrescrevem o nome do produto; múltiplos produtos ambíguos
não são combinados. Preços em `priceSpecification` são reconhecidos, zero é
preservado e `price_source` distingue JSON-LD, microdados e metatags.

A melhoria se aplica aos fluxos que já usam `GenericScraper`, sem nova chave ou
migração. O cache de páginas usa namespace v5 para não reutilizar extrações antigas.
Testes: `python -m pytest -q tests/test_structured_page_collection.py`.
# Pesquisa documentada para cadastros

O fluxo `/analisar` com `detalharPagina=true` pesquisa lacunas técnicas após ler o anúncio. A consulta usa o modelo exato em fabricantes e bases técnicas (Icecat, TechPowerUp, CPU-World, CPU-Monkey, WikiChip e Geizhals). Só entram novos campos com URL permitida e trecho comprovado; sugestões sem comprovação, conflitos e características de uma variante diferente permanecem ausentes. Dados já informados e o preço da oferta são preservados.

`/ia-tecnica/enriquecer` aceita `provedor=PROJETO_IA` para pesquisar pelo nome sem exigir chave de LLM. A pesquisa continua exigindo acesso HTTP às fontes. OpenAI permanece como complemento opcional nas importações, com revalidação documental por campo.

Para PCs, `/anuncios/classificar-pc-kit` aceita `pesquisarEspecificacoes=true`: identifica cada peça informada no anúncio ou nos atributos e consulta sua própria ficha. RAM/SSD genéricos e configurações alternativas não escolhem um SKU automaticamente. A resposta inclui `pesquisaTecnica`, `origemPorCampo` e `cadastroHardwareSugerido`, sem gravar peças. O formulário abre uma prévia preenchida da peça em outra aba para revisão.

Publicação coordenada: atualizar ProjetoIA, depois backend_pc3D e frontend_pc3D. O runtime principal deste repositório é `src.app:app`, conforme o Dockerfile.

### Ficha de celulares

A coleta de `CELULAR` envia `especificacaoCelular` ao CriaByte por link e extensão, com números, booleanos e somente campos conhecidos. A pesquisa técnica reconhece essa ficha e os domínios oficiais de Apple, Motorola e Xiaomi. RAM, armazenamento e cor exigem identificação da variante por código/GTIN na pesquisa do fabricante.

A descrição inicial destaca até quatro dados confirmados; os demais permanecem na ficha completa. NFC exige confirmação explícita e `false` permanece válido. Requer o backend que aceita `especificacaoCelular`.
