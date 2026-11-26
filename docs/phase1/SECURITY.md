# Hardware Security Fabric e integração com o Duke

## ADR-004 — raiz e mediação independentes do kernel

**Estado:** proposto para Fase 2. **Decisão:** autoridade de política protegida e separada do plano de dados, identidade vinculada ao ponto de ingresso e verificação de autorização no destino imediatamente antes do efeito. Política inicial vazia implica negação. A autoridade é centralizada logicamente no primeiro modelo, enquanto a aplicação é distribuída. Replicação da autoridade, transporte autenticado real, provisionamento de chaves e protocolo físico de revogação ficam em aberto.

| Alternativa | Avaliação |
| --- | --- |
| NSF como única autoridade e mecanismo de aplicação | Mantém a política nativa do Duke, porém depende da integridade do kernel para proteger o recurso. Incompatível com a hipótese de kernel comprometido. |
| Monitor M-mode com PMP, eventualmente com enclaves | Referência para isolamento local de harts. A cobertura de DMA e operações no fabric depende de controles adicionais. Complemento candidato. |
| Autoridade protegida com adaptadores de origem e destino | Vincula requisição ao domínio e controla efeito remoto independentemente do Duke. Adiciona estado distribuído, sincronização de política, custo e superfície de falha. Escolhida como hipótese arquitetural. |

**Invariante de segurança:** toda leitura, gravação ou resposta efetivada em um recurso protegido é coberta por uma autorização vigente para o domínio vinculado ao ingresso, operação e intervalo, segundo o estado protegido do destino. Endereços e descritores vindos do Duke são pedidos. A autoridade é a única entidade que amplia a delegação. Um kernel comprometido pode abusar de tudo que já foi delegado ao seu domínio. Um processo só recebe identidade distinta da do kernel quando existe mecanismo independente e verificável de vinculação.

**Base de computação confiável candidata:** raiz de boot imutável, firmware ou monitor confiável conforme a plataforma, autoridade de política, estado de versão e recuperação, adaptadores que ligam ingressos a domínios e bloqueiam efeitos nos destinos, proteção local de memória e mediação de DMA. A topologia de hardware precisa garantir mediação completa, incluindo caminhos laterais, configuração, respostas e depuração. O simulador assume que o ponto de origem está vinculado e que a lógica confiável executa corretamente. Falta definir se roteadores e links serão confiáveis para integridade e confidencialidade ou se o fabric exigirá proteção ponta a ponta.

## Contrato proposto com o Native Security Fabric

