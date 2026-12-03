# Avaliação local da camada de contêineres SCES

Base `71f029ff5b770aed592f4d4ea478a41f5f537c76`, 2026-12-03. A busca na árvore e no histórico consultável não encontrou uma especificação versionada com o nome SCES Container Layer. Para avançar na avaliação, a sonda interpreta a proposta como agrupar envelopes SCES v1 já selados, mantendo seus bytes, hashes e autenticação, com uma tabela de localização no contêiner. Essa interpretação é uma hipótese de desenho local. [SCES v1](../docs/phase2/SCES.md) · [Preflight de quantidade de objetos](phase2-sces-preflight.md)

## Prova de conceito local

A sonda gera 12 artefatos determinísticos, com 64 a 4.096 KiB sintéticos por artefato. Usa SHAKE-256 para criar os brutos, Zstandard para produzir os frames e as funções existentes do SCES para selar cada frame com chave de teste descartada no fim. O agrupamento usa uma tabela binária de tamanho fixo, com offset relativo, comprimento e SHA-256 de cada envelope. O receptor exige SHA-256 externo do contêiner e valida ordem e contiguidade dos offsets, tamanhos, digests únicos e ausência de dados extras. O contêiner é apenas um agrupamento de ciphertext. Ao recuperar, cada envelope ainda precisa de AEAD SCES v1 antes da descompressão e da comparação do bruto.

| Métrica da bancada | Resultado |
| --- | ---: |
| Dados brutos sintéticos | 14.155.776 B |
| Objetos de dados com um envelope por objeto | 12 |
| Objetos de dados com a sonda de agrupamento | 2, com 9 e 3 envelopes |
| Bytes dos envelopes | 14.157.198 B |
| Bytes dos contêineres | 8.816.020 B e 5.341.778 B |
| Sobrecarga de índices binários e cabeçalhos | 600 B, cerca de 0,0042% |
| Brutos recuperados byte a byte | 12 de 12 |
| Casos negativos rejeitados | 8 |

Os negativos cobriram alteração de conteúdo com o pin original, alteração mesmo com novo pin externo, lacuna de offset, bytes excedentes, excesso de membros, digest duplicado, envio ao empacotador de envelope sem espaço para o índice e falha de AEAD com ambos os digests externos recalculados. Os resultados valem para esta amostra e medem só a quantidade de objetos de dados. Manifestos, checkpoints e catálogos persistentes não entram na comparação. A sonda é local, em memória, e não aciona o conector. [Sonda](../benchmarks/sces/container_probe.py) · [Recibo](../benchmarks/sces/container-probe-results.json)

Reprodução em Linux com Python, `cryptography` e Zstandard instalados, usando o código da revisão auditada.

```sh
python3 -B benchmarks/sces/container_probe.py
```

## Condições de avanço

- O teto físico experimental é 10 MiB, incluindo cabeçalho e tabela. Um envelope de exatamente 10 MiB não cabe ao acrescentar a tabela. Uma janela elegível deve preservar o formato e os limites aprovados de cada objeto. A sonda não altera o tamanho de segmento do SCES v1.
- A confirmação remota deve distinguir o ID físico do contêiner da identidade lógica do envelope. O livro atual tem restrição de unicidade do ID remoto para registros distintos de objeto. Antes de qualquer integração, seria preciso modelar de forma versionada a referência por ID, offset, comprimento e hash, com confirmação atômica do contêiner e publicação dos manifestos apenas após readback completo. A âncora externa e a ordem do P2-INDEX continuam obrigatórias.
- Recuperar um só item pode exigir ler o contêiner inteiro. Falhas, mudança de ACL ou ausência do objeto físico passam a afetar todos os seus membros. Economia de objetos não estabelece ganho de tempo, capacidade sustentada ou recuperação em outra VM. Medir distribuição real de tamanhos e custo de readback antes de escolher um formato.
- Manter épocas, chaves, escopos de ACL e catálogos separados. O receptor deve validar limites antes de alocar, acreditar no pin apenas quando fornecido pela autoridade externa e verificar o AEAD de cada membro. A sonda não valida integração de produção, persistência de checkpoints ou restauração independente.
- A matriz de três dias continua usando os envelopes existentes. Agrupar múltiplos envelopes nesta matriz mudaria a operação autorizada. Nenhum resultado local altera B-SCES-REVIEW, B-SCES-QUOTA, B-SCES-RECOVERY, B-REGEN-DURABLE ou o bloqueio da Fase 2.6. [Matriz vigente](../docs/phase2/PHASE26-UNLOCK.md) · [Custódia](phase26-critical-path.md)

## Leitura seletiva e isolamento de falha

No seguimento de 2026-12-03, sobre a base `623e1c2728b87f734391a35c61e7d4692c4d94f2`, a mesma sonda capturou os pins dos contêineres antes das verificações. Modelou a leitura de cada membro separadamente, com download integral do contêiner por solicitação. Para os 12 membros, o modelo soma **95.369.514 B sem cache** ou **14.157.798 B com reúso de cada contêiner**, ante 14.157.198 B de envelopes lidos individualmente. O maior custo de uma seleção foi **8.816.020 B para obter um envelope de 65.602 B**, aproximadamente **134,4 vezes** seu tamanho. É um modelo de bytes calculado sobre a amostra, sem medir tráfego ou latência do conector.

A alteração de um byte no primeiro contêiner foi rejeitada pelo pin externo original, afetando os nove membros nele agrupados. Em seguida, a sonda recuperou os três brutos do contêiner intacto, com SHA-256, AEAD e comparação de bytes. Esse limite de falha é da amostra. Um contêiner maior pode ampliar simultaneamente o custo de leitura seletiva e o número de membros afetados por uma perda física. O resultado sustenta avaliar agrupamento por afinidade de recuperação antes de selecionar um formato. A prova permanece local e não altera o protocolo SCES v1 ou a matriz remota. [Recibo atualizado](../benchmarks/sces/container-probe-results.json)
