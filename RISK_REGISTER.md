# Registro de riscos

| ID | Risco | Impacto | Responsável | Tratamento e condição de reavaliação |
| --- | --- | --- | --- | --- |
| R-G01 | Aceite reutilizado em SHA diferente ou parecer IA confundido com revisão humana | Alto | Chief Architect Executivo | Conferir proveniência, identidade, independência e SHA em cada gate. Reavaliar ao mudar head ou escopo. |
| R-G02 | Estado, fila e GitHub divergem entre sessões | Alto | Technical Coordinator | Reconciliar head, PRs e evidências antes de executar. Reavaliar a cada retomada. |
| R-G03 | Modelo por ciclos compartilha defeitos do motor principal | Alto | Verification Engineer | Revisar autoria, dependências e logs diferenciais conforme C06 antes de aceitar 2.5. |
| R-G04 | Inferência além dos testes de segurança, progresso ou escala física | Alto | Security, NoC e Physical Design Engineers | Registrar hipóteses, contraexemplos, alcance e calibração. Reavaliar em cada relatório experimental. |
| R-G05 | Experimento alterado durante coleta ou estado contábil perdido | Alto | Verification Engineer | Congelar protocolos e hashes. Exercitar censura, overflow e invariantes C07–C08. |
| R-G06 | Evidência contém segredo ou propriedade intelectual | Alto | Technical Coordinator | Verificar conteúdo e destino antes de publicar. Ações externas requerem autorização aplicável. |
| R-G07 | Perfil tratado como serviço ativo ou autoria acumulada apresentada como independente | Médio | Chief Architect Executivo | Registrar atribuições reais e tipo de revisão em cada tarefa. |
| R-G08 | Capacidade de manter os traços obrigatórios, staging e retomada | Alto | Physical Design Engineer e Technical Coordinator | Preflight confirmou insuficiência do ambiente observado frente à faixa projetada. Exigir retenção durável e orçamento medido a custo adicional zero antes da coleta. [Preflight](reports/phase2-preflight.md) |
| R-G09 | Usuário da saída HSF precisa conservar confirmações e snapshots de leitura maiores que registros de transporte | Alto | Security Engineer e Verification Engineer | Validar formato v2 e expansão por leitura no executor de campanha. Incluir arquivo transacional, política vinculada e spool privado na verificação. [Contrato](docs/phase2/HSF-STREAMING.md) |
| R-G10 | Insumos ou versão indisponível inviabilizam reconstrução e auditabilidade | Alto | Technical Coordinator e Verification Engineer | Pins e checksums demonstrados no piloto. Um CARGO_HOME diferente muda os bytes do binário, e não há restauração em destino durável. Conservar binário, ferramentas e entradas e repetir a recuperação em ambiente separado antes de adotar. [Gate](evidence/phase2-regen.md) |
| R-G11 | Seleção de brutos posterior à coleta ou perda do diagnóstico disponível | Alto | Verification Engineer e Technical Coordinator | Fixar universo, seletor e regra de união A/D antes da coleta. Testar quarentena de divergentes e recuperação de diagnósticos parciais com reserva de staging. [Proposta](docs/phase2/REGEN-PROTOCOL-PROPOSAL.md) |
| R-G12 | Codec, índice ou agregador preserva um digest mas perde informação, rollback ou dados científicos | Alto | NoC, Security e Verification Engineers | Pilotos validaram SHA, cadeia, auditoria integral e oráculo estatístico. Restam destino durável, âncora externa, integração de produção, orçamento de falhas e C07. [Preflight](reports/phase2-eff-preflight.md) |

Os riscos iniciais permanecem abertos. Registre evidência de mitigação e risco residual ao revisar.