O NSF do Duke observa, correlaciona e propõe respostas no domínio do software. O gate do Duke decide e audita operações do seu ambiente. O HSF mantém a autorização sobre os recursos protegidos que lhe forem atribuídos. O protótipo inicial trata o Duke como um domínio para efeitos remotos, com direitos explicitamente delegados. O isolamento de processos do Duke permanece uma camada local até haver vinculação externa verificável. [NSF no Duke](https://github.com/gasparcsneto/rust-os/blob/05fc5e2115f6b506ffa6c051740634510d1e12a4/docs/SEGURANCA.md) · [Gate do Duke](https://github.com/gasparcsneto/rust-os/blob/05fc5e2115f6b506ffa6c051740634510d1e12a4/kernel/src/autorizacao.rs)

| Fronteira | Semântica proposta |
| --- | --- |
| Duke → adaptador de ingresso | Apresenta operação, endereço ou recurso, tamanho, dados e identificador de correlação. O adaptador liga a requisição a uma origem protegida e verifica estrutura, limites e política antes de enfileirar. O destino verifica a época e a autorização corrente imediatamente antes do efeito. O identificador de correlação é apenas metadado. |
| Autoridade → adaptadores de destino | Instala política versionada e monotônica por escopo. O destino permanece fechado enquanto sua versão ou integridade forem incertas. A confirmação de aplicação pertence ao plano confiável. |
| HSF → Duke/NSF | Retorna resultado e códigos estáveis de erro. Pode exportar auditoria filtrada, com visibilidade limitada ao escopo delegado. A versão da política, origem verificada, operação, resultado e identificador técnico permitem correlação. |
| NSF → autoridade | Pode sugerir revogação ou investigação. Atualizações de acesso exigem validação independente e autorização explícita pelo plano de controle. |

A proposta é semântica. ABI de driver, mapeamento de registradores, descoberta e transporte de eventos requerem ADR posterior com base na [matriz Duke–SWSC](DUKE.md). Auditoria confiável precisa preservar proveniência, indicar perdas e controlar leitura. A transmissão ao NSF pode sofrer atraso ou supressão pelo kernel comprometido. Controle de tráfego e filas pode limitar dano por saturação. Disponibilidade global e ausência de canais laterais continuam abertas.

## Atualização, revogação e DMA

- **Época de política.** Cada pedido efetivo é aferido contra a época ativa do escopo de destino e os direitos aplicáveis. No modelo, uma atualização é um evento autorizado e precede as verificações de ingresso e de destino no mesmo ciclo. Pedidos da época anterior em trânsito são descartados no destino. O hardware precisa especificar o ponto de corte distribuído, inibir novos acessos no escopo durante a transição e confirmar os destinos afetados. Timeouts, reset e partições deixam o escopo bloqueado até restabelecer estado confiável. A latência observável vai do início da revogação até a confirmação protegida de todos os destinos afetados ou o bloqueio confirmado de destinos inacessíveis.
- **Repetição.** Época impede reutilização de contexto revogado, mas não resolve duplicatas dentro da mesma época. O modelo pode usar identificadores protegidos por origem e época, conforme o orçamento de estado do cenário. Qualquer descarte desse estado exige invalidar a sessão anterior. O contrato físico precisará definir autenticação, janela antirrepetição, reinício e reordenação. Sequelas de uma operação já confirmada antes do corte e cópias previamente autorizadas ficam fora da garantia de revogação.
- **DMA.** Dispositivos entram com identidade derivada de portas e contexto confiáveis. Tradução e permissões de IOMMU constituem proteção complementar, com configuração fora do alcance do kernel adversário e verificação no destino. Um protocolo físico precisa abranger invalidação de traduções armazenadas, ordenação e drenagem de escritas, interrupções delegadas e dispositivos com ATS, caso habilitado. DMA isolado é uma condição para admitir um periférico no domínio protegido.

## Escopo do modelo e critérios

No simulador, a autorização é lógica, com identidade e atualização confiáveis por construção. Estados de controle e atrasos são abstratos. As métricas de ciclos e bytes não permitem estimar custo de criptografia, latência de revogação física, resistência a falhas na raiz ou largura de banda do canal de auditoria.

Para autorizar a Fase 2, revisar de forma independente a cobertura dos pontos de mediação e os vetores determinísticos abaixo, com definição do ponto observável de efeito e das razões de negação. Para aceitar o simulador ao fim da Fase 2, registrar saída bruta, versão e configuração, com zero efeitos sobre recursos protegidos nas requisições negadas pelos casos abaixo e execução bem-sucedida de um controle autorizado. Esse critério mede cobertura do conjunto executado.

| Vetor de verificação | Resultado esperado |
| --- | --- |
| Política vazia, operação fora da delegação, intervalo que cruza o limite ou pacote malformado | Nenhum acesso efetivado. Motivo observável no registro do modelo. |
| Identidade alegada divergente da origem vinculada | Requisição recusada ou avaliada exclusivamente como origem real, segundo o formato escolhido. Nenhum privilégio herdado da alegação. |
| Efeito agendado no mesmo ciclo que a revogação e pacote antigo ainda em voo | Aplica-se a ordem especificada. Nenhum efeito da época antiga após o ponto de corte. |
| Duplicata com identidade de transação protegida, quando o modelo de replay estiver habilitado | No máximo um efeito para a mesma identidade na época. Controles para nova transação distinta e reinício. |
| Endpoint reiniciado, origem DMA sem delegação e negação sob saturação | Endpoint fechado até restaurar política válida. Nenhum efeito sem permissão. Contadores distinguem negação no ingresso, negação no destino, perda por falha e espera. A negação no ingresso integra a contabilidade das tentativas, antes de uma injeção. |

## Fontes primárias

| Fonte e data | Evidência usada e limite |
| --- | --- |
| Lee et al., *Keystone*, EuroSys 2020. [DOI](https://doi.org/10.1145/3342195.3387532) | Protótipo de enclave em RISC-V com monitor confiável e isolamento PMP. Evidência de isolamento local dentro do modelo do artigo. |
| RISC-V International, *IOMMU Architecture Specification*, edição de 20 de junho de 2025. [Especificação](https://docs.riscv.org/reference/iommu/v20250620/iommu_sw_guidelines.html) | Ordenação, invalidação e sincronização de traduções de DMA. A especificação não demonstra mediação completa nos caminhos do SWSC. |
| OpenTitan, *Secure Boot*, revisão fixada. [Especificação no código-fonte](https://opensecura.googlesource.com/3p/lowrisc/opentitan/%2B/43ea62c7d487dddbc7b394913a388e536f288109/doc/security/specs/secure_boot/README.md) | Arquitetura ancorada em ROM, estágios autenticados e chaves por estágio. Serve de referência arquitetural, com adaptação de ciclo de vida e integração ainda em aberto. |
| NIST SP 800-193, maio de 2018. [DOI](https://doi.org/10.6028/NIST.SP.800-193) | Padrão de referência para proteção, detecção e recuperação do firmware. Aderência e validação específicas do SWSC são pendentes. |
