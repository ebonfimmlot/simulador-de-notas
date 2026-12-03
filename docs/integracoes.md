# Integrações e armazenamento

## Canvas

O cliente usa GET com token Bearer. A sincronização consulta o perfil, lista matrículas ativas e busca avaliações, notas do próprio estudante e contexto da disciplina. Os links de paginação precisam apontar para a API na mesma origem. Erros de recurso ficam visíveis na disciplina, enquanto falhas de autenticação e limites interrompem a execução. A data da última sincronização concluída e os resultados das tentativas ficam registrados.

A chave de disciplina combina instituição, conta e ID externo. As avaliações usam a chave externa dentro do snapshot da disciplina. O SQLite guarda o snapshot oficial, as correções, os cenários e o histórico em campos separados. Atualizar o snapshot preserva as edições locais. A integração guarda o identificador da conta para isolar disciplinas e verificar a origem ao baixar documentos.

Planos candidatos aparecem por nome em arquivos, páginas e módulos, além do plano nativo. A seleção pelo usuário evita escolher silenciosamente entre documentos concorrentes. Um token futuro fornecido por um adaptador OAuth pode reutilizar o cliente de leitura. O fluxo de autorização e de renovação precisa de configuração institucional própria.

Referências oficiais: [Canvas REST](https://developerdocs.instructure.com/services/canvas), [paginação](https://developerdocs.instructure.com/services/canvas/basics/file.pagination), [avaliações](https://developerdocs.instructure.com/services/canvas/resources/assignments), [grupos](https://developerdocs.instructure.com/services/canvas/resources/assignment_groups), [comunicados](https://developerdocs.instructure.com/services/canvas/resources/announcements).

## Documentos e IA

O backend extrai texto via PyMuPDF ou converte HTML do Canvas em texto. Uma seleção de linhas próximas a termos de avaliação limita a entrada enviada ao provedor. Endereços de e-mail são substituídos nos trechos. O aplicativo não inclui o perfil, notas oficiais, notas simuladas ou credenciais no conteúdo do pedido de análise. Texto livre escrito no documento pode conter dados pessoais, por isso revise a origem do material antes de enviá-lo.

O prompt separa instruções de processamento dos documentos. O adaptador Gemini ou OpenAI solicita JSON e o resultado passa pelo schema Pydantic. As citações literais que não aparecem no trecho enviado são sinalizadas. As propostas ficam em cache por hash do documento, provedor, modelo, versão do schema e regra anterior, quando houver. A reanálise explícita ignora o cache. O fluxo serializa chamadas locais ao provedor e aplica um intervalo mínimo de quatro segundos entre elas.

Uma proposta pode conter apenas pendências se faltarem dados suficientes para montar a árvore. Uma proposta válida é mostrada para revisão. Ao confirmar, o sistema grava data, origem, hash, evidências e regras em uma versão imutável pela interface. Ajustes da estudante na sugestão recebem indicação de edição manual. Comunicados podem gerar uma proposta com as regras anteriores em contexto.

O projeto usa um banco SQLite para uso individual. As credenciais ficam no cofre do sistema ou em variáveis de ambiente, o serviço escuta em loopback e o frontend guarda somente a preferência de tema no armazenamento do navegador. Para uma implantação multiusuário, planeje autenticação do aplicativo, isolamento de dados e migrações antes de expor o serviço em uma rede.
