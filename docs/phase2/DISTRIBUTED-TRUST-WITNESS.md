# SWSC Trust Witness v1

O Trust Witness é uma testemunha experimental e offline do diário do runtime sintético. O produtor continua a assinar seu próprio diário. A testemunha usa outra chave Ed25519, observa a continuidade do produtor e assina confirmações para o recuperador. A recuperação exige confirmação da testemunha mesmo quando ainda existe cache legível. A âncora local válida continua a impor seu piso de identidade, manifesto, época e sequência.

## Estado e mensagens

As mensagens usam o mesmo JSON canônico do runtime, com `schema_version:1`, `scope:"swsc-trust-witness"` e um `kind` próprio. As assinaturas cobrem a codificação canônica sem `signature`, precedida pelos bytes `SWSC Trust Witness v1 Ed25519\0`. O formato do produtor continua v2, com domínio distinto.

| Mensagem | Campos além do cabeçalho | Validação |
| --- | --- | --- |
| `state` | `witness_id`, `producer_key_sha256`, `anchor`, `previous`, `signature` | A âncora assinada do produtor vincula autoridade, manifesto, sequência, época e digest. `previous` fixa o SHA-256 do estado testemunhado anterior, com nulo apenas na inicialização. |
| `challenge` | `witness_id`, `witness_key_sha256`, `state_sha256`, `nonce`, `issued_at` | O recuperador gera 256 bits aleatórios e usa o digest do estado recebido independentemente. O desafio expira após 300 s. |
| `confirmation` | `nonce`, `challenge_sha256`, `state`, `signature` | A resposta assina o digest do desafio completo e contém o estado assinado que corresponde ao pin externo. |

O recuperador fixa de antemão a chave pública do produtor, o ID da testemunha (128 bits em hexadecimal), o SHA-256 dos 32 bytes da chave pública Ed25519 da testemunha e o SHA-256 canônico do último estado testemunhado. A confirmação deve autenticar tanto a resposta quanto o estado e a âncora aninhada do produtor. O protocolo recusa chaves coincidentes, identidade diferente, substituição de chave, nonce divergente, resposta fora da janela e estado incompatível com o pin externo.

O desafio pendente fica sob controle exclusivo do recuperador. Na CLI, o primeiro consumo grava e sincroniza um marcador exclusivo identificado pelo nonce antes de instalar o cache. Uma interrupção depois do consumo exige novo desafio. Uma cópia recebida do produtor nunca substitui o registro local do desafio.

## Observação e monotonicidade

A testemunha só inicia ou avança a partir de uma observação do tip do produtor reconhecida como atual por seu operador independente. A assinatura do produtor e a concordância com o SQLite fornecido verificam a integridade da observação. A procedência e a atualidade vêm de sua coleta independente. A testemunha valida o diário completo e confirma que contém o tip anterior testemunhado na posição correspondente. Registra avanço em transação SQLite que preserva os estados anteriores. Uma reobservação idêntica não ocupa posição. Identidade nova, manifesto diferente, sequência ou época regressiva e fork são recusados.

O operador da testemunha e o recuperador retêm o SHA-256 do estado mais recente em fonte externa à própria base da testemunha e à origem do produtor. Comparar esse digest com o histórico persistido detecta a substituição da base por um prefixo antigo, mesmo quando ele ainda consegue responder a um desafio novo. A finalidade do nonce é demonstrar que a confirmação foi produzida para aquela sessão. A atualidade do estado depende do pin externo e da última observação independente. Suspenda as novas gravações do produtor durante a janela de observação e recuperação. Se o produtor avançar sem observação, a testemunha ainda não possui evidência daquele tip. Atualize a observação e o pin e descarte desafios pendentes vinculados ao estado anterior. Se a testemunha ou a prova mais recente estiver indisponível, inclusive após uma interrupção que perca o reconhecimento do último commit, a recuperação fica bloqueada.

A prova local usa arquivos e chaves separados. Isso demonstra independência lógica das entradas de confiança e resistência aos casos reproduzidos. A separação por processo, arquivo ou diretório não comprova independência física. Perder simultaneamente a base da testemunha e a referência externa mais recente, ou voltar ambas a versões antigas, fica fora da prova. O protocolo não fornece armazenamento resistente a rollback por si próprio, custódia de produção, transporte autenticado ou migração automática. Para continuar depois de uma perda real, a observação, os pins e a chave precisam vir das autoridades aprovadas.

## Uso offline de bancada

- O operador da testemunha mantém a base e a chave privada sob seu controle. Executa `witness-init` com o tip do produtor observado independentemente e registra o digest do estado assinado retornado. `witness-observe` exige o digest externo anterior e outro tip observado. Após o commit, o operador retém e provisiona o digest novo. A testemunha pode ser inicializada apenas em arquivo novo.
- O produtor usa `candidate-snapshot` para fornecer bytes candidatos sem efeito sobre o cache. O recuperador executa `challenge` com os pins obtidos separadamente e conserva o registro pendente em seu diretório privado. Encaminha só a cópia do desafio para a testemunha pelo canal autorizado do ensaio.
- O operador executa `witness-confirm` com o desafio e o digest corrente retido fora da base da testemunha. O recuperador executa `recover` com o candidato, os pins, o desafio pendente local e a resposta assinada. A instalação exige correspondência exata entre a confirmação e o tip da autoridade candidata, além da extensão da âncora local válida quando houver cache. Com cache ilegível, use um destino novo e preserve a evidência original.

Veja as opções de cada papel em `python3 -B benchmarks/distributed/runtime_cli.py <comando> --help`. A interface anterior `--known-anchor` e o exportador `authority-snapshot` foram retirados. O candidato conserva o formato do checkpoint v2. O novo protocolo de testemunha acrescenta a autorização de recuperação. Nenhuma chave privada entra nas mensagens trocadas.

[Protocolo do runtime](DISTRIBUTED-RUNTIME.md) · [Evidência e riscos](../../reports/distributed-runtime-recovery.md)
