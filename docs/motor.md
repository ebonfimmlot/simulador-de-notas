# Motor de cálculo

A unidade de configuração é uma árvore. Cada filho tem peso positivo expresso como fração e a soma dos pesos entre irmãos deve ser exatamente 1. Folhas guardam avaliações. Nós internos podem representar RAs, grupos ou a média final. Cada nó possui uma escala máxima positiva. Cada resultado de um filho é primeiro convertido para a escala do pai.

```json
{
  "passing": "7",
  "root": {
    "id": "final",
    "name": "Média final",
    "maximum": "10",
    "children": [
      {"id": "teoria", "name": "Prova", "weight": "0.7", "canvas_id": "42"},
      {"id": "pratica", "name": "Trabalho", "weight": "0.3", "bonus_limit": "1", "recovery": "best"}
    ],
    "cap": "10",
    "decimals": 1,
    "rounding": "half_up"
  },
  "conditions": [{"text": "Frequência mínima conforme plano"}],
  "pending": [],
  "evidence": []
}
```

Com todas as notas conhecidas, a média ponderada recebe o bônus do nó. A regra de recuperação é aplicada em seguida, depois o teto e o arredondamento. O bônus de um nó afeta seus ancestrais de acordo com os pesos. O teto precisa ser declarado quando a política exige truncar a soma de nota e bônus. O arredondamento requer o método (`half_up`, `up` ou `down`) e o número de casas. As operações usam `Decimal`.

Na média parcial, cada ramo contribui na proporção de seu peso conhecido. Com metade de um RA conhecido e peso 0,5 para o RA, a cobertura dessa parte é 0,25. A pontuação acumulada é a contribuição ponderada conhecida. A média parcial divide a contribuição pela cobertura. Zero publicado tem cobertura. Nota ausente tem cobertura zero, salvo recuperação substitutiva informada. Bônus, limites e arredondamento são aplicados à parcela normalizada conhecida e a contribuição volta a ser multiplicada pela cobertura. Por isso, com regras de teto ou recuperação, a parcial pode variar quando chegam notas novas.

A projeção exige cobertura completa. Os extremos completam as notas desconhecidas com zero ou com o máximo e mantêm a configuração de bônus e recuperação da simulação. O impacto varia uma única folha entre seus extremos com as demais notas fixadas, preenchendo outras lacunas com zero. A calculadora reversa usa busca binária em incrementos de 0,01 nas operações monotônicas previstas. Outras notas pendentes são zero para calcular uma garantia. Se a meta só puder ser atingida com ajuda de outras avaliações, a resposta solicita simular essas notas.

Uma condição numérica possui `node` (ID do nó) e `minimum`. Uma condição apenas textual fica pendente de verificação. As condições e as pendências bloqueiam a indicação de aprovação projetada quando não verificadas. A calculadora reversa responde pela meta numérica e a situação projetada avalia os demais critérios separadamente.

Notas importadas, correções manuais e valores simulados são camadas distintas. A nota oficial é reescalada para o nó vinculado e limitada à escala do simulador. O painel de avaliações mantém o valor bruto recebido do Canvas. No cálculo, a simulação tem precedência sobre a nota manual e esta tem precedência sobre a importada.
