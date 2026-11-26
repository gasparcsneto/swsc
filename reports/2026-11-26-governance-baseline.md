# Levantamento operacional de 26 de novembro de 2026

A memória operacional é proposta em PR exclusivo, partindo de `main` em `5caaad86d39e8996ace37937f7f10184316593f2`. O [PR #2](https://github.com/gasparcsneto/swsc/pull/2) mantém a especificação da Fase 1 em `b1052961d4538c2cd575441279139bef8e757a4a`. O parecer condicionado e as oito condições foram transcritos na fila com critérios de verificação. O primeiro incremento segue bloqueado.

O Chief Architect Executivo concentrou a integração. O perfil Verification Engineer fez consulta técnica por IA sobre o gate e a continuidade. Parecer humano e demais atribuições de implementação seguem pendentes. [Registro de revisão](../reviews/PR-2.md)

Questões para o parecer humano e próximos incrementos:

- C04. Confirmar o estímulo exato para resposta perdida em H-M1. Fila cheia ou reset são controles possíveis em 2×1. Para perda por rota de retorno, considerar fixture 2×2 com rota de ida XY viável e retorno XY bloqueado.
- C08 e 2.0. Validar orçamento agregado de bytes além da contagem de slots. A combinação dos tetos documentais permitiria 64 GiB se cada slot pré-alocasse o maior payload.
- C07 e 2.6. Verificar que as 9.600 execuções da campanha principal cabem nos recursos autorizados. Planejar lotes retomáveis, manifestos e hashes antes da coleta.

O Duke OS permanece referência somente leitura. A revisão vigente de plataforma documenta branch `claude/modest-pascal-vy8p8k` e SHA `05fc5e2115f6b506ffa6c051740634510d1e12a4`. Nenhuma nova análise do código Duke foi realizada nesta tarefa. [Matriz de plataforma](https://github.com/gasparcsneto/swsc/blob/b1052961d4538c2cd575441279139bef8e757a4a/docs/phase1/DUKE.md)
